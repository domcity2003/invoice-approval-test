import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from invoice_test.domain import Case, Receipt
from invoice_test.scenarios import make_case
from invoice_test.store import Conflict, Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "review.sqlite")


def decision(store, case_id, action="APPROVE", snapshot=None):
    snapshot = snapshot or store.snapshot(case_id)
    return store.decide(case_id, snapshot["snapshot_hash"], action, "Test reviewer", "Checked source records.")


def shared_cases():
    base = make_case("full_match").model_dump(mode="json")
    base["invoice"]["lines"][0]["quantity"] = 60
    base["invoice"]["total_cents"] = 120000
    a = Case.model_validate(base)
    b = Case.model_validate({**base, "id": "SECOND", "invoice": {
        **base["invoice"], "id": "SECOND-INV", "number": "SECOND-INV", "date": "2026-11-26"}})
    return a, b


def test_idempotent_import_and_duplicate_number(store):
    a, b = shared_cases()
    assert store.import_case(a)
    assert not store.import_case(a)
    data = b.model_dump(mode="json")
    data["invoice"]["number"] = a.invoice.number.lower()
    with pytest.raises(Conflict):
        store.import_case(Case.model_validate(data))
    assert len(store.list_cases()) == 1


def test_global_invoice_id_cannot_hide_approved_consumption(store):
    a, b = shared_cases()
    store.import_case(a)
    b = b.model_copy(update={"invoice": b.invoice.model_copy(update={"id": a.invoice.id})})
    with pytest.raises(Conflict):
        store.import_case(b)


def test_blocked_approval_fails_at_write_path(store):
    case = make_case("prior_overbill")
    store.import_case(case)
    with pytest.raises(Conflict, match="blocked"):
        decision(store, case.id)
    assert store.history(case.id) == []


def test_approval_rechecks_shared_po(store):
    a, b = shared_cases()
    store.import_case(a)
    store.import_case(b)
    b_before = store.snapshot(b.id)
    decision(store, a.id)
    with pytest.raises(Conflict, match="changed"):
        decision(store, b.id, snapshot=b_before)
    assert store.snapshot(b.id)["result"]["balances"][0]["available"] == 40
    with pytest.raises(Conflict, match="blocked"):
        decision(store, b.id)


def test_simultaneous_approvals_cannot_both_consume_the_balance(store):
    a, b = shared_cases()
    store.import_case(a)
    store.import_case(b)
    snapshots = {case.id: store.snapshot(case.id) for case in (a, b)}
    barrier = Barrier(2)

    def approve(case_id):
        barrier.wait(timeout=5)
        try:
            decision(store, case_id, snapshot=snapshots[case_id])
            return True
        except Conflict:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(approve, [a.id, b.id])) == [False, True]


def test_shared_balance_stays_readable_at_the_import_history_limit(store):
    a, b = shared_cases()
    historical = [{
        "invoice": {**a.invoice.model_dump(mode="json"), "id": f"OLD-{i}", "number": f"OLD-{i}"},
        "status": "VOID",
        "recorded_at": a.as_of,
    } for i in range(201)]

    def with_history(case, history):
        return Case.model_validate({**case.model_dump(mode="json"), "prior_invoices": history})

    with pytest.raises(ValueError, match="at most 200"):
        store.import_case(with_history(a, historical))
    store.import_case(with_history(a, historical[:200]))
    store.import_case(with_history(b, historical[:200]))
    decision(store, a.id)

    after = store.list_cases()[1]
    assert after["case"]["id"] == b.id
    assert len(after["case"]["prior_invoices"]) == 201
    assert after["result"]["action"] == "HOLD"
    assert after["result"]["balances"][0]["available"] == 40
    assert after["result"]["unsupported_cents"] == 40_000
    with pytest.raises(Conflict, match="blocked"):
        decision(store, b.id)


def test_hold_does_not_reserve_and_void_releases_approved_units(store):
    a, b = shared_cases()
    store.import_case(a)
    store.import_case(b)
    decision(store, a.id, "HOLD")
    assert store.snapshot(b.id)["result"]["balances"][0]["available"] == 100
    decision(store, a.id)
    assert store.snapshot(b.id)["result"]["balances"][0]["available"] == 40
    decision(store, a.id, "VOID")
    assert store.snapshot(b.id)["result"]["balances"][0]["available"] == 100
    with pytest.raises(Conflict, match="voided"):
        decision(store, a.id)


def test_history_preserves_evidence_and_is_append_only(store):
    case = make_case("full_match")
    store.import_case(case)
    before = store.snapshot(case.id)
    decision(store, case.id)
    event = store.history(case.id)[0]
    assert event["snapshot"] == before
    assert event["explanation"] == before["explanation"]
    with store.connect() as db, pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("DELETE FROM events")
    assert len(store.history(case.id)) == 1


def test_add_receipt_advances_cutoff_and_invalidates_old_review(store):
    case = make_case("prior_overbill")
    store.import_case(case)
    before = store.snapshot(case.id)
    receipt = Receipt(id="NEW-GR", po_id=case.po.id, po_line_id="1", vendor_id=case.po.vendor_id,
                      item="Cartons", quantity=20, recorded_at="2026-11-27T10:00:00Z")
    store.add_receipt(case.id, receipt, before["snapshot_hash"])
    after = store.snapshot(case.id)
    assert after["case"]["as_of"] == receipt.recorded_at
    assert after["result"]["action"] == "APPROVE"
    with pytest.raises(Conflict, match="changed"):
        decision(store, case.id, "HOLD", before)
    with pytest.raises(Conflict, match="already exists"):
        store.add_receipt(case.id, receipt, after["snapshot_hash"])


def test_explanation_cache_and_foreign_run_rejected(store):
    a, b = shared_cases()
    store.import_case(a)
    store.import_case(b)
    run = store.explain_case(a.id)
    cached = store.explain_case(a.id)
    assert cached["id"] == run["id"]
    assert cached["cached"]
    with pytest.raises(Conflict, match="explanation"):
        store.decide(b.id, store.snapshot(b.id)["snapshot_hash"], "HOLD", "Reviewer", "Checked", run["id"])


def test_conflicting_shared_sources_rejected_without_partial_import(store):
    a, b = shared_cases()
    store.import_case(a)
    data = b.model_dump(mode="json")
    data["receipts"][0]["quantity"] = 200
    with pytest.raises(Conflict, match="same source"):
        store.import_case(Case.model_validate(data))
    assert len(store.list_cases()) == 1


def test_history_exports_json(store):
    case = make_case("partial_valid")
    store.import_case(case)
    decision(store, case.id)
    assert json.loads(json.dumps(store.history(case.id)))[0]["action"] == "APPROVE"


def test_repeat_hold_submission_is_stale_even_when_status_stays_hold(store):
    case = make_case("prior_overbill")
    store.import_case(case)
    decision(store, case.id, "HOLD")
    before = store.snapshot(case.id)
    decision(store, case.id, "HOLD", before)
    with pytest.raises(Conflict, match="changed"):
        decision(store, case.id, "HOLD", before)
    assert len(store.history(case.id)) == 2
