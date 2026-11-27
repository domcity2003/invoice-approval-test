# Release QA

November 26, 2026. Local build, original code under MIT. All input examples and generated records are synthetic.

## Checks

| Check | Method | Result |
| --- | --- | --- |
| Financial and workflow suite | pytest, including competing approvals, stale snapshots, and import size boundaries | 59 tests passed |
| Quantity bounds | Exhaustive 3 × 3 × 3 × 6 grid inside a financial test | 162 combinations passed |
| Frozen synthetic corpus | Verify manifest, separate expected actions/finding sets, group disjointness | 100/100 test cases matched |
| Baseline output validation | Evidence IDs and conservative numeric checks | 0 template validation failures on test cases |
| Explanation validation | Changed action, unknown evidence ID, unsupported or uncited number are rejected | Passed |
| Frontend source | Node syntax check and rendering/state harness | Checked by `scripts/check.py`; no browser-layout claim |
| Artifact structure | Python parsing, DOM-target IDs, JSON, relative documentation links, standalone preview assets | Checked by `scripts/check.py` |
| Fresh source copy | Clean source tree with the tested dependency set | Passed; all 59 tests, offline evaluation, frontend checks, and artifact reproduction |
| Visual browser QA | Local-file preview and headless Chrome launch | Browser blocked local URL; headless process exited before rendering |
| Socket-served app | Attempted loopback start/health request | Environment disallows local socket connections; not completed |
| Remote CI | GitHub Actions workflow (`actions/checkout@v7`, `actions/setup-python@v7`) | Runs on each push; result appears on the repository's Actions tab. Not yet seen at the time of writing |
| Reviewer time | Human study | Not run |

## Reproduce the checks

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python run.py evaluate
.venv\Scripts\python scripts/build_preview.py
.venv\Scripts\python scripts/check.py
```

On a socket-restricted Windows agent, set `INVOICE_ASGI_MEMORY_LOOP=1` for pytest. That selects a test-only event loop with an in-memory wake mechanism. It supports in-process ASGI requests and rejects file-descriptor registration; it neither opens sockets nor changes the application's production loop. The build also disabled automatic pytest plugin loading to keep the prepared environment isolated.

The environment could not download packages from PyPI. Its isolated virtual environment was prepared from existing installed distributions, and `requirements.lock` records the 22 tested distributions. A new network-based dependency installation has not been verified. No virtual environment, runtime database, copied dependency source, or credential is tracked.

There is one non-failing dependency warning: the pinned Starlette test client deprecates its HTTPX transport in favor of HTTPX2. The current tests pass using HTTPX. No warning is suppressed in the test configuration.

## Manual acceptance path

On a normal local desktop, run `python run.py serve` and check:

1. First case: $400 unsupported at PO prices; approval disabled. Each evidence link opens the corresponding field.
2. Valid partial bill: approval available. Save a decision with reviewer and reason; verify history and JSON export.
3. Held overbill: record a hold, add a new 20-unit receipt, and verify the current match changes while the old event retains its snapshot.
4. Missing/late receipt and duplicate cases: verify the findings and escalation behavior remain understandable.
5. Import `data/example-case.json` twice: one case added, second import idempotent.
6. Search for an absent invoice: empty state. Return to the full queue and switch filters.
7. View Method & results: 100/100 synthetic matching and the stated limits.
8. Check at desktop width and about 390 px: queue, records table, dialogs, and controls remain usable. Tab through the controls, switch detail tabs with arrow keys, and close dialogs with Escape.

The standalone preview disables mutations and uses in-memory copies of synthetic records. Its illustrative hold event has a fixed timestamp for reproducible builds.

## Final checkout verification

Verified the staged tree in a separate temporary checkout and a new virtual environment with the prepared dependency set. All 59 tests passed, the 100-case offline evaluation passed, and frontend and source checks passed. The report, raw offline results, example case, schema, and single-file preview reproduced exactly.

`scripts/verify_checkout.py` repeats this check against the staged Git tree. It intentionally excludes `.pth` files when preparing dependencies, so source imports come from the new checkout. It does not claim that a new PyPI install was tested.
