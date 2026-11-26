"""Pure matching against receipt-backed-v1. No network, persistence, or model calls."""

from collections import defaultdict

from .domain import Balance, Case, Finding, Result, normalize_number


def evaluate(case: Case) -> Result:
    invoice, po = case.invoice, case.po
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

    if invoice.currency != "USD" or invoice.other_charges_cents:
        flag("UNSUPPORTED_SCOPE", "Currency or additional charges require a separate review.",
             ["invoice.currency", "invoice.other_charges_cents"], "ESCALATE")
    if invoice.vendor_id != po.vendor_id or invoice.po_id != po.id:
        flag("REFERENCE_CONFLICT", "Invoice vendor or PO reference conflicts with the order.",
             ["invoice.vendor_id", "po.vendor_id", "invoice.po_id", "po.id"], "ESCALATE")
    line_sum = sum(line.quantity * line.unit_price_cents for line in invoice.lines)
    evidence["invoice.calculated_total_cents"] = line_sum + invoice.other_charges_cents
    if invoice.total_cents != line_sum + invoice.other_charges_cents:
        flag("TOTAL_MISMATCH", "Invoice total does not equal its lines and charges.",
             ["invoice.total_cents", "invoice.calculated_total_cents"])

    visible_prior = [p for p in case.prior_invoices if p.recorded_at <= case.as_of]
    for prior in visible_prior:
        previous = prior.invoice
        prefix = f"prior.{previous.id}"
        evidence[f"{prefix}.number"] = previous.number
        evidence[f"{prefix}.status"] = prior.status
        for field in ("vendor_id", "po_id", "date", "total_cents"):
            evidence[f"{prefix}.{field}"] = getattr(previous, field)
        evidence[f"{prefix}.line_refs"] = "; ".join(
            f"PO line {line.po_line_id}: {line.item} ({line.unit})" for line in previous.lines
        )
        if previous.id == invoice.id:
            continue
        if previous.vendor_id != invoice.vendor_id or prior.status == "VOID":
            continue
        if normalize_number(previous.number) == normalize_number(invoice.number):
            flag("DUPLICATE", "This vendor and invoice number already exist. Resolve the duplicate.",
                 ["invoice.number", f"{prefix}.number", f"{prefix}.status"])
        elif (previous.po_id, previous.total_cents, previous.date) == (
            invoice.po_id, invoice.total_cents, invoice.date
        ):
            flag("POSSIBLE_DUPLICATE", "A different invoice number has the same vendor, PO, date, and total.",
                 ["invoice.number", f"{prefix}.number", "invoice.vendor_id", "invoice.po_id",
                  "invoice.date", "invoice.total_cents", f"{prefix}.total_cents"], "ESCALATE")

    po_lines = {line.id: line for line in po.lines}
    received: dict[str, int] = defaultdict(int)
    approved: dict[str, int] = defaultdict(int)
    for receipt in case.receipts:
        if receipt.recorded_at > case.as_of:
            continue
        prefix = f"receipt.{receipt.id}"
        evidence[f"{prefix}.quantity"] = receipt.quantity
        evidence[f"{prefix}.recorded_at"] = receipt.recorded_at
        evidence[f"{prefix}.po_line_id"] = receipt.po_line_id
        evidence[f"{prefix}.vendor_id"] = receipt.vendor_id
        for field in ("po_id", "item", "unit"):
            evidence[f"{prefix}.{field}"] = getattr(receipt, field)
        line = po_lines.get(receipt.po_line_id)
        if (line is None or receipt.po_id != po.id or receipt.vendor_id != po.vendor_id
                or receipt.item != line.item or receipt.unit != line.unit):
            flag("RECEIPT_CONFLICT", "Receipt references conflict with the order; establish which record is correct.",
                 [f"{prefix}.po_line_id", f"{prefix}.vendor_id", f"{prefix}.po_id",
                  f"{prefix}.item", f"{prefix}.unit", "po.id", "po.vendor_id"], "ESCALATE")
            continue
        received[line.id] += receipt.quantity
    for prior in visible_prior:
        previous = prior.invoice
        if prior.status == "APPROVED" and previous.po_id == po.id:
            contradictory = previous.vendor_id != po.vendor_id or any(
                line.po_line_id not in po_lines
                or line.item != po_lines[line.po_line_id].item
                or line.unit != po_lines[line.po_line_id].unit for line in previous.lines
            )
            if contradictory:
                flag("PRIOR_CONFLICT", "An earlier approval has conflicting vendor, item, or PO-line references.",
                     [f"prior.{previous.id}.number", f"prior.{previous.id}.vendor_id",
                      f"prior.{previous.id}.line_refs", "po.vendor_id", "po.line_ids"], "ESCALATE")
        if (prior.status == "APPROVED" and previous.id != invoice.id
                and previous.po_id == po.id and previous.vendor_id == po.vendor_id):
            for line in previous.lines:
                approved[line.po_line_id] += line.quantity

    billed: dict[str, int] = defaultdict(int)
    for line in invoice.lines:
        billed[line.po_line_id] += line.quantity
        prefix = f"invoice.line.{line.id}"
        evidence[f"{prefix}.quantity"] = line.quantity
        evidence[f"{prefix}.unit_price_cents"] = line.unit_price_cents
        for field in ("po_line_id", "item", "unit"):
            evidence[f"{prefix}.{field}"] = getattr(line, field)
        order_line = po_lines.get(line.po_line_id)
        if order_line is None:
            flag("MISSING_PO_LINE", "No matching purchase-order line is available.",
                 [f"{prefix}.po_line_id", "po.line_ids"], "ESCALATE")
            continue
        po_prefix = f"po.line.{order_line.id}"
        evidence[f"{po_prefix}.unit_price_cents"] = order_line.unit_price_cents
        if line.item != order_line.item or line.unit != order_line.unit:
            flag("ITEM_CONFLICT", "Invoice item or unit conflicts with its PO line.",
                 [f"{prefix}.item", f"{prefix}.unit", f"{po_prefix}.item", f"{po_prefix}.unit"], "ESCALATE")
        if line.unit_price_cents != order_line.unit_price_cents:
            flag("PRICE_MISMATCH", "Billed unit price differs from the purchase order.",
                 [f"{prefix}.unit_price_cents", f"{po_prefix}.unit_price_cents"])

    balances = []
    for line_id, quantity in billed.items():
        line = po_lines.get(line_id)
        if line is None:
            continue
        available = max(0, min(line.quantity, received[line_id]) - approved[line_id])
        unsupported = max(0, quantity - available) * line.unit_price_cents
        balance = Balance(line_id=line_id, item=line.item, ordered=line.quantity,
                          received=received[line_id], previously_approved=approved[line_id],
                          available=available, billed=quantity, unsupported_cents=unsupported)
        balances.append(balance)
        for name in ("ordered", "received", "previously_approved", "available", "billed",
                     "unsupported_cents"):
            evidence[f"balance.{line_id}.{name}"] = getattr(balance, name)
        if quantity > available:
            flag("QUANTITY_EXCEEDED", f"Billed quantity exceeds available receipt-backed units for {line.item}.",
                 [f"balance.{line_id}.{k}" for k in ("billed", "received", "previously_approved", "available")])
    action = "ESCALATE" if any(f.action == "ESCALATE" for f in findings) else (
        "HOLD" if findings else "APPROVE"
    )
    # A reviewer can always hold or escalate, but cannot approve past a blocker.
    permitted = ("APPROVE", "HOLD", "ESCALATE") if action == "APPROVE" else ("HOLD", "ESCALATE")
    return Result(action=action, permitted_actions=permitted, findings=tuple(findings),
                  balances=tuple(balances), evidence=evidence,
                  unsupported_cents=sum(b.unsupported_cents for b in balances))
