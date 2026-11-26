"""SQLite review ledger. Source checks and approval consumption share one write transaction."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .domain import MAX_PRIOR_INVOICES, Case, PriorInvoice, Receipt, digest, normalize_number
from .explanations import PROMPT_VERSION, SYSTEM, ModelExplanation, explain
from .matching import evaluate


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sources (
                    group_id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY, group_id TEXT NOT NULL, body TEXT NOT NULL,
                    import_hash TEXT NOT NULL, vendor TEXT NOT NULL, number TEXT NOT NULL,
                    invoice_id TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'REVIEW', UNIQUE(vendor, number));
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL,
                    action TEXT NOT NULL, reviewer TEXT NOT NULL, rationale TEXT NOT NULL,
                    created_at TEXT NOT NULL, snapshot TEXT NOT NULL, explanation TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS explanations (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL, snapshot_hash TEXT NOT NULL,
                    config_key TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS immutable_event_update BEFORE UPDATE ON events
                    BEGIN SELECT RAISE(ABORT, 'Review events are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_event_delete BEFORE DELETE ON events
                    BEGIN SELECT RAISE(ABORT, 'Review events are append-only'); END;
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def import_case(self, case: Case) -> bool:
        if len(case.prior_invoices) > MAX_PRIOR_INVOICES:
            raise ValueError(f"An import can include at most {MAX_PRIOR_INVOICES} prior invoices.")
        group_id = f"{case.po.vendor_id}:{case.po.id}"
        sources = {"po": case.po.model_dump(mode="json"), "as_of": case.as_of,
                   "receipts": [r.model_dump(mode="json") for r in case.receipts],
                   "prior_invoices": [p.model_dump(mode="json") for p in case.prior_invoices]}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT import_hash FROM cases WHERE id=?", (case.id,)).fetchone()
            if current:
                if current["import_hash"] != digest(case):
                    raise Conflict("This case ID already exists with different input. Import a new case version.")
                return False
            source = db.execute("SELECT body FROM sources WHERE group_id=?", (group_id,)).fetchone()
            if source and json.loads(source["body"]) != sources:
                raise Conflict("Cases sharing a PO must use the same source snapshot.")
            if source is None:
                db.execute("INSERT INTO sources VALUES (?, ?)", (group_id, json.dumps(sources)))
            try:
                db.execute("INSERT INTO cases (id,group_id,body,import_hash,vendor,number,invoice_id) VALUES (?,?,?,?,?,?,?)",
                           (case.id, group_id, case.model_dump_json(), digest(case),
                            case.invoice.vendor_id, normalize_number(case.invoice.number), case.invoice.id))
            except sqlite3.IntegrityError as error:
                raise Conflict("This invoice ID or vendor/invoice number is already in the queue.") from error
        return True

    def _snapshot(self, db, case_id: str) -> dict:
        row = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if row is None:
            raise KeyError(case_id)
        data = json.loads(row["body"])
        source = json.loads(db.execute("SELECT body FROM sources WHERE group_id=?",
                                     (row["group_id"],)).fetchone()["body"])
        data.update(source)
        for other in db.execute("SELECT body FROM cases WHERE group_id=? AND id<>? AND status='APPROVE' ORDER BY id",
                                (row["group_id"], case_id)):
            invoice = Case.model_validate_json(other["body"]).invoice
            if invoice.id not in {p["invoice"]["id"] for p in data["prior_invoices"]}:
                data["prior_invoices"].append(PriorInvoice(invoice=invoice, status="APPROVED",
                                                         recorded_at=data["as_of"]).model_dump(mode="json"))
        case = Case.model_validate(data)
        result = evaluate(case)
        revision = db.execute("SELECT COALESCE(MAX(id),0) AS revision FROM events WHERE case_id=?",
                              (case_id,)).fetchone()["revision"]
        fingerprint = digest({"case": case.model_dump(mode="json"), "status": row["status"],
                              "revision": revision, "policy": result.policy_version})
        return {"case": case.model_dump(mode="json"), "result": result.model_dump(mode="json"),
                "status": row["status"], "snapshot_hash": fingerprint,
                "explanation": explain(case, result)}

    def snapshot(self, case_id: str) -> dict:
        with self.connect() as db:
            db.execute("BEGIN")
            return self._snapshot(db, case_id)

    def list_cases(self) -> list[dict]:
        with self.connect() as db:
            db.execute("BEGIN")
            return [self._snapshot(db, row["id"]) for row in db.execute("SELECT id FROM cases ORDER BY rowid")]

    def explain_case(self, case_id: str, provider=None) -> dict:
        snapshot = self.snapshot(case_id)
        config = digest({"model": provider.model if provider else "template",
                         "prompt_version": PROMPT_VERSION, "instructions": SYSTEM,
                         "schema": ModelExplanation.model_json_schema(), "max_output_tokens": 1800})
        with self.connect() as db:
            cached = db.execute("SELECT id,body FROM explanations WHERE case_id=? AND snapshot_hash=? AND config_key=?",
                                (case_id, snapshot["snapshot_hash"], config)).fetchone()
        if cached:
            return {"id": cached["id"], **json.loads(cached["body"]), "cached": True}
        result = evaluate(Case.model_validate(snapshot["case"]))
        output = explain(Case.model_validate(snapshot["case"]), result, provider)
        run_id = str(uuid4())
        with self.connect() as db:
            db.execute("INSERT INTO explanations VALUES (?,?,?,?,?)",
                       (run_id, case_id, snapshot["snapshot_hash"], config, json.dumps(output)))
        return {"id": run_id, **output, "cached": False}

    def decide(self, case_id: str, expected_hash: str, action: str, reviewer: str,
               rationale: str, explanation_id: str | None = None) -> dict:
        if action not in {"APPROVE", "HOLD", "ESCALATE", "VOID"}:
            raise ValueError("Unknown review action")
        if not reviewer.strip() or not rationale.strip():
            raise ValueError("Reviewer and rationale are required")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            snapshot = self._snapshot(db, case_id)
            if snapshot["snapshot_hash"] != expected_hash:
                raise Conflict("The case or shared PO balance changed. Reload the evidence before deciding.")
            if snapshot["status"] == "VOID":
                raise Conflict("A voided case cannot be reviewed again. Import a corrected invoice.")
            if snapshot["status"] == "APPROVE" and action != "VOID":
                raise Conflict("This invoice is already approved. Void it before making a correction.")
            if action != "VOID" and action not in snapshot["result"]["permitted_actions"]:
                raise Conflict("Approval is blocked by the matching policy.")
            explanation = snapshot["explanation"]
            if explanation_id:
                stored = db.execute("SELECT * FROM explanations WHERE id=?", (explanation_id,)).fetchone()
                if (stored is None or stored["case_id"] != case_id
                        or stored["snapshot_hash"] != expected_hash):
                    raise Conflict("The explanation does not belong to this case version.")
                explanation = json.loads(stored["body"])
            timestamp = datetime.now(UTC).isoformat()
            db.execute("INSERT INTO events (case_id,action,reviewer,rationale,created_at,snapshot,explanation) VALUES (?,?,?,?,?,?,?)",
                       (case_id, action, reviewer.strip(), rationale.strip(), timestamp,
                        json.dumps(snapshot), json.dumps(explanation)))
            db.execute("UPDATE cases SET status=? WHERE id=?", (action, case_id))
            return {"action": action, "created_at": timestamp, "reviewer": reviewer.strip()}

    def add_receipt(self, case_id: str, receipt: Receipt, expected_hash: str) -> None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            snapshot = self._snapshot(db, case_id)
            if snapshot["snapshot_hash"] != expected_hash:
                raise Conflict("The case changed. Reload before adding evidence.")
            case = Case.model_validate(snapshot["case"])
            if snapshot["status"] in {"APPROVE", "VOID"}:
                raise Conflict("Add evidence to an open case; approved or voided cases are closed.")
            if receipt.po_id != case.po.id:
                raise ValueError("Receipt must reference this purchase order")
            group_id = f"{case.po.vendor_id}:{case.po.id}"
            source = json.loads(db.execute("SELECT body FROM sources WHERE group_id=?", (group_id,)).fetchone()["body"])
            if receipt.id in {r["id"] for r in source["receipts"]}:
                raise Conflict("Receipt ID already exists; quantities were not added twice.")
            source["receipts"].append(receipt.model_dump(mode="json"))
            source["as_of"] = max(source["as_of"], receipt.recorded_at)
            Case.model_validate({**snapshot["case"], **source})
            db.execute("UPDATE sources SET body=? WHERE group_id=?", (json.dumps(source), group_id))
            db.execute("INSERT INTO events (case_id,action,reviewer,rationale,created_at,snapshot,explanation) VALUES (?,?,?,?,?,?,?)",
                       (case_id, "EVIDENCE_ADDED", "Local operator", f"Added receipt {receipt.id}",
                        datetime.now(UTC).isoformat(), json.dumps(snapshot), json.dumps({"receipt": receipt.model_dump(mode="json")})))

    def history(self, case_id: str) -> list[dict]:
        with self.connect() as db:
            return [{**dict(row), "snapshot": json.loads(row["snapshot"]),
                     "explanation": json.loads(row["explanation"])} for row in db.execute(
                "SELECT * FROM events WHERE case_id=? ORDER BY id DESC", (case_id,))]
