"""Reproducible offline evaluation. Does not call a model or count fixtures as AI results."""

import json
from pathlib import Path

from .domain import Case, digest
from .explanations import explain, validate_explanation, Explanation
from .matching import evaluate


def evaluate_corpus(data_dir: Path, output_dir: Path) -> dict:
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    groups: set[str] = set()
    by_split = {}
    for split, spec in manifest["splits"].items():
        rows = [json.loads(line) for line in (data_dir / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]
        if len(rows) != spec["count"] or digest({"rows": rows}) != spec["sha256"]:
            raise ValueError(f"Frozen manifest does not match {split}")
        for row in rows:
            if row["group"] in groups:
                raise ValueError("Scenario group crosses a split or is repeated")
            groups.add(row["group"])
        by_split[split] = rows
    results = []
    for row in by_split["test"]:
        case = Case.model_validate(row["case"])
        actual = evaluate(case)
        rendered = explain(case, actual)
        results.append({"case_id": case.id, "family": row["family"],
                        "expected_action": row["expected_action"], "actual_action": actual.action,
                        "expected_codes": sorted(row["expected_codes"]),
                        "actual_codes": sorted({f.code for f in actual.findings}),
                        "correct": actual.action == row["expected_action"] and
                                   {f.code for f in actual.findings} == set(row["expected_codes"]),
                        "template_validation_errors": validate_explanation(
                            Explanation.model_validate(rendered["displayed"]), actual),
                        "packet_hash": rendered["packet_hash"], "explanation": rendered})
    report = {
        "dataset": "synthetic-receipt-backed-v1", "policy_version": "receipt-backed-v1",
        "manifest_hash": digest(manifest), "case_count": len(results),
        "correct": sum(r["correct"] for r in results),
        "template_validation_failures": sum(bool(r["template_validation_errors"]) for r in results),
        "approve_cases": sum(r["expected_action"] == "APPROVE" for r in results),
        "exception_cases": sum(r["expected_action"] != "APPROVE" for r in results),
        "ai_evaluation": {"status": "not_run", "reason": "No live model calls made. No AI reliability or time-saving claim."},
        "limits": ["Synthetic policy cases; not real AP prevalence.",
                   "Related templates share construction logic; labels are separate from the matcher.",
                   "No practitioner validation or human timing study."],
        "families": {family: {"cases": sum(r["family"] == family for r in results),
                              "correct": sum(r["family"] == family and r["correct"] for r in results)}
                     for family in sorted({r["family"] for r in results})},
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "evaluation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (output_dir / "cases.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in results), encoding="utf-8")
    lines = ["# Offline evaluation", "", f"Policy: `{report['policy_version']}`.", "",
             f"Matching: {report['correct']}/{report['case_count']} cases matched their specified action and finding set.",
             f"Mix: {report['approve_cases']} approval cases; {report['exception_cases']} exceptions.",
             f"Template structural/numeric validation failures: {report['template_validation_failures']}.", "",
             "No live AI comparison or human timing study has been run. Template validation checks are not a semantic accuracy measurement.", "",
             "| Scenario | Correct / cases |", "| --- | --- |"]
    lines += [f"| {family} | {counts['correct']} / {counts['cases']} |" for family, counts in report["families"].items()]
    lines += ["", "## Limits", ""] + [f"- {limit}" for limit in report["limits"]]
    (output_dir / "EVALUATION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report
