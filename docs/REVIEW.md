# Review record

November 26, 2026. Implementation and separate self-review passes. No independent reviewer or finance practitioner participated.

The review followed the policy and the write path, then looked for counterexamples in shared balances, duplicate identity, evidence timing, explanation validation, and the exported history.

| Finding | Consequence | Resolution and verification |
| --- | --- | --- |
| The first plan reserved quantities for held invoices | Two unresolved invoices could block one another | Only approved invoices consume units. Holds and voids have explicit regression checks. |
| Case-level checks alone miss competing invoices on a shared PO | Two reviewers could consume the same remaining receipt balance | Rebuild shared balances and validate the snapshot inside `BEGIN IMMEDIATE`. A simultaneous two-thread approval test permits only one approval. |
| Internal invoice IDs were not unique across imported cases | An imported ID collision could hide consumption in the prior-invoice calculation | Added a database uniqueness constraint and a regression test. |
| Contradictory references on an earlier approval could be ignored | The new invoice might appear supportable despite unresolved prior records | Added `PRIOR_CONFLICT`; contradictory historical references block approval. |
| Split invoice lines could require aggregate handling | Per-line comparisons could approve more than a PO line supports | Sum billed units by PO line before matching. The 120-units-against-100 regression is held. |
| Status alone was insufficient as a review revision | A repeated HOLD after a previous HOLD could reuse the same hash | Include the latest event revision in the snapshot fingerprint. Duplicate stale submissions are rejected even when status stays unchanged. |
| Calendar-shaped strings were not necessarily real dates | Impossible dates or times could enter the cutoff comparison | Validate calendar values after canonical UTC-format checks. |
| Some explanations cited quantity or price when the finding concerned an item/reference | The link existed but did not expose the relevant field | Include item, unit, PO-line, vendor, and date evidence and cite the appropriate fields. |
| Template timing metadata made otherwise identical snapshots differ | History reconstruction checks could vary without an input change | Templates carry no timing metadata, so identical inputs produce identical snapshots. |
| The static preview initially relied on exact HTML formatting | Formatting the HTML could leave an external stylesheet reference | Build the preview with format-tolerant asset replacement and verify it contains no external scripts/styles. |
| Templates inherited a 30-claim ceiling | A valid invoice with 31 matched lines could make the review queue fail to load | Let the template explain every line. An API regression imports 31 lines and checks the last citation. |
| The 200-record import limit also applied after local approvals were added | An approval could leave another invoice on the PO unreadable | Apply the limit to imported records. A regression checks that the 201-record snapshot remains readable and blocks the competing invoice with a $400 shortfall. |

The browser blocked the local HTML URL. A subsequent headless Chrome check exited without rendering, and the loopback health request could not connect. Layout, browser interactions, and a socket-served session remain unverified. The API was exercised through an in-memory ASGI test loop that rejects file-descriptor registration.

## Writing pass

Reread the saved README, policy, and review notes. Removed generic portfolio claims and kept the explanation tied to actual behavior, runnable commands, and measured results. Checked that the revision preserved the $400 example, USD-cent arithmetic, cutoff conditions, approval restrictions, and the separation between rule results and explanation wording. Public-facing files omit private career context and employer details.

## Remaining work that needs a different environment or participant

- Open the preview and run the local server on an ordinary desktop to inspect desktop/mobile layout and real form interactions.
- Confirm the GitHub Actions run after the repository is pushed; the workflow was reviewed locally before then.
- Ask a finance practitioner to critique the simplified policy before making claims about operational realism.

These are verification gaps. They are not represented as completed work or measured outcomes.
