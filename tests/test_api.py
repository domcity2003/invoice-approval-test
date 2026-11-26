import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from invoice_test.api import create_app
from invoice_test.evaluation import evaluate_corpus
from invoice_test.scenarios import corpus


@pytest.fixture
def client(tmp_path):
    options = {}
    if os.environ.get("INVOICE_ASGI_MEMORY_LOOP") == "1":
        from inprocess_loop import MemoryLoop

        options["loop_factory"] = MemoryLoop
    with TestClient(create_app(tmp_path / "review.sqlite"), backend_options=options) as test_client:
        yield test_client


def test_complete_review_and_export(client):
    rows = client.get("/api/cases").json()
    assert len(rows) == 16
    row = next(r for r in rows if r["result"]["action"] == "APPROVE")
    case_id = row["case"]["id"]
    saved = client.post(f"/api/cases/{case_id}/decisions", json={
        "snapshot_hash": row["snapshot_hash"], "action": "APPROVE",
        "reviewer": "Test reviewer", "rationale": "Matched receipt and PO."})
    assert saved.status_code == 200
    exported = client.get(f"/api/cases/{case_id}/export")
    assert exported.json()["history"][0]["action"] == "APPROVE"
    assert "attachment" in exported.headers["content-disposition"]
    assert client.post(f"/api/cases/{case_id}/decisions", json={
        "snapshot_hash": row["snapshot_hash"], "action": "APPROVE",
        "reviewer": "Test reviewer", "rationale": "Repeated submission."}).status_code == 409


def test_invalid_input_missing_case_and_cross_origin(client):
    assert client.get("/api/cases/missing").status_code == 404
    assert client.post("/api/cases", json={"unexpected": True}).status_code == 422
    assert client.post("/api/cases", json={}, headers={"origin": "https://unrelated.example"}).status_code == 403
    assert client.get("/api/cases", headers={"host": "unrelated.example"}).status_code == 400


def test_static_frontend_and_policy(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Invoice review" in response.text
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/api/health").json()["policy"] == "receipt-backed-v1"


def test_corpus_reproducible_and_manifest_enforced(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert corpus(a) == corpus(b)
    report = evaluate_corpus(a, tmp_path / "report")
    assert report["correct"] == report["case_count"] == 100
    assert report["approve_cases"] == 30
    assert report["template_validation_failures"] == 0
    assert report["ai_evaluation"]["status"] == "not_run"
    path = a / "test.jsonl"
    data = path.read_text()
    path.write_text(data.replace('"quantity": 100', '"quantity": 101', 1))
    with pytest.raises(ValueError, match="manifest"):
        evaluate_corpus(a, tmp_path / "report")


def test_frozen_checked_in_corpus_matches_report():
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "data" / "manifest.json").read_text())
    assert manifest["splits"]["test"]["count"] == 100
