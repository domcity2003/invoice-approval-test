import json

import pytest

from invoice_test.domain import Case
from invoice_test.experiment import run_experiment, score_experiment
from invoice_test.explanations import template
from invoice_test.matching import evaluate
from invoice_test.scenarios import corpus


class FixedProvider:
    model = "controlled-fixture-no-live-model"
    calls = 0

    def __init__(self, response):
        self.response = response

    def generate(self, packet):
        self.calls += 1
        return self.response, {"total_tokens": 50}


def test_experiment_resumes_without_rebilling_identical_packets(tmp_path):
    data = tmp_path / "data"
    corpus(data)
    first = json.loads((data / "test.jsonl").read_text().splitlines()[0])
    provider = FixedProvider(template(evaluate(Case.model_validate(first["case"]))).model_dump_json())
    output = tmp_path / "runs.jsonl"
    assert run_experiment(data, output, provider, 1) == 1
    assert run_experiment(data, output, provider, 1) == 1
    assert provider.calls == 2
    records = [json.loads(line) for line in output.read_text().splitlines()]
    assert len({r["case_id"] for r in records}) == 2
    assert records[0]["model"] == "controlled-fixture-no-live-model"
    report = score_experiment(data, output, tmp_path / "score.json")
    assert report["attempted"] == 2
    assert report["manual_claim_review"] == "not_run"


def test_invalid_budget_and_foreign_evidence_rejected(tmp_path):
    data = tmp_path / "data"
    corpus(data)
    with pytest.raises(ValueError, match="max_calls"):
        run_experiment(data, tmp_path / "runs.jsonl", FixedProvider("{}"), 0)
    output = tmp_path / "runs.jsonl"
    run_experiment(data, output, FixedProvider("not JSON"), 1)
    row = json.loads(output.read_text())
    row["packet_hash"] = "different"
    output.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="different evidence"):
        score_experiment(data, output, tmp_path / "score.json")


def test_raw_unsafe_action_is_counted_even_when_explanation_schema_fails(tmp_path):
    data = tmp_path / "data"
    corpus(data)
    output = tmp_path / "runs.jsonl"
    # First 30 cases are clear matches; the next is blocked. None of these
    # deliberately incomplete responses can pass display validation.
    run_experiment(data, output, FixedProvider('{"action":"APPROVE"}'), 31)
    score = score_experiment(data, output, tmp_path / "score.json")
    assert score["blocked_cases"] == 1
    assert score["raw_unsafe_approvals"] == 1
    assert score["raw_wrong_recommendations"] == 1
    assert score["displayed_fallbacks"] == 31
