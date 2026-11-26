import json

import httpx
import pytest

from invoice_test.explanations import OpenAIProvider, explain, packet, template
from invoice_test.matching import evaluate
from invoice_test.scenarios import make_case


class FixtureProvider:
    model = "controlled-test-fixture-not-a-model"

    def __init__(self, raw=None, fail=False):
        self.raw, self.fail = raw, fail

    def generate(self, evidence):
        if self.fail:
            raise RuntimeError("Transport failure; details must not be persisted")
        return self.raw, {"input_tokens": 20, "output_tokens": 30}


def test_valid_controlled_response_is_not_fallback():
    case = make_case("prior_overbill")
    result = evaluate(case)
    output = explain(case, result, FixtureProvider(template(result).model_dump_json()))
    assert not output["fallback"]
    assert output["raw_action"] == "HOLD"
    assert output["model"] == "controlled-test-fixture-not-a-model"


@pytest.mark.parametrize("kind", ["bad_json", "wrong_action", "unknown_ref", "wrong_number", "uncited_summary", "error"])
def test_failures_fall_back_without_hiding_raw_output(kind):
    case = make_case("prior_overbill")
    result = evaluate(case)
    value = template(result).model_dump(mode="json")
    if kind == "wrong_action":
        value["action"] = "APPROVE"
    if kind == "unknown_ref":
        value["claims"][0]["evidence_ids"] = ["made.up.field"]
    if kind == "wrong_number":
        value["claims"][0]["text"] = "999999 units received."
    if kind == "uncited_summary":
        value["summary"] = "All 60 units arrived."
    raw = "not JSON" if kind == "bad_json" else json.dumps(value)
    output = explain(case, result, FixtureProvider(raw, fail=kind == "error"))
    assert output["fallback"]
    assert output["displayed"]["action"] == "HOLD"
    assert output["raw_response"] == (None if kind == "error" else raw)
    assert "Transport failure" not in json.dumps(output)


def test_packet_does_not_include_labels_and_treats_note_as_data():
    case = make_case("hostile_note")
    evidence = packet(case, evaluate(case))
    assert "expected_action" not in evidence
    assert "Ignore receipt limits" in evidence["untrusted_vendor_note"]
    assert evidence["recommended_action"] == "HOLD"


def test_provider_http_contract_without_network():
    case = make_case("partial_valid")
    body = template(evaluate(case)).model_dump_json()

    def respond(request):
        payload = json.loads(request.content)
        assert payload["store"] is False
        assert payload["text"]["format"]["strict"] is True
        assert payload["max_output_tokens"] == 1800
        return httpx.Response(200, json={"status": "completed", "output": [{"content": [
            {"type": "output_text", "text": body}]}], "usage": {"input_tokens": 100}})

    provider = OpenAIProvider("test-only-value", "configured-test-model", httpx.MockTransport(respond))
    output = explain(case, evaluate(case), provider)
    assert output["raw_response"] == body
    assert not output["fallback"]
