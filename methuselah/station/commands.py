"""Plain ordered commands that a player, an AI, a company, or a test can submit.

Commands are queued with deterministic sequence numbers and executed at the start
of the scheduled day so replays and save/load stay bit-identical.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SetPowerPolicy:
    authority: str
    priority_order: tuple[str, ...]
    reason: str = ""
    kind: str = "set_power_policy"


@dataclass(frozen=True, slots=True)
class SubmitPowerBid:
    bidder_id: str
    qty_mwh: int
    max_price: int
    on_credit: bool = False
    kind: str = "submit_power_bid"


@dataclass(frozen=True, slots=True)
class BreakReactor:
    park_id: str
    duration_days: int
    reason: str = "fault"
    kind: str = "break_reactor"


@dataclass(frozen=True, slots=True)
class RepairReactor:
    park_id: str
    reason: str = "repaired"
    kind: str = "repair_reactor"


@dataclass(frozen=True, slots=True)
class SetCreditRefusal:
    creditor_id: str
    debtor_id: str
    refused: bool
    reason: str = ""
    kind: str = "set_credit_refusal"


@dataclass(frozen=True, slots=True)
class ForgiveInvoice:
    invoice_id: int
    authority: str
    reason: str = ""
    kind: str = "forgive_invoice"


@dataclass(frozen=True, slots=True)
class AdjustStock:
    """Explicit logged scenario shock (e.g., draining a tank in a stress test)."""

    holder_id: str
    good_id: str
    delta: int
    reason: str = "scenario"
    kind: str = "adjust_stock"


@dataclass(frozen=True, slots=True)
class SetStaff:
    """Explicit logged scenario shock (e.g., removing yard staff in a test)."""

    employer_id: str
    staff: int
    reason: str = "scenario"
    kind: str = "set_staff"


@dataclass(frozen=True, slots=True)
class IssueLoan:
    lender_id: str
    borrower_id: str
    principal: int
    apr_bps: int
    collateral_shares: int = 0
    collateral_unit_value: int = 0
    kind: str = "issue_loan"


@dataclass(frozen=True, slots=True)
class SetPartnerCutoff:
    partner_id: str
    cut_off: bool
    reason: str = ""
    kind: str = "set_partner_cutoff"


Command = (
    SetPowerPolicy
    | SubmitPowerBid
    | BreakReactor
    | RepairReactor
    | SetCreditRefusal
    | ForgiveInvoice
    | AdjustStock
    | SetStaff
    | IssueLoan
    | SetPartnerCutoff
)


def command_to_dict(cmd: Command) -> dict[str, Any]:
    d = asdict(cmd)
    if "priority_order" in d:
        d["priority_order"] = list(d["priority_order"])
    return d


def command_from_dict(data: dict[str, Any]) -> Command:
    d = dict(data)
    kind = d.pop("kind")
    if kind == "set_power_policy":
        d["priority_order"] = tuple(d["priority_order"])
        return SetPowerPolicy(**d)
    if kind == "submit_power_bid":
        return SubmitPowerBid(**d)
    if kind == "break_reactor":
        return BreakReactor(**d)
    if kind == "repair_reactor":
        return RepairReactor(**d)
    if kind == "set_credit_refusal":
        return SetCreditRefusal(**d)
    if kind == "forgive_invoice":
        return ForgiveInvoice(**d)
    if kind == "adjust_stock":
        return AdjustStock(**d)
    if kind == "set_staff":
        return SetStaff(**d)
    if kind == "issue_loan":
        return IssueLoan(**d)
    if kind == "set_partner_cutoff":
        return SetPartnerCutoff(**d)
    raise ValueError(f"Unknown command kind: {kind!r}")
