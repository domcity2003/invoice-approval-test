"""Render evidence and policy actions from the DuckDB matching query."""

from pathlib import Path
from threading import Lock

import duckdb

from .domain import Balance, Case, Finding, Result, normalize_number


MATCH_SQL = (Path(__file__).with_name("sql") / "matching.sql").read_text(encoding="utf-8")
MATCH_LOCK = Lock()
MATCH_DB = duckdb.connect(":memory:", config={"threads": 1})


def evaluate(case: Case) -> Result:
    invoice, po = case.invoice, case.po
    invoice_number = normalize_number(invoice.number)
    exact_numbers = [i for i, prior in enumerate(case.prior_invoices)
                     if normalize_number(prior.invoice.number) == invoice_number]
    with MATCH_LOCK:
        (scope_conflict, reference_conflict, total, total_mismatch,
         prior_flags, receipt_flags, line_flags, line_balances) = MATCH_DB.execute(
            MATCH_SQL, [case.model_dump_json(), exact_numbers]
        ).fetchone()
    findings: list[Finding] = []
    evidence: dict[str, str | int] = {
        "invoice.number": invoice.number,
        "invoice.vendor_id": invoice.vendor_id,
        "invoice.po_id": invoice.po_id,
        "invoice.total_cents": invoice.total_cents,
        "invoice.currency": invoice.currency,
        "invoice.date": invoice.date,
        "invoice.other_charges_cents": invoice.other_charges_cents,
        "po.id": po.id,
        "po.vendor_id": po.vendor_id,
        "case.as_of": case.as_of,
        "po.line_ids": ", ".join(line.id for line in po.lines),
    }
    for line in po.lines:
        for field in ("item", "unit", "quantity", "unit_price_cents"):
            evidence[f"po.line.{line.id}.{field}"] = getattr(line, field)

    def flag(code, message, ids, action="HOLD"):
        findings.append(Finding(code=code, message=message, evidence_ids=tuple(ids), action=action))

    if scope_conflict:
        flag("UNSUPPORTED_SCOPE", "Currency or additional charges require a separate review.",
             ["invoice.currency", "invoice.other_charges_cents"], "ESCALATE")
    if reference_conflict:
        flag("REFERENCE_CONFLICT", "Invoice vendor or PO reference conflicts with the order.",
             ["invoice.vendor_id", "po.vendor_id", "invoice.po_id", "po.id"], "ESCALATE")
    evidence["invoice.calculated_total_cents"] = total
    if total_mismatch:
        flag("TOTAL_MISMATCH", "Invoice total does not equal its lines and charges.",
             ["invoice.total_cents", "invoice.calculated_total_cents"])

    visible_prior = [(p, flags) for p, flags in zip(case.prior_invoices, prior_flags or (), strict=True)
                     if flags["visible"]]
    for prior, flags in visible_prior:
        previous = prior.invoice
        prefix = f"prior.{previous.id}"
        evidence[f"{prefix}.number"] = previous.number
        evidence[f"{prefix}.status"] = prior.status
        for field in ("vendor_id", "po_id", "date", "total_cents"):
            evidence[f"{prefix}.{field}"] = getattr(previous, field)
        evidence[f"{prefix}.line_refs"] = "; ".join(
            f"PO line {line.po_line_id}: {line.item} ({line.unit})" for line in previous.lines
        )
        if flags["exact_duplicate"]:
            flag("DUPLICATE", "This vendor and invoice number already exist. Resolve the duplicate.",
                 ["invoice.number", f"{prefix}.number", f"{prefix}.status"])
        elif flags["possible_duplicate"]:
            flag("POSSIBLE_DUPLICATE", "A different invoice number has the same vendor, PO, date, and total.",
                 ["invoice.number", f"{prefix}.number", "invoice.vendor_id", "invoice.po_id",
                  "invoice.date", "invoice.total_cents", f"{prefix}.total_cents"], "ESCALATE")

    po_lines = {line.id: line for line in po.lines}
    for receipt, flags in zip(case.receipts, receipt_flags or (), strict=True):
        if not flags["visible"]:
            continue
        prefix = f"receipt.{receipt.id}"
        evidence[f"{prefix}.quantity"] = receipt.quantity
        evidence[f"{prefix}.recorded_at"] = receipt.recorded_at
        evidence[f"{prefix}.po_line_id"] = receipt.po_line_id
        evidence[f"{prefix}.vendor_id"] = receipt.vendor_id
        for field in ("po_id", "item", "unit"):
            evidence[f"{prefix}.{field}"] = getattr(receipt, field)
        if flags["conflict"]:
            flag("RECEIPT_CONFLICT", "Receipt references conflict with the order; establish which record is correct.",
                 [f"{prefix}.po_line_id", f"{prefix}.vendor_id", f"{prefix}.po_id",
                  f"{prefix}.item", f"{prefix}.unit", "po.id", "po.vendor_id"], "ESCALATE")
    for prior, flags in visible_prior:
        if flags["conflict"]:
            prefix = f"prior.{prior.invoice.id}"
            flag("PRIOR_CONFLICT", "An earlier approval has conflicting vendor, item, or PO-line references.",
                 [f"{prefix}.number", f"{prefix}.vendor_id", f"{prefix}.line_refs",
                  "po.vendor_id", "po.line_ids"], "ESCALATE")

    for line, flags in zip(invoice.lines, line_flags, strict=True):
        prefix = f"invoice.line.{line.id}"
        evidence[f"{prefix}.quantity"] = line.quantity
        evidence[f"{prefix}.unit_price_cents"] = line.unit_price_cents
        for field in ("po_line_id", "item", "unit"):
            evidence[f"{prefix}.{field}"] = getattr(line, field)
        if flags["missing"]:
            flag("MISSING_PO_LINE", "No matching purchase-order line is available.",
                 [f"{prefix}.po_line_id", "po.line_ids"], "ESCALATE")
            continue
        order_line = po_lines[line.po_line_id]
        po_prefix = f"po.line.{order_line.id}"
        if flags["item_conflict"]:
            flag("ITEM_CONFLICT", "Invoice item or unit conflicts with its PO line.",
                 [f"{prefix}.item", f"{prefix}.unit", f"{po_prefix}.item", f"{po_prefix}.unit"], "ESCALATE")
        if flags["price_mismatch"]:
            flag("PRICE_MISMATCH", "Billed unit price differs from the purchase order.",
                 [f"{prefix}.unit_price_cents", f"{po_prefix}.unit_price_cents"])

    balances = [Balance(**row) for row in line_balances or ()]
    for balance in balances:
        line_id = balance.line_id
        for name in ("ordered", "received", "previously_approved", "available", "billed",
                     "unsupported_cents"):
            evidence[f"balance.{line_id}.{name}"] = getattr(balance, name)
        if balance.billed > balance.available:
            flag("QUANTITY_EXCEEDED", f"Billed quantity exceeds available receipt-backed units for {balance.item}.",
                 [f"balance.{line_id}.{k}" for k in ("billed", "received", "previously_approved", "available")])
    action = "ESCALATE" if any(f.action == "ESCALATE" for f in findings) else (
        "HOLD" if findings else "APPROVE"
    )
    # A reviewer can always hold or escalate, but cannot approve past a blocker.
    permitted = ("APPROVE", "HOLD", "ESCALATE") if action == "APPROVE" else ("HOLD", "ESCALATE")
    return Result(action=action, permitted_actions=permitted, findings=tuple(findings),
                  balances=tuple(balances), evidence=evidence,
                  unsupported_cents=sum(b.unsupported_cents for b in balances))
