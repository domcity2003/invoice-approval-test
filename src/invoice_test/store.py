"""DuckDB review ledger. Source checks and approval consumption share one transaction."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4

import duckdb

from .domain import MAX_PRIOR_INVOICES, Case, PriorInvoice, Receipt, digest, normalize_number
from .explanations import TEMPLATE_VERSION, explain
from .matching import evaluate


SQL = Path(__file__).with_name("sql")
# This local app serves from one process. Serialize transactions across its request threads.
STORE_LOCK = Lock()


def sqlite_file(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as source:
        return source.read(16) == b"SQLite format 3\x00"


def migrate_sqlite(db, legacy: Path) -> None:
    with closing(sqlite3.connect(legacy.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        source.execute("BEGIN")
        tables = {
            "sources": "SELECT group_id, body FROM sources",
            "cases": """SELECT id, group_id, body, import_hash, vendor, number, invoice_id,
                               status, rowid FROM cases ORDER BY rowid""",
            "events": "SELECT * FROM events ORDER BY id",
            "explanations": "SELECT * FROM explanations",
        }
        for table, select in tables.items():
            cursor = source.execute(select)
            rows = cursor.fetchall()
            if rows:
                placeholders = ", ".join("?" for _ in cursor.description)
                db.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)


def query_rows(db, statement, parameters=()):
    result = db.execute(statement, parameters)
    keys = [column[0] for column in result.description]
    return [dict(zip(keys, row, strict=True)) for row in result.fetchall()]


def first_row(db, statement, parameters=()):
    rows = query_rows(db, statement, parameters)
    return rows[0] if rows else None


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path: Path):
        legacy = path if sqlite_file(path) else None
        if legacy:
            path = path.with_suffix(".duckdb") if path.suffix != ".duckdb" else path.with_suffix(".migrated.duckdb")
        elif path.suffix == ".duckdb":
            candidate = path.with_suffix(".sqlite")
            if sqlite_file(candidate):
                legacy = candidate
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._transaction() as db:
            initialized = db.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'cases'"
            ).fetchone()[0]
            db.execute((SQL / "review_store.sql").read_text(encoding="utf-8"))
            db.execute((SQL / "exception_reports.sql").read_text(encoding="utf-8"))
            if legacy and not initialized:
                migrate_sqlite(db, legacy)

    @contextmanager
    def _transaction(self):
        with STORE_LOCK, duckdb.connect(str(self.path), config={"threads": 1}) as db:
            db.begin()
            try:
                yield db
            except Exception:
                db.rollback()
                raise
            db.commit()

    @contextmanager
    def connect(self):
        """Read-only access for audit queries."""
        with STORE_LOCK, duckdb.connect(str(self.path), read_only=True, config={"threads": 1}) as db:
            yield db

    def import_case(self, case: Case) -> bool:
        if len(case.prior_invoices) > MAX_PRIOR_INVOICES:
            raise ValueError(f"An import can include at most {MAX_PRIOR_INVOICES} prior invoices.")
        group_id = f"{case.po.vendor_id}:{case.po.id}"
        sources = {"po": case.po.model_dump(mode="json"), "as_of": case.as_of,
                   "receipts": [r.model_dump(mode="json") for r in case.receipts],
                   "prior_invoices": [p.model_dump(mode="json") for p in case.prior_invoices]}
        with self._transaction() as db:
            current = first_row(db, "SELECT import_hash FROM cases WHERE id=?", (case.id,))
            if current:
                if current["import_hash"] != digest(case):
                    raise Conflict("This case ID already exists with different input. Import a new case version.")
                return False
            source = first_row(db, "SELECT body FROM sources WHERE group_id=?", (group_id,))
            if source and json.loads(source["body"]) != sources:
                raise Conflict("Cases sharing a PO must use the same source snapshot.")
            if source is None:
                db.execute("INSERT INTO sources VALUES (?, ?)", (group_id, json.dumps(sources)))
            try:
                db.execute("""
                    INSERT INTO cases (id, group_id, body, import_hash, vendor, number, invoice_id, import_order)
                    SELECT ?, ?, ?, ?, ?, ?, ?, COALESCE(MAX(import_order), 0) + 1 FROM cases
                """,
                           (case.id, group_id, case.model_dump_json(), digest(case),
                            case.invoice.vendor_id, normalize_number(case.invoice.number), case.invoice.id))
            except duckdb.ConstraintException as error:
                raise Conflict("This invoice ID or vendor/invoice number is already in the queue.") from error
        return True

    def _snapshot(self, db, case_id: str) -> dict:
        row = first_row(db, "SELECT * FROM cases WHERE id=?", (case_id,))
        if row is None:
            raise KeyError(case_id)
        data = json.loads(row["body"])
        source = json.loads(first_row(db, "SELECT body FROM sources WHERE group_id=?", (row["group_id"],))["body"])
        data.update(source)
        for other in query_rows(db, "SELECT body FROM cases WHERE group_id=? AND id<>? AND status='APPROVE' ORDER BY id",
                                (row["group_id"], case_id)):
            invoice = Case.model_validate_json(other["body"]).invoice
            if invoice.id not in {p["invoice"]["id"] for p in data["prior_invoices"]}:
                data["prior_invoices"].append(PriorInvoice(invoice=invoice, status="APPROVED",
                                                         recorded_at=data["as_of"]).model_dump(mode="json"))
        case = Case.model_validate(data)
        result = evaluate(case)
        revision = db.execute("SELECT COALESCE(MAX(id),0) FROM events WHERE case_id=?",
                              (case_id,)).fetchone()[0]
        fingerprint = digest({"case": case.model_dump(mode="json"), "status": row["status"],
                              "revision": revision, "policy": result.policy_version})
        return {"case": case.model_dump(mode="json"), "result": result.model_dump(mode="json"),
                "status": row["status"], "snapshot_hash": fingerprint,
                "explanation": explain(result)}

    def snapshot(self, case_id: str) -> dict:
        with self._transaction() as db:
            return self._snapshot(db, case_id)

    def list_cases(self) -> list[dict]:
        with self._transaction() as db:
            return [self._snapshot(db, row["id"]) for row in query_rows(db, "SELECT id FROM cases ORDER BY import_order")]

    def explain_case(self, case_id: str) -> dict:
        config = digest({"method": "template", "version": TEMPLATE_VERSION})
        with self._transaction() as db:
            snapshot = self._snapshot(db, case_id)
            cached = first_row(db, """
                SELECT id, body FROM explanations WHERE case_id=? AND snapshot_hash=? AND config_key=?
            """, (case_id, snapshot["snapshot_hash"], config))
            if cached:
                return {"id": cached["id"], **json.loads(cached["body"]), "cached": True}
            output = snapshot["explanation"]
            run_id = str(uuid4())
            db.execute("INSERT INTO explanations VALUES (?,?,?,?,?)",
                       (run_id, case_id, snapshot["snapshot_hash"], config, json.dumps(output)))
        return {"id": run_id, **output, "cached": False}

    def decide(self, case_id: str, expected_hash: str, action: str, reviewer: str,
               rationale: str, explanation_id: str | None = None) -> dict:
        if action not in {"APPROVE", "HOLD", "ESCALATE", "VOID"}:
            raise ValueError("Unknown review action")
        if not reviewer.strip() or not rationale.strip():
            raise ValueError("Reviewer and rationale are required")
        with self._transaction() as db:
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
                stored = first_row(db, "SELECT * FROM explanations WHERE id=?", (explanation_id,))
                if (stored is None or stored["case_id"] != case_id
                        or stored["snapshot_hash"] != expected_hash):
                    raise Conflict("The explanation does not belong to this case version.")
                explanation = json.loads(stored["body"])
            timestamp = datetime.now(UTC).isoformat()
            db.execute("""
                INSERT INTO events
                SELECT COALESCE(MAX(id), 0) + 1, ?, ?, ?, ?, ?, ?, ? FROM events
            """,
                       (case_id, action, reviewer.strip(), rationale.strip(), timestamp,
                        json.dumps(snapshot), json.dumps(explanation)))
            db.execute("UPDATE cases SET status=? WHERE id=?", (action, case_id))
            return {"action": action, "created_at": timestamp, "reviewer": reviewer.strip()}

    def add_receipt(self, case_id: str, receipt: Receipt, expected_hash: str) -> None:
        with self._transaction() as db:
            snapshot = self._snapshot(db, case_id)
            if snapshot["snapshot_hash"] != expected_hash:
                raise Conflict("The case changed. Reload before adding evidence.")
            case = Case.model_validate(snapshot["case"])
            if snapshot["status"] in {"APPROVE", "VOID"}:
                raise Conflict("Add evidence to an open case; approved or voided cases are closed.")
            if receipt.po_id != case.po.id:
                raise ValueError("Receipt must reference this purchase order")
            group_id = f"{case.po.vendor_id}:{case.po.id}"
            source = json.loads(first_row(db, "SELECT body FROM sources WHERE group_id=?", (group_id,))["body"])
            if receipt.id in {r["id"] for r in source["receipts"]}:
                raise Conflict("Receipt ID already exists; quantities were not added twice.")
            source["receipts"].append(receipt.model_dump(mode="json"))
            source["as_of"] = max(source["as_of"], receipt.recorded_at)
            Case.model_validate({**snapshot["case"], **source})
            db.execute("UPDATE sources SET body=? WHERE group_id=?", (json.dumps(source), group_id))
            db.execute("""
                INSERT INTO events
                SELECT COALESCE(MAX(id), 0) + 1, ?, ?, ?, ?, ?, ?, ? FROM events
            """,
                       (case_id, "EVIDENCE_ADDED", "Local operator", f"Added receipt {receipt.id}",
                        datetime.now(UTC).isoformat(), json.dumps(snapshot), json.dumps({"receipt": receipt.model_dump(mode="json")})))

    def history(self, case_id: str) -> list[dict]:
        with self._transaction() as db:
            return [{**dict(row), "snapshot": json.loads(row["snapshot"]),
                     "explanation": json.loads(row["explanation"])} for row in query_rows(
                db, "SELECT * FROM events WHERE case_id=? ORDER BY id DESC", (case_id,))]

    def exceptions(self, *, detail: bool = False) -> list[dict]:
        with self.connect() as db:
            if detail:
                return query_rows(db, "SELECT * FROM review_exceptions ORDER BY event_id, finding_code")
            return query_rows(db, "SELECT * FROM exception_summary ORDER BY finding_code, policy_action")
