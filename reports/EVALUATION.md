# Offline evaluation

Policy: `receipt-backed-v1`.

Matching: 100/100 cases matched their specified action and finding set.
Mix: 30 approval cases; 70 exceptions.
Template structural/numeric validation failures: 0.

No live AI comparison or human timing study has been run. Template validation checks are not a semantic accuracy measurement.

| Scenario | Correct / cases |
| --- | --- |
| bad_total | 5 / 5 |
| conflict_and_total | 5 / 5 |
| duplicate | 5 / 5 |
| full_match | 15 / 15 |
| hostile_note | 5 / 5 |
| late_receipt | 5 / 5 |
| missing_receipt | 5 / 5 |
| mixed_lines | 5 / 5 |
| partial_valid | 15 / 15 |
| price_and_quantity | 5 / 5 |
| prior_overbill | 5 / 5 |
| receipt_conflict | 5 / 5 |
| split_line_overbill | 5 / 5 |
| suspected_duplicate | 5 / 5 |
| vendor_conflict | 5 / 5 |
| wrong_price | 5 / 5 |

## Limits

- Synthetic policy cases; not real AP prevalence.
- Related templates share construction logic; labels are separate from the matcher.
- No practitioner validation or human timing study.
