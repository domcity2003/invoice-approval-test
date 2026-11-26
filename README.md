# The Invoice Approval Test

An accounts-payable review desk. Compare an invoice with its purchase order and receipt history, inspect the exceptions, and record a decision with the evidence attached.

The example that opens first: 100 cartons ordered, 60 received, and 20 already approved on an earlier invoice. A new invoice bills 60. Only 40 are available, so the invoice is held with a $400 receipt shortfall. A separate case shows a valid partial bill passing the same policy.

![Invoice review desk: queue, three-way match, quantity reconciliation and cited explanation](docs/review-desk.png)

**[Open the read-only preview](preview.html)** — download the HTML file and open it in a browser. Everything is included in that one file. The full local app below supports imports, decisions, new receipts, and exports.

## Run locally

Python 3.12 is the tested version. No API key, Node build, or external service is needed to use the review desk.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python run.py serve
```

On macOS/Linux, use `.venv/bin/python` in place of `.venv\Scripts\python`.

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). The application seeds 16 fictional cases on the first start. Decisions persist in `runtime/review.sqlite`; restarting does not reset them. For a fresh review session, start with a new database path:

```powershell
.venv\Scripts\python run.py serve --database runtime/another-session.sqlite --port 8766
```

To use uv, run `uv venv --python 3.12` followed by `uv pip sync requirements.lock`; the remaining commands are unchanged. The lock file pins the tested application and test dependencies.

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

The matching engine matches the specified action and finding set on **100/100 synthetic test cases**, with 30 approval cases and 70 exceptions. Full results and assumptions: [reports/EVALUATION.md](reports/EVALUATION.md).

The test suite covers exact money arithmetic, cumulative quantities, duplicate imports, competing approvals, stale snapshots, voids, evidence timing, saved history, and explanation failures. A bounded quantity check exercises 162 combinations of ordered, received, prior-approved, and billed units.

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python run.py evaluate
.venv\Scripts\python scripts/check.py
```

The last command also checks the frontend using Node.js, if installed. [docs/QA.md](docs/QA.md) records the checks actually run and the environment limitations. A workflow is provided for GitHub Actions; it has not been run remotely.

## The AI experiment

The desk uses deterministic rules and clear templates. An optional OpenAI adapter can explain the **same findings and evidence** for comparison. It has no approval tools or database access. Invalid output falls back to the template while preserving the raw response and failure reason.

The model is given the engine's findings and suggested action. This tests explanation faithfulness, rather than asking a model to discover the match. An opt-in runner uses frozen cases, limits calls per invocation, caches completed attempts, and scores saved raw recommendations separately from displayed fallbacks.

**No live AI comparison or reviewer timing study has been run.** Controlled provider fixtures test the integration and failure paths. There is no claimed AI accuracy, productivity improvement, or money saved. Instructions and scoring limits are in [docs/EXPERIMENT.md](docs/EXPERIMENT.md).

## How it is built

Python and Pydantic validate the records. A pure function computes findings and quantity balances. SQLite records review events and serializes approval writes. FastAPI serves a small HTML/CSS/JavaScript interface from the same process.

Approval reconstructs the shared PO balance in a write transaction and checks the evidence version before saving. A second reviewer cannot approve using a stale balance. Only approved invoices consume units; holds do not reserve inventory. Each event keeps the case, policy, findings, and displayed explanation used for that decision.

| Read | Purpose |
| --- | --- |
| [docs/POLICY.md](docs/POLICY.md) | Financial rules, state changes, timing, and the worked example |
| [docs/BUILD.md](docs/BUILD.md) | Build sequence and implementation decisions |
| [docs/REVIEW.md](docs/REVIEW.md) | Review findings, fixes, and verification |
| [docs/QA.md](docs/QA.md) | Release checks and known gaps |
| [THIRD_PARTY.md](THIRD_PARTY.md) | Open-source dependencies and prior art |

The review record identifies automated checks and self-review separately; no independent practitioner review is claimed.

## Limits

All company names and transactions are fictional. The policy covers one company, USD, whole-unit physical goods, and exact references. It does not handle credits, returns, services, tolerance bands, or payment execution. Additional charges and other currencies require escalation.

Reviewer names are local labels, not authenticated identities. The app binds to loopback and is intended for a local demonstration. Production use would need identity, authorization, operational controls, and validation against an actual AP policy. The event history is append-only through the app and protected by SQLite triggers; the local database owner can still alter the file.

Receipt shortfalls use PO prices. They exclude price discrepancies and can overlap across competing invoices. The reported amounts are simulated exceptions, not demonstrated savings.

MIT license for original code. Dependencies retain their own licenses.
