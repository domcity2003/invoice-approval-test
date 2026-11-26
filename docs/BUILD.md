# Build record

Started November 26, 2026. Implementation and review: Codex; exact serving model ID unavailable.

## Milestones

| Milestone | Completion evidence | Status |
| --- | --- | --- |
| Policy and examples | Written decisions; manually calculated partial-delivery examples | Complete |
| Matching | Labeled cases and quantity invariants pass | Complete |
| Review desk | Import, compare, decide, reopen history; shared PO concurrency checked in memory | Complete; normal browser session unverified |
| Explanations | Templates; structured provider adapter; invalid output fallback | Complete; live model experiment optional and unrun |
| Evaluation | Frozen corpus, leakage/group check, replayable offline report | Complete for synthetic rules and templates |
| Release | Review record, 68 tests, source-copy verification, README, standalone preview | Local candidate verified within the environment's limits; visual QA blocked; see QA.md |

## Working method

Finish one runnable slice at a time. After each milestone, switch from implementation to a separate review pass: read the policy and code, look for counterexamples, and record findings in REVIEW.md. This is a self-review unless another reviewer is explicitly identified. A passing test run alone does not close a finding.

For each defect, record the trigger, financial or user consequence, fix, and verification. Fix incorrect approvals, lost decisions, duplicate consumption, and misleading evidence before moving on. Document smaller presentation issues and resolve them in the polish pass.

## Decisions

- Use FastAPI, Pydantic, SQLite, and pytest. Serve a small HTML/CSS/JavaScript interface from the same process. The original plan proposed Streamlit; a custom interface gives better control over the evidence layout without adding a separate frontend toolchain. A bounded exhaustive test covers quantity invariants without a new dependency.
- Only approved invoices consume receipt-backed units. Held/review invoices do not reserve stock. Two pending invoices cannot block each other, but approval must recheck the shared PO in a write transaction.
- Demo data, offline checks, and model experiments have separate labels. Do not present fixture output as a live AI result.
- No payment execution, production authentication, ERP integration, or public deployment in this release.
- Keep the repository private/local until publication is requested. This workspace permits creation here; no changes to sibling projects.
