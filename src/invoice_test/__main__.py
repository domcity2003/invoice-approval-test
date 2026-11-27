import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description="Invoice review desk and offline evaluation")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Start the local review desk")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--database", type=Path, default=ROOT / "runtime" / "review.sqlite")
    commands.add_parser("corpus", help="Recreate the seeded synthetic corpus")
    commands.add_parser("evaluate", help="Verify the frozen corpus and write offline results")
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
        print(f"Matching: {report['correct']}/{report['case_count']}.")
        if report["correct"] != report["case_count"] or report["template_validation_failures"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
