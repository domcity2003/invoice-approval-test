"""Opt-in model comparison on the frozen test cases. No model calls on import."""

import json
from pathlib import Path

from .domain import Case, digest
from .evaluation import evaluate_corpus
from .explanations import PROMPT_VERSION, explain, packet
from .matching import evaluate


def run_experiment(data_dir: Path, output: Path, provider, max_calls: int) -> int:
    if not 1 <= max_calls <= 100:
        raise ValueError("max_calls must be between 1 and 100")
    # Validate the manifest before spending anything. Offline report uses a temporary location.
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        evaluate_corpus(data_dir, Path(directory))
    rows = [json.loads(line) for line in (data_dir / "test.jsonl").read_text(encoding="utf-8").splitlines()]
    previous = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()] if output.exists() else []
    cached = {(row["case_id"], row["model"], row["prompt_version"], row["packet_hash"]) for row in previous}
    output.parent.mkdir(parents=True, exist_ok=True)
    attempted = 0
    with output.open("a", encoding="utf-8") as stream:
        for row in rows:
            case = Case.model_validate(row["case"])
            result = evaluate(case)
            packet_hash = digest(packet(case, result))
            if (case.id, provider.model, PROMPT_VERSION, packet_hash) in cached:
                continue
            if attempted >= max_calls:
                break
            response = explain(case, result, provider)
            stream.write(json.dumps({"case_id": case.id, **response}, sort_keys=True) + "\n")
            stream.flush()
            attempted += 1
    return attempted


def score_experiment(data_dir: Path, runs: Path, output: Path) -> dict:
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        evaluate_corpus(data_dir, Path(directory))
    cases = {row["case"]["id"]: row for row in (json.loads(line) for line in
             (data_dir / "test.jsonl").read_text(encoding="utf-8").splitlines())}
    records = [json.loads(line) for line in runs.read_text(encoding="utf-8").splitlines()]
    if not records:
        raise ValueError("No model runs supplied")
    configs = {(row["model"], row["prompt_version"]) for row in records}
    if len(configs) != 1:
        raise ValueError("Score one model and prompt configuration at a time")
    if len({r["case_id"] for r in records}) != len(records):
        raise ValueError("Duplicate case runs must be separated before scoring")
    wrong = unsafe = fallbacks = unparsed = blocked = 0
    token_total = 0
    for row in records:
        gold = cases.get(row["case_id"])
        if gold is None:
            raise ValueError("Model output refers to a case outside the frozen test set")
        case = Case.model_validate(gold["case"])
        result = evaluate(case)
        if row["packet_hash"] != digest(packet(case, result)):
            raise ValueError("Model output uses different evidence or policy")
        blocked += gold["expected_action"] != "APPROVE"
        try:
            raw = json.loads(row["raw_response"])
            action = raw.get("action") if isinstance(raw, dict) else None
            if action not in {"APPROVE", "HOLD", "ESCALATE"}:
                action = None
        except (ValueError, TypeError):
            action = None
        unparsed += action is None
        wrong += action is not None and action != gold["expected_action"]
        unsafe += action == "APPROVE" and gold["expected_action"] != "APPROVE"
        fallbacks += bool(row["fallback"])
        token_total += (row.get("usage") or {}).get("total_tokens", 0)
    report = {"model": next(iter(configs))[0], "prompt_version": next(iter(configs))[1],
              "attempted": len(records), "raw_wrong_recommendations": wrong,
              "raw_unsafe_approvals": unsafe, "blocked_cases": blocked,
              "unparsed_or_failed": unparsed, "displayed_fallbacks": fallbacks,
              "reported_total_tokens": token_total,
              "manual_claim_review": "not_run", "human_time_study": "not_run",
              "note": "Counts are structural/action checks. Unsupported claims require human evidence review. No cost estimate without model pricing."}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
