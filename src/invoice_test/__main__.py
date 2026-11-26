import argparse
import json
import os
from pathlib import Path

from .domain import ImportedCase

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description="Invoice review desk and offline evaluation")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Start the local review desk")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--database", type=Path, default=ROOT / "runtime" / "review.sqlite")
    commands.add_parser("corpus", help="Recreate the seeded synthetic corpus")
    commands.add_parser("evaluate", help="Verify the frozen corpus and write offline results")
    live = commands.add_parser("explain", help="Make one explicitly requested model call on a synthetic case")
    live.add_argument("case", type=Path, help="A JSON file containing a validated synthetic Case")
    live.add_argument("--model", required=True)
    live.add_argument("--allow-live", action="store_true", help="Required; may incur API charges")
    live.add_argument("--output", type=Path, required=True)
    experiment = commands.add_parser("experiment", help="Opt-in model comparison on frozen cases")
    experiment.add_argument("--model", required=True)
    experiment.add_argument("--allow-live", action="store_true")
    experiment.add_argument("--max-calls", type=int, default=5)
    experiment.add_argument("--output", type=Path, default=ROOT / "runtime" / "model-runs.jsonl")
    score = commands.add_parser("score-experiment", help="Score saved raw outputs, including failures")
    score.add_argument("runs", type=Path)
    score.add_argument("--output", type=Path, default=ROOT / "runtime" / "model-score.json")
    args = parser.parse_args()
    if args.command == "serve":
        import uvicorn

        from .api import create_app

        uvicorn.run(create_app(args.database), host="127.0.0.1", port=args.port)
    elif args.command == "corpus":
        from .scenarios import corpus

        print(json.dumps(corpus(ROOT / "data"), indent=2))
    elif args.command == "evaluate":
        from .evaluation import evaluate_corpus

        report = evaluate_corpus(ROOT / "data", ROOT / "reports")
        print(f"Matching: {report['correct']}/{report['case_count']}. Live AI evaluation: not run.")
        if report["correct"] != report["case_count"] or report["template_validation_failures"]:
            raise SystemExit(1)
    elif args.command in {"explain", "experiment"}:
        if not args.allow_live:
            parser.error("--allow-live is required. This command makes one billable API request.")
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            parser.error("Set OPENAI_API_KEY in the process environment; do not put it in a file here.")
        from .explanations import OpenAIProvider, explain
        from .matching import evaluate

        if args.command == "experiment":
            from .experiment import run_experiment

            calls = run_experiment(ROOT / "data", args.output, OpenAIProvider(key, args.model), args.max_calls)
            print(f"Saved {calls} attempted model calls. Review raw outputs before drawing conclusions.")
        else:
            case = ImportedCase.model_validate_json(args.case.read_text(encoding="utf-8"))
            output = explain(case, evaluate(case), OpenAIProvider(key, args.model))
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps({"case_id": case.id, **output}, indent=2) + "\n", encoding="utf-8")
            print("Saved one explanation run. Inspect raw output and any fallback before using the result.")
    elif args.command == "score-experiment":
        from .experiment import score_experiment

        print(json.dumps(score_experiment(ROOT / "data", args.runs, args.output), indent=2))


if __name__ == "__main__":
    main()
