"""Source and artifact checks without a network request or live model call."""

import ast
import json
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.assets = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if "id" in fields:
            self.ids.append(fields["id"])
        if tag == "script" and fields.get("src"):
            self.assets.append(fields["src"])
        if tag == "link" and fields.get("rel") == "stylesheet":
            self.assets.append(fields["href"])


def main():
    files = [*ROOT.glob("*.py"), *ROOT.glob("src/**/*.py"), *ROOT.glob("scripts/*.py"),
             *ROOT.glob("tests/*.py")]
    for path in files:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    markup = Markup()
    markup.feed((ROOT / "web/index.html").read_text(encoding="utf-8"))
    assert len(markup.ids) == len(set(markup.ids)), "Duplicate HTML IDs"
    for path in markup.assets:
        assert path.startswith("/static/") and (ROOT / "web" / path.removeprefix("/static/")).is_file()
    js = (ROOT / "web/app.js").read_text(encoding="utf-8")
    for element_id in re.findall(r'\$\("#([a-z-]+)"\)', js):
        assert element_id in markup.ids or f'id="{element_id}"' in js, f"Missing DOM target {element_id}"
    preview = (ROOT / "preview.html").read_text(encoding="utf-8")
    preview_markup = Markup()
    preview_markup.feed(preview)
    assert not preview_markup.assets, "Preview unexpectedly requires external assets"
    assert "window.INVOICE_PREVIEW=" in preview
    for markdown in [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md"), *ROOT.glob("reports/*.md")]:
        content = markdown.read_text(encoding="utf-8")
        for destination in re.findall(r'\]\(([^)]+)\)', content):
            if "://" not in destination and not destination.startswith("#"):
                assert (markdown.parent / destination.split("#")[0]).exists(), f"Broken link in {markdown.name}: {destination}"
    for row in ROOT.glob("data/*.json"):
        json.loads(row.read_text(encoding="utf-8"))
    node = shutil.which("node")
    if node:
        subprocess.run([node, "--check", str(ROOT / "web/app.js")], check=True)
        subprocess.run([node, str(ROOT / "scripts/check_frontend.cjs")], check=True)
    else:
        print("Node.js unavailable: frontend syntax and rendering smoke tests not run.")
    print(f"Source checks passed: {len(files)} Python files, HTML targets, local links, JSON, and standalone preview.")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, ValueError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
