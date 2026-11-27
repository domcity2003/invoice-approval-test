from invoice_test.explanations import Explanation, explain, validate_explanation
from invoice_test.matching import evaluate
from invoice_test.scenarios import make_case


def test_template_cites_evidence_and_keeps_the_engine_action():
    case = make_case("prior_overbill")
    result = evaluate(case)
    output = explain(result)
    shown = Explanation.model_validate(output["displayed"])
    assert output["method"] == "template"
    assert shown.action == result.action == "HOLD"
    assert all(ref in result.evidence for claim in shown.claims for ref in claim.evidence_ids)
    assert validate_explanation(shown, result) == []


def test_validation_rejects_changed_action_unknown_reference_and_wrong_number():
    result = evaluate(make_case("prior_overbill"))
    value = explain(result)["displayed"]
    assert validate_explanation(Explanation.model_validate({**value, "action": "APPROVE"}), result) == [
        "recommendation_changed"]
    claims = [dict(c) for c in value["claims"]]
    claims[0]["evidence_ids"] = ["made.up.field"]
    assert "unknown_evidence" in validate_explanation(
        Explanation.model_validate({**value, "claims": claims}), result)
    claims = [dict(c) for c in value["claims"]]
    claims[0]["text"] = "999999 units received."
    assert "unsupported_number" in validate_explanation(
        Explanation.model_validate({**value, "claims": claims}), result)
    assert "uncited_number" in validate_explanation(
        Explanation.model_validate({**value, "summary": "All 60 units arrived."}), result)


def test_vendor_note_text_cannot_change_the_explanation_action():
    result = evaluate(make_case("hostile_note"))
    assert result.action == "HOLD"
    assert explain(result)["displayed"]["action"] == "HOLD"
