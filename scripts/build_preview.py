"""Build a self-contained, read-only preview from the same Python engine and UI."""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invoice_test.domain import ImportedCase  # noqa: E402
from invoice_test.scenarios import demo_cases, make_case  # noqa: E402
from invoice_test.store import Store  # noqa: E402


def build():
    with tempfile.TemporaryDirectory() as temporary:
        store = Store(Path(temporary) / "preview.duckdb")
        for case in demo_cases():
            store.import_case(case)
        selected = store.snapshot("demo-prior_overbill")
        store.decide("demo-prior_overbill", selected["snapshot_hash"], "HOLD", "Demo reviewer",
                     "Only 40 units remain available after the earlier approval. Request a corrected invoice or another receipt.")
        rows = [{**row, "history": store.history(row["case"]["id"])} for row in store.list_cases()]
    # Stable illustrative timestamps keep the generated preview diff reviewable.
    for row in rows:
        for event in row["history"]:
            event["created_at"] = "2026-11-26T15:10:00+00:00"
    payload = {"cases": rows, "evaluation": json.loads((ROOT / "reports" / "evaluation.json").read_text(encoding="utf-8"))}
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    import re

    html = re.sub(r'<link rel="stylesheet" href="/static/styles.css"\s*/?>',
                  lambda _: f"<style>{css}</style>", html)
    html = re.sub(r'^[ \t]*<script src="/static/app.js" defer></script>\r?\n', "", html,
                  flags=re.MULTILINE)
    html = html.replace('href="/"', 'href="#main"')
    data = json.dumps(payload, sort_keys=True).replace("<", "\\u003c")
    html = html.replace("</body>", f"<script>window.INVOICE_PREVIEW={data};</script>\n<script>{js}</script>\n</body>")
    output = ROOT / "preview.html"
    output.write_text(html, encoding="utf-8")
    (ROOT / "data" / "example-case.json").write_text(make_case("partial_valid", "import-example").model_dump_json(indent=2) + "\n", encoding="utf-8")
    (ROOT / "data" / "case.schema.json").write_text(json.dumps(ImportedCase.model_json_schema(), indent=2) + "\n", encoding="utf-8")
    print(f"Built {output.name}: {len(rows)} synthetic cases, read-only, no network requests.")


if __name__ == "__main__":
    build()
