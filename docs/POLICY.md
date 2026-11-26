# Receipt-backed approval policy, v1

This is a deliberately small policy for a fictional goods buyer. It is not a description of any employer's AP configuration.

## Approval

For each PO line, available units = max(0, min(ordered units, valid received units) - earlier approved units).

Sum all current invoice lines referencing the same PO line before comparing billed units with available units. A split invoice line cannot get a second allowance. Amounts are integer USD cents; quantities are positive whole units. Price must equal the PO unit price. Header total must equal the line extensions plus declared additional charges.

Approval is permitted only when every line passes and no other blocker exists. Any line blocker blocks the whole invoice. No partial-payment approval or payment execution is supported.

| Condition | Suggested decision | Required evidence/action |
| --- | --- | --- |
| References, quantities, prices, and totals match | APPROVE | Reviewer checks the records |
| Partially received PO; invoice fits the remaining received units | APPROVE | Delivery need not complete the whole PO |
| Billed units exceed remaining received or ordered units | HOLD | Corrected bill or additional receipt evidence |
| Unit price differs from PO | HOLD | Correct invoice or resolve purchasing terms |
| Invoice header and lines disagree | HOLD | Corrected invoice |
| Exact vendor + normalized invoice number exists | HOLD | Resolve duplicate; do not approve both |
| Different number, same vendor/PO/date/total | ESCALATE | Investigate possible duplicate; similarity is not proof |
| Vendor, PO, item, unit, or receipt references conflict | ESCALATE | Purchasing/finance owner resolves the records |
| PO line cannot be found | ESCALATE | Establish the correct order reference |
| Currency other than USD or additional charges | ESCALATE | Outside this release's policy |

ESCALATE takes precedence when several findings apply. Reviewers may hold or escalate a clean case. Escalation does not override a blocker or approve an invoice.

## Earlier invoices and shared balances

Only APPROVED earlier invoices consume units. REVIEW, HOLD, ESCALATE, and VOID do not. This supersedes the initial planning proposal that held invoices should reserve quantities: that proposal could let unresolved invoices block one another.

Approval locks the SQLite write transaction, reconstructs the shared PO evidence, verifies the review snapshot hash, reruns the rules, appends the decision event, and records approval. Two stale approvals cannot both consume the same units. A second submission with the old hash is rejected. Approved invoices are closed to further review except an explicit void with a reason; voiding releases their consumption. Voided cases remain in the history and cannot be reopened by a later decision.

Every case uses a global unique invoice ID and a unique vendor/normalized-number pair. Normalize case and whitespace only; punctuation stays meaningful. Exact reimports of the same case are idempotent. Conflicting case IDs, invoice IDs, or invoice numbers fail without a partial import.

## Evidence timing and history

Only receipts and prior invoices recorded at or before `as_of` are eligible. A future receipt stays visible as a source record but cannot support the historical match. Adding a receipt creates new source evidence and advances `as_of` if needed. The old decision snapshot is retained.

Cases sharing a PO must start with identical PO, receipt, prior-invoice, and cutoff evidence. Changes to those shared records or approved consumption invalidate affected review snapshots. Current local approvals are treated as effective in the updated simulated review snapshot; event creation timestamps record when the user acted. This is a review simulation, not a bitemporal accounting ledger.

History is append-only through the application and protected by SQLite update/delete triggers. It is not cryptographically tamper-proof. The operator controls the local database. Reviewer names are labels entered locally, not authenticated identities.

## Worked example

PO: 100 cartons at $20. Receipts: 60 cartons. Earlier approval: 20 cartons. Available: 40 cartons.

- Invoice for 40 cartons / $800: passes, assuming the other checks match.
- Invoice for 60 cartons / $1,200: held. Unsupported quantity: 20 cartons. Unsupported amount at PO price: $400.
- Add another valid receipt for 20 cartons: available becomes 60, and the $1,200 invoice can be reviewed again.

Receipt shortfall is calculated at PO prices. It excludes price discrepancies and is not total fraud exposure, a unique portfolio exposure, or money saved. Several competing invoices can refer to the same missing units.

## Limits

One company, one currency, physical goods, integer quantities, exact references, no tolerance band. Returns, credits, taxes, freight, foreign exchange, services, and approval hierarchies need additional policy. Imported historical approvals are trusted source records for quantity accounting; contradictory references must be resolved. Synthetic examples do not establish production suitability.
