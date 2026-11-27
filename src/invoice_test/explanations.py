"""Evidence-linked template explanations. Read-only: they describe a result and never change it."""

import re
from typing import Annotated

from pydantic import Field

from .domain import Action, Record, Result, digest

TEMPLATE_VERSION = "template-v1"


class Claim(Record):
    text: Annotated[str, Field(min_length=1, max_length=600)]
    evidence_ids: Annotated[tuple[str, ...], Field(min_length=1, max_length=12)]


class Explanation(Record):
    summary: Annotated[str, Field(min_length=1, max_length=400)]
    action: Action
    claims: Annotated[tuple[Claim, ...], Field(min_length=1)]
    next_step: Annotated[str, Field(min_length=1, max_length=400)]


def template(result: Result) -> Explanation:
    steps = {
        "APPROVE": "Review the source records, then approve if you agree.",
        "HOLD": "Request the missing evidence or corrected invoice, then review the updated case.",
        "ESCALATE": "Ask the purchasing or finance owner to resolve the conflicting records or exception.",
    }
    claims = [Claim(text=f.message, evidence_ids=f.evidence_ids) for f in result.findings]
    for b in result.balances:
        claims.append(Claim(
            text=f"{b.item}: {b.billed} billed; {b.received} received; {b.previously_approved} "
                 f"previously approved; {b.available} available.",
            evidence_ids=tuple(f"balance.{b.line_id}.{k}" for k in
                               ("billed", "received", "previously_approved", "available"))))
    if not claims:
        claims = [Claim(text="Invoice references are available for review.", evidence_ids=("invoice.number",))]
    return Explanation(summary={
        "APPROVE": "This invoice matches the available order and receipt evidence.",
        "HOLD": "Resolve the exception before approving this invoice.",
        "ESCALATE": "This invoice needs a decision from the purchasing or finance owner.",
    }[result.action], action=result.action, claims=tuple(claims), next_step=steps[result.action])


def validate_explanation(explanation: Explanation, result: Result) -> list[str]:
    errors = []
    if explanation.action != result.action:
        errors.append("recommendation_changed")
    for claim in explanation.claims:
        if any(ref not in result.evidence for ref in claim.evidence_ids):
            errors.append("unknown_evidence")
        # Conservative numeric check, not a semantic truth judge. Currency is represented in cents.
        allowed = {str(result.evidence[ref]) for ref in claim.evidence_ids if ref in result.evidence}
        for number in re.findall(r"(?<![\w-])\d+(?:\.\d+)?(?![\w-])", claim.text):
            if number not in allowed:
                errors.append("unsupported_number")
    if re.search(r"\d", explanation.summary + explanation.next_step):
        errors.append("uncited_number")
    return sorted(set(errors))


def explain(result: Result) -> dict:
    displayed = template(result)
    evidence = {"policy_version": result.policy_version, "recommended_action": result.action,
                "findings": [f.model_dump(mode="json") for f in result.findings],
                "evidence": result.evidence}
    return {"method": "template", "version": TEMPLATE_VERSION,
            "evidence_hash": digest(evidence), "displayed": displayed.model_dump(mode="json")}
