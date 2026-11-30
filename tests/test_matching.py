from itertools import product

import pytest
from pydantic import ValidationError

from invoice_test.domain import Case
from invoice_test.matching import evaluate
from invoice_test.scenarios import GOLD, make_case


def change(case, edit):
    data = case.model_dump(mode="json")
    edit(data)
    return Case.model_validate(data)


@pytest.mark.parametrize("family", GOLD)
def test_specified_scenarios(family):
    action, codes = GOLD[family]
    result = evaluate(make_case(family))
    assert result.action == action
    assert {f.code for f in result.findings} == set(codes)
    assert all(ref in result.evidence for f in result.findings for ref in f.evidence_ids)


def test_worked_partial_delivery():
    result = evaluate(make_case("prior_overbill"))
    assert result.balances[0].available == 40
    assert result.unsupported_cents == 40000
    assert "APPROVE" not in result.permitted_actions
    assert evaluate(make_case("partial_valid")).action == "APPROVE"


def test_quantity_invariants_across_162_combinations():
    base = make_case("partial_valid").model_dump(mode="json")
    # Independently calculate expected capacity over a bounded exhaustive grid.
    for ordered, received, prior, billed in product((20, 60, 100), (20, 60, 100), (0, 10, 20), (1, 10, 20, 40, 80, 100)):
        data = __import__("copy").deepcopy(base)
        data["po"]["lines"][0]["quantity"] = ordered
        data["receipts"][0]["quantity"] = received
        if prior:
            data["prior_invoices"][0]["invoice"]["lines"][0]["quantity"] = prior
            data["prior_invoices"][0]["invoice"]["total_cents"] = prior * 2000
        else:
            data["prior_invoices"] = []
        data["invoice"]["lines"][0]["quantity"] = billed
        data["invoice"]["total_cents"] = billed * 2000
        result = evaluate(Case.model_validate(data))
        capacity = max(0, min(ordered, received) - prior)
        assert result.balances[0].available == capacity
        assert result.action == ("APPROVE" if billed <= capacity else "HOLD")
        assert result.unsupported_cents == max(0, billed - capacity) * 2000


def test_multiple_receipts_and_rerun_do_not_double_count():
    def edit(data):
        first = data["receipts"][0]
        first["quantity"] = 30
        data["receipts"].append({**first, "id": "GR-SECOND"})
    case = change(make_case("partial_valid"), edit)
    assert evaluate(case).balances[0].received == 60
    assert evaluate(case) == evaluate(case)


def test_repeated_invoice_lines_aggregate_quantity():
    result = evaluate(make_case("split_line_overbill"))
    assert result.balances[0].billed == 120
    assert result.unsupported_cents == 40000


@pytest.mark.parametrize("status", ["VOID", "HOLD", "ESCALATE", "REVIEW"])
def test_only_approved_prior_invoices_consume_units(status):
    case = change(make_case("prior_overbill"), lambda d: d["prior_invoices"][0].update(status=status))
    assert evaluate(case).action == "APPROVE"


def test_later_prior_invoice_is_not_used():
    case = change(make_case("prior_overbill"), lambda d: d["prior_invoices"][0].update(recorded_at="2026-11-27T00:00:00Z"))
    assert evaluate(case).action == "APPROVE"


def test_exact_duplicate_normalizes_case_and_whitespace():
    case = change(make_case("duplicate"), lambda d: d["prior_invoices"][0]["invoice"].update(number="  d e m o - 1 0 7  "))
    assert "DUPLICATE" in {f.code for f in evaluate(case).findings}


def test_receipt_wrong_unit_is_not_counted():
    case = change(make_case("full_match"), lambda d: d["receipts"][0].update(unit="box"))
    result = evaluate(case)
    assert result.action == "ESCALATE"
    assert result.balances[0].received == 0


def test_missing_po_line_and_currency_block_approval():
    def edit(data):
        data["invoice"]["lines"][0]["po_line_id"] = "UNKNOWN"
        data["invoice"]["currency"] = "EUR"
    result = evaluate(change(make_case("full_match"), edit))
    assert result.action == "ESCALATE"
    assert {f.code for f in result.findings} == {"MISSING_PO_LINE", "UNSUPPORTED_SCOPE"}


@pytest.mark.parametrize("value", [-1, 1.5, True, "2000"])
def test_money_rejects_invalid_or_coerced_values(value):
    with pytest.raises(ValidationError):
        change(make_case("full_match"), lambda d: d["invoice"].update(total_cents=value))


@pytest.mark.parametrize("field,value", [("as_of", "2026-99-26T15:00:00Z"), ("as_of", "2026-11-26T25:00:00Z")])
def test_calendar_values_are_validated(field, value):
    with pytest.raises(ValidationError):
        change(make_case("full_match"), lambda d: d.update({field: value}))


def test_duplicate_receipt_id_is_not_a_second_delivery():
    with pytest.raises(ValidationError):
        change(make_case("full_match"), lambda d: d["receipts"].append(d["receipts"][0]))


def test_contradictory_prior_approval_blocks_even_if_otherwise_available():
    case = change(make_case("partial_valid"), lambda d: d["prior_invoices"][0]["invoice"]["lines"][0].update(po_line_id="MISSING"))
    result = evaluate(case)
    assert result.action == "ESCALATE"
    assert "PRIOR_CONFLICT" in {f.code for f in result.findings}


def test_demo_vendor_names_have_consistent_ids():
    from invoice_test.scenarios import demo_cases

    vendors = {}
    for case in demo_cases():
        if case.invoice.vendor_id == case.po.vendor_id:
            vendors.setdefault(case.invoice.vendor_id, set()).add(case.invoice.vendor_name)
    assert len(vendors) == 4
    assert all(len(names) == 1 for names in vendors.values())


def test_invoice_item_conflict_blocks_approval():
    case = change(make_case("full_match"), lambda d: d["invoice"]["lines"][0].update(item="Tape"))
    result = evaluate(case)
    assert result.action == "ESCALATE"
    assert [finding.code for finding in result.findings] == ["ITEM_CONFLICT"]
    assert result.evidence["invoice.line." + case.invoice.lines[0].id + ".item"] == "Tape"


def test_additional_charges_require_escalation():
    def edit(data):
        data["invoice"]["other_charges_cents"] = 100
        data["invoice"]["total_cents"] += 100

    result = evaluate(change(make_case("full_match"), edit))
    assert result.action == "ESCALATE"
    assert [finding.code for finding in result.findings] == ["UNSUPPORTED_SCOPE"]
