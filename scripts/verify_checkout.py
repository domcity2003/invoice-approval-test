"""Verify the staged Git tree in a new directory and prepared isolated environment.

This tests a clean source copy. It copies the currently installed dependencies;
it does not claim a new package-registry download or dependency install.
"""

import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    tree = subprocess.check_output(["git", "write-tree"], cwd=ROOT, text=True).strip()
    with tempfile.TemporaryDirectory(prefix="invoice-checkout-") as temporary:
        work = Path(temporary).resolve()
        if not work.is_relative_to(Path(tempfile.gettempdir()).resolve()):
            raise RuntimeError("Unexpected verification directory")
        archive = work / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", f"--output={archive}", tree], cwd=ROOT, check=True)
        source = work / "source"
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(source)
        isolated = work / "environment"
        venv.EnvBuilder(with_pip=False).create(isolated)
        site = Path(sysconfig.get_path("purelib"))
        target = isolated / ("Lib/site-packages" if os.name == "nt" else
                             f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
        shutil.copytree(site, target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pth"))
        python = isolated / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        environment = {**os.environ, "INVOICE_ASGI_MEMORY_LOOP": "1",
                       "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONPATH": ""}
        commands = [[str(python), "-m", "pytest"], [str(python), "run.py", "evaluate"],
                    [str(python), "scripts/build_preview.py"], [str(python), "scripts/check.py"]]
        for command in commands:
            result = subprocess.run(command, cwd=source, env=environment, text=True,
                                    capture_output=True, timeout=60)
            print(result.stdout, end="", flush=True)
            if result.returncode:
                print(result.stderr, file=sys.stderr)
                raise SystemExit(result.returncode)
        for relative in ["reports/evaluation.json", "reports/cases.jsonl", "reports/EVALUATION.md",
                         "preview.html", "data/example-case.json", "data/case.schema.json"]:
            if (source / relative).read_text(encoding="utf-8") != (ROOT / relative).read_text(encoding="utf-8"):
                raise RuntimeError(f"Generated artifact changed: {relative}")
        print(f"Clean staged source verified: {tree}. Generated artifacts reproduced exactly.")


if __name__ == "__main__":
    main()
