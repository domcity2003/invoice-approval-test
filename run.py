"""Source-checkout entry point; no editable installation required."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from invoice_test.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main()
