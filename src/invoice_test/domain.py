"""Validated records. Business discrepancies remain records, not validation errors."""

import hashlib
import json
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Action = Literal["APPROVE", "HOLD", "ESCALATE"]
Quantity = Annotated[int, Field(strict=True, gt=0, le=1_000_000)]
Cents = Annotated[int, Field(strict=True, ge=0, le=1_000_000_000)]
Text = Annotated[str, Field(min_length=1, max_length=160)]
MAX_PRIOR_INVOICES = 200


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("*", mode="after")
    @classmethod
    def valid_dates(cls, value, info):
        if info.field_name in {"as_of", "recorded_at"}:
            datetime.fromisoformat(value)
        elif info.field_name == "date":
            date.fromisoformat(value)
        return value


class Line(Record):
    id: Text
    item: Text
    quantity: Quantity
    unit_price_cents: Cents
    unit: Text = "each"


class InvoiceLine(Line):
    po_line_id: Text


class PurchaseOrder(Record):
    id: Text
    vendor_id: Text
    lines: Annotated[tuple[Line, ...], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def unique_lines(self):
        if len({line.id for line in self.lines}) != len(self.lines):
            raise ValueError("PO line IDs must be unique")
        return self


class Invoice(Record):
    id: Text
    number: Text
    vendor_id: Text
    vendor_name: Text
    po_id: Text
    date: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    lines: Annotated[tuple[InvoiceLine, ...], Field(min_length=1, max_length=100)]
    total_cents: Cents
    currency: Text = "USD"
    other_charges_cents: Cents = 0
    note: Annotated[str, Field(max_length=2000)] = ""

    @model_validator(mode="after")
    def unique_lines(self):
        if len({line.id for line in self.lines}) != len(self.lines):
            raise ValueError("Invoice line IDs must be unique")
        return self


class Receipt(Record):
    id: Text
    po_id: Text
    po_line_id: Text
    vendor_id: Text
    item: Text
    unit: Text = "each"
    quantity: Quantity
    recorded_at: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]


class PriorInvoice(Record):
    invoice: Invoice
    status: Literal["APPROVED", "VOID", "HOLD", "ESCALATE", "REVIEW"]
    recorded_at: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]


class Case(Record):
    id: Text
    title: Text
    as_of: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]
    po: PurchaseOrder
    invoice: Invoice
    receipts: Annotated[tuple[Receipt, ...], Field(max_length=200)] = ()
    prior_invoices: tuple[PriorInvoice, ...] = ()

    @model_validator(mode="after")
    def unique_sources(self):
        for values in (self.receipts, self.prior_invoices):
            ids = [v.id if isinstance(v, Receipt) else v.invoice.id for v in values]
            if len(ids) != len(set(ids)):
                raise ValueError("Duplicate source IDs are not allowed")
        if self.invoice.id in {p.invoice.id for p in self.prior_invoices}:
            raise ValueError("The current invoice cannot also be a prior invoice")
        if self.invoice.date > self.as_of[:10]:
            raise ValueError("Invoice date cannot be after the review cutoff")
        return self


class ImportedCase(Case):
    model_config = ConfigDict(title="Case")

    prior_invoices: Annotated[tuple[PriorInvoice, ...], Field(max_length=MAX_PRIOR_INVOICES)] = ()


class Finding(Record):
    code: str
    action: Literal["HOLD", "ESCALATE"]
    message: str
    evidence_ids: tuple[str, ...]


class Balance(Record):
    line_id: str
    item: str
    ordered: int
    received: int
    previously_approved: int
    available: int
    billed: int
    unsupported_cents: int


class Result(Record):
    policy_version: str = "receipt-backed-v1"
    action: Action
    permitted_actions: tuple[Action, ...]
    findings: tuple[Finding, ...]
    balances: tuple[Balance, ...]
    evidence: dict[str, str | int]
    unsupported_cents: int


def digest(value: BaseModel | dict) -> str:
    data = value.model_dump(mode="json") if isinstance(value, BaseModel) else value
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def normalize_number(value: str) -> str:
    return "".join(value.upper().split())
