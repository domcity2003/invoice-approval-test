# Invoice Approval Test

Read README.md, docs/POLICY.md, and docs/BUILD.md before making changes.
Use synthetic inputs only. Do not read or copy credentials or private documents.
Keep money in integer cents. Approval is a database transaction, never an LLM decision.
Every bug in financial logic needs a regression case with independently calculated expectations.
Keep model outputs separate from displayed fallbacks in evaluation.
Before closing a milestone: review the diff, run relevant checks, and record findings in docs/REVIEW.md.
Before release: run the clean-start path, full tests, lint, and browser QA. Keep limitations explicit.
Do not publish the repository or deploy it publicly without Dominic's instruction.
