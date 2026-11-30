# The Invoice Approval Test

An accounts-payable review desk that compares invoices with purchase orders and goods receipts, then saves decisions with the evidence behind them.

**[Try the interactive demo](https://domcity2003.github.io/invoice-approval-test/preview.html)** · [Run locally](#run-locally) · [Control matrix](CONTROLS.md)

[![Invoice review desk showing the queue, purchase order, goods received, invoice, and $400 receipt shortfall.](docs/review-desk.png)](https://domcity2003.github.io/invoice-approval-test/preview.html)

*The first demo case holds a $1,200 invoice. Of 100 cartons ordered, 60 arrived and 20 were already approved. The new invoice bills 60 against 40 available, leaving $400 unsupported.*

The browser demo lets you inspect all 16 fictional cases. The local app supports imports, decisions, new receipts, and exports.

## Run locally

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, one command starts the desk with pinned dependencies and Python 3.12. The app runs locally without an API key or database server.

```powershell
uv run --no-project --python 3.12 --with-requirements requirements.lock python run.py serve
```

To use a virtual environment directly:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python run.py serve
```

On macOS/Linux, use `.venv/bin/python` in place of `.venv\Scripts\python`.

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). The application seeds 16 fictional cases on the first start. Decisions persist in `runtime/review.duckdb`. When you upgrade an existing default session, the first start copies `runtime/review.sqlite` into DuckDB and keeps the original SQLite file. Close the previous app before upgrading. For a fresh review session, start with a new database path:

```powershell
.venv\Scripts\python run.py serve --database runtime/another-session.duckdb --port 8766
```

## Try these cases

| Case | What to inspect |
| --- | --- |
| Earlier invoice uses part of the receipt | 60 received − 20 previously approved = 40 available; 60 billed creates a $400 shortfall |
| Partial delivery, correct bill | The same available quantity supports a 40-unit bill |
| Receipt entered after review cutoff | A source record exists but cannot support the earlier review |
| Same amount, different invoice number | Similarity triggers escalation; it is not proof of a duplicate |
| One line exceeds the receipt | A passing line does not make the whole invoice approvable |
| Vendor note requests approval | Document text cannot change the matching policy |

Use **Source records** to trace an explanation to its fields. Record a hold or escalation with a reason, then open **History** to see the saved snapshot. Add a receipt to an open case to rerun matching. Approving or voiding an invoice updates the shared PO balance. **Export review** downloads the current case and its history as JSON.

The import button accepts the structure in [data/example-case.json](data/example-case.json). The full schema is in [data/case.schema.json](data/case.schema.json). Inputs are structured records; PDF extraction is outside this release.

## What is checked

The matching engine returns the specified action and finding set on **100/100 test cases, all synthetic and written alongside the policy** (30 approvals, 70 exceptions), so the score shows the rules behave as specified, not how they would perform on real invoices. Full results and assumptions: [reports/EVALUATION.md](reports/EVALUATION.md).

The test suite covers exact money arithmetic, cumulative quantities, duplicate imports, competing approvals, stale snapshots, voids, evidence timing, saved history, and explanation checks. A bounded quantity check exercises 162 combinations of ordered, received, prior-approved, and billed units.

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python run.py evaluate
.venv\Scripts\python scripts/check.py
```

The last command also checks the frontend using Node.js, if installed. [docs/QA.md](docs/QA.md) records the checks actually run and the environment limitations. A GitHub Actions workflow repeats the tests, evaluation, and checks on every push.

## Review exceptions in SQL

After saving a hold or escalation with a finding, stop the desk and export the exception summary or the evidence behind each finding.

```powershell
.venv\Scripts\python run.py exceptions
.venv\Scripts\python run.py exceptions --detail
```

[The SQL views](src/invoice_test/sql/exception_reports.sql) read the saved decision snapshots. Their findings and evidence stay tied to the decision even after new receipts change the current match. The [control matrix](CONTROLS.md) maps each check to its risk, owner, frequency, evidence and test.

## Why rules decide

Every approval follows the same rules and cites the fields behind each finding. The matching query checks the source records and calculates balances. Python uses those results to choose the permitted actions and render the evidence.

## How it is built

Python and Pydantic validate the records. [DuckDB SQL](src/invoice_test/sql/matching.sql) joins invoice and receipt lines to the PO, applies the cutoff and duplicate checks, and computes remaining quantities and shortfalls. A file-backed DuckDB ledger records review events. FastAPI serves the HTML/CSS/JavaScript interface from the same process.

Approval reconstructs the shared PO balance in a write transaction and checks the evidence version before saving. A second reviewer cannot approve using a stale balance. Only approved invoices consume units; holds do not reserve inventory. Each event keeps the case, policy, findings, and displayed explanation used for that decision.

| Read | Purpose |
| --- | --- |
| [docs/POLICY.md](docs/POLICY.md) | Financial rules, state changes, timing, and the worked example |
| [docs/BUILD.md](docs/BUILD.md) | Build sequence and implementation decisions |
| [docs/REVIEW.md](docs/REVIEW.md) | Review findings, fixes, and verification |
| [docs/QA.md](docs/QA.md) | Release checks and known gaps |
| [THIRD_PARTY.md](THIRD_PARTY.md) | Open-source dependencies and prior art |

The review record separates automated checks from self-review; no independent practitioner review is claimed.

## Limits

All company names and transactions are fictional. The policy covers one company, USD, whole-unit physical goods, and exact references. It does not handle credits, returns, services, tolerance bands, or payment execution. Additional charges and other currencies require escalation.

Reviewer names are local labels. The app binds to loopback and runs as a single local process. Production use would need identity, authorization, operational controls, and validation against an actual AP policy. The app only appends events and opens a read-only connection for audit queries. The local database owner can modify the file directly.

Receipt shortfalls use PO prices. They exclude price discrepancies and can overlap across competing invoices. The reported amounts are simulated exceptions, not demonstrated savings.

MIT license for original code. Dependencies retain their own licenses.
