# Comparing explanation methods

The question is whether a model can explain the rules' findings more usefully while staying faithful to the evidence. The model is supplied the rule result; this is not a test of autonomous invoice matching.

## Before calling a model

Use the frozen corpus and record the exact model identifier, prompt version, policy version, and manifest hash. Keep the template baseline unchanged. The existing offline report contains no live model results.

Configure `OPENAI_API_KEY` in the process environment through your normal credential setup. The application does not load a `.env` file or print the value. Select a model that supports the Responses API's strict structured outputs. Model compatibility must be verified when running; HTTP contract tests use controlled responses.

```powershell
.venv\Scripts\python run.py experiment --model YOUR_MODEL_ID --allow-live --max-calls 5 --output runtime/model-runs.jsonl
.venv\Scripts\python run.py score-experiment runtime/model-runs.jsonl
```

`--allow-live` is required. Each invocation makes at most `--max-calls` requests, with a maximum of 100 and a default of five. Each request has a 25-second timeout, an 1,800-output-token limit, and no automatic retries. Prior attempts with the same case, model, prompt version, and evidence hash are skipped. A failed attempt is retained; use a new output file for an explicitly planned rerun. Dollar spending depends on the selected model and input size; use provider-side spending limits. The runner does not enforce a dollar budget.

The first five cases are ordinary approval cases. This is a contract smoke test, not an exception reliability estimate. Use the whole set for the planned comparison, preserving the call limit across deliberate invocations.

One-case mode is also available:

```powershell
.venv\Scripts\python run.py explain data/example-case.json --model YOUR_MODEL_ID --allow-live --output runtime/one-case.json
```

## Output and scoring

Each saved run includes raw output, parsed action when available, displayed explanation, fallback reason, evidence hash, model ID, prompt version, generation settings, token usage when supplied, and latency. The raw response is retained even when it is rejected for display. Transport exception details are discarded to avoid logging credentials or request headers.

The scorer checks that runs refer to the same test evidence and one model/prompt configuration. It reports attempted cases, incorrect raw recommendations, raw approvals on blocked cases, unparsed/failed outputs, and displayed fallbacks. Read these as counts with denominators: wrong recommendations among parsed outputs, unsafe approvals among blocked cases, and failures/fallbacks among attempts. Do not silently discard failed calls. Token counts are not a dollar cost estimate.

Schema, reference-ID, action, and conservative numeric validation run automatically. These do not establish semantic truth. A model can cite an existing field and still describe it incorrectly. Natural-language unsupported claims and citation correctness need manual review of both methods against the source evidence.

For each factual claim, record the case ID, claim text, evidence IDs, supported/unsupported judgment, and citation correctness. Have a second reviewer check unsafe recommendations, disagreements, and a predetermined sample of the rest. If there is only one reviewer, report that. Preserve model outputs and original scores when a failure leads to changes; use fresh cases for a new final claim.

## Optional reviewer study

Use identical source access in both conditions. Randomize case assignment and order; give each reviewer each case once. Balance case difficulty and explanation method across reviewers. Record correctness, decision time, confidence, and reviewer experience.

A small 4–6-person pilot can find usability issues and suggest a direction. It cannot support a broad productivity claim. Report errors along with time, and label a self-run timing exercise separately from independent reviewer results.

## Data limitations

The corpus has 100 development, 40 validation, and 100 test cases with separate PO groups. Two combined conditions are reserved for the test split. All are generated from a small set of known synthetic scenario specifications. The expected answers are specified separately from the matcher, but the case author and engine developer were the same assistant. Treat the current matching score as policy regression evidence; it does not establish generalization to real invoices.
