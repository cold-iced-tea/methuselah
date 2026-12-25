"""Single-period power allocation: explicit priority policy + shared bid auction.

Enforces Rule 4:
- Scarce power is allocated once per day under an explicit, visible policy.
- Life support (`air`, `heat`) comes first by default.
- A named authority (`ceres-council`) can change priority_order, and that is logged.
- Remainder goes to bids; a person and a company bid through the exact same
  function (`submit_power_bid`) on the exact same terms and face the exact same
  non-payment penalty (`apply_power_nonpayment_penalty`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import StationConfig
from .ledger import Ledger
from .models import Firm, PowerBid, PowerPolicy, ResidentUnit

PRIORITY_TIER_TO_FIRM: dict[str, str] = {
    "air": "air-plant",
    "heat": "ring-housing",
    "food": "ceres-vats",
    "ice": "polar-ice",
    "propellant": "propellant-plant",
    "port": "port-yard",
    "workshop": "belt-workshop-placeholder",
}


@dataclass(slots=True)
class PowerAllocationResult:
    day: int
    available_capacity_mwh: int
    priority_allocations: dict[str, int]
    auction_allocations: dict[str, int]
    total_allocations: dict[str, int]
    clearing_price: int
    generated_mwh: int
    curtailed_mwh: int
    waste_heat_mwh: int
    fuel_burned_g: int
    parts_used: int
    batches: int
    penalties: list[dict[str, Any]] = field(default_factory=list)
    rejected_bids: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "day": self.day,
            "available_capacity_mwh": self.available_capacity_mwh,
            "priority_allocations": dict(self.priority_allocations),
            "auction_allocations": dict(self.auction_allocations),
            "total_allocations": dict(self.total_allocations),
            "clearing_price": self.clearing_price,
            "generated_mwh": self.generated_mwh,
            "curtailed_mwh": self.curtailed_mwh,
            "waste_heat_mwh": self.waste_heat_mwh,
            "fuel_burned_g": self.fuel_burned_g,
            "parts_used": self.parts_used,
            "batches": self.batches,
            "penalties": list(self.penalties),
            "rejected_bids": list(self.rejected_bids),
        }


def get_ban_until(
    bidder_id: str,
    firms: dict[str, Firm],
    residents: dict[str, ResidentUnit],
) -> int:
    if bidder_id in firms:
        return firms[bidder_id].power_bid_banned_until
    if bidder_id in residents:
        return residents[bidder_id].power_bid_banned_until
    return -1


def set_ban_until(
    bidder_id: str,
    until_day: int,
    firms: dict[str, Firm],
    residents: dict[str, ResidentUnit],
) -> None:
    if bidder_id in firms:
        firms[bidder_id].power_bid_banned_until = until_day
    elif bidder_id in residents:
        residents[bidder_id].power_bid_banned_until = until_day


def submit_power_bid(
    bids: list[PowerBid],
    next_seq: int,
    *,
    day: int,
    bidder_id: str,
    qty_mwh: int,
    max_price: int,
    on_credit: bool,
    firms: dict[str, Firm],
    residents: dict[str, ResidentUnit],
    ledger: Ledger,
    purpose: str = "general",
) -> tuple[bool, str, int]:
    """Single shared bid submission function used by BOTH people and companies."""
    if qty_mwh <= 0 or max_price <= 0:
        return False, "invalid_bid", next_seq
    if not ledger.is_domestic(bidder_id):
        return False, "unknown_bidder", next_seq
    ban_until = get_ban_until(bidder_id, firms, residents)
    if day < ban_until:
        return False, "bidder_suspended", next_seq
    if on_credit and not ledger.credit_allowed("ceres-power", bidder_id):
        return False, "credit_refused", next_seq
    bids.append(
        PowerBid(
            seq=next_seq,
            bidder_id=bidder_id,
            qty_mwh=qty_mwh,
            max_price=max_price,
            on_credit=on_credit,
            purpose=purpose,
        )
    )
    return True, "accepted", next_seq + 1


def apply_power_nonpayment_penalty(
    *,
    day: int,
    bidder_id: str,
    unpaid_amount: int,
    cfg: StationConfig,
    ledger: Ledger,
    firms: dict[str, Firm],
    residents: dict[str, ResidentUnit],
) -> dict[str, Any]:
    """Identical non-payment penalty for BOTH a person and a company (Rule 4)."""
    fine = max(1, (unpaid_amount * cfg.power_nonpayment_fine_bps) // 10_000)
    banned_until = day + cfg.power_bid_ban_days
    set_ban_until(bidder_id, banned_until, firms, residents)
    ledger.set_credit_refusal("ceres-power", bidder_id, True)
    # Create explicit open penalty invoice on both books (stays open until paid/defaulted/forgiven!)
    fine_inv = ledger.create_invoice(
        day=day,
        due_day=day + 30,
        seller_id="ceres-power",
        buyer_id=bidder_id,
        good_id="power_nonpayment_fine",
        qty=1,
        unit_price=fine,
        note="auction_nonpayment_penalty",
    )
    return {
        "day": day,
        "bidder_id": bidder_id,
        "unpaid_amount": unpaid_amount,
        "fine": fine,
        "fine_invoice_id": fine_inv.id,
        "banned_until_day": banned_until,
        "credit_refused": True,
    }


def allocate_power(
    *,
    day: int,
    available_mwh: int,
    policy: PowerPolicy,
    priority_requests: dict[str, int],
    auction_bids: list[PowerBid],
    cfg: StationConfig,
    ledger: Ledger,
    firms: dict[str, Firm],
    residents: dict[str, ResidentUnit],
) -> PowerAllocationResult:
    """Allocate scarce power ONCE for the day: priority tiers first, remainder to bids."""
    remaining_mwh = max(0, available_mwh)
    priority_allocs: dict[str, int] = {}
    auction_allocs: dict[str, int] = {}
    total_allocs: dict[str, int] = {}
    penalties: list[dict[str, Any]] = []
    rejected_bids: list[dict[str, Any]] = []

    power_firm = firms["ceres-power"]

    # 1. Allocate priority tiers in explicit policy.priority_order at regulated base_tariff
    for tier in policy.priority_order:
        firm_id = PRIORITY_TIER_TO_FIRM.get(tier, tier)
        req = max(0, priority_requests.get(tier, 0))
        if req <= 0 or remaining_mwh <= 0:
            continue
        grant = min(req, remaining_mwh)
        # Priority life-support utilities may carry open bills if cash-tight unless credit explicitly blocked
        allow_cr = ledger.credit_allowed("ceres-power", firm_id)
        if not allow_cr:
            affordable = ledger.balance(firm_id) // max(1, policy.base_tariff)
            grant = min(grant, affordable)
        if grant <= 0:
            continue
        posting = ledger.post_service_sale(
            day=day,
            seller_id="ceres-power",
            buyer_id=firm_id,
            service_id="power",
            qty=grant,
            unit_price=policy.base_tariff,
            allow_credit=allow_cr,
            due_days=30,
            note=f"priority:{tier}",
        )
        if posting is not None:
            remaining_mwh -= grant
            priority_allocs[firm_id] = priority_allocs.get(firm_id, 0) + grant
            total_allocs[firm_id] = total_allocs.get(firm_id, 0) + grant
            power_firm.revenue_month += posting.total
            if firm_id in firms:
                firms[firm_id].expense_month += posting.total

    # 2. Auction remaining MWh among all bids (companies & individuals on identical terms!)
    eligible_bids = [b for b in auction_bids if b.max_price >= policy.base_tariff and b.qty_mwh > 0]
    # Deterministic sort: highest price first, then submission order
    eligible_bids.sort(key=lambda b: (-b.max_price, b.seq))

    # Determine uniform clearing price before settlement
    tentative_rem = remaining_mwh
    clearing_price = policy.base_tariff
    for b in eligible_bids:
        if tentative_rem <= 0:
            clearing_price = max(clearing_price, b.max_price)
            break
        if b.qty_mwh <= tentative_rem:
            tentative_rem -= b.qty_mwh
        else:
            # Marginal bid partially filled -> sets uniform clearing price!
            clearing_price = max(clearing_price, b.max_price)
            tentative_rem = 0
            break

    # Settle winning bids in price order
    for b in eligible_bids:
        if remaining_mwh <= 0:
            rejected_bids.append({"bidder_id": b.bidder_id, "qty_mwh": b.qty_mwh, "max_price": b.max_price, "reason": "capacity_exhausted"})
            continue
        if b.max_price < clearing_price:
            rejected_bids.append({"bidder_id": b.bidder_id, "qty_mwh": b.qty_mwh, "max_price": b.max_price, "reason": "outbid"})
            continue

        win_qty = min(b.qty_mwh, remaining_mwh)
        bill = win_qty * clearing_price
        cash_avail = ledger.balance(b.bidder_id)

        if cash_avail < bill and not b.on_credit:
            # Bidder committed to a spot bid and failed to pay -> IDENTICAL penalty for person or company!
            pen = apply_power_nonpayment_penalty(
                day=day,
                bidder_id=b.bidder_id,
                unpaid_amount=bill - cash_avail,
                cfg=cfg,
                ledger=ledger,
                firms=firms,
                residents=residents,
            )
            penalties.append(pen)
            rejected_bids.append({"bidder_id": b.bidder_id, "qty_mwh": win_qty, "max_price": b.max_price, "reason": "failed_to_pay"})
            continue

        posting = ledger.post_service_sale(
            day=day,
            seller_id="ceres-power",
            buyer_id=b.bidder_id,
            service_id="power",
            qty=win_qty,
            unit_price=clearing_price,
            allow_credit=b.on_credit,
            due_days=30,
            note=f"auction:{b.purpose}",
        )
        if posting is None:
            rejected_bids.append({"bidder_id": b.bidder_id, "qty_mwh": win_qty, "max_price": b.max_price, "reason": "credit_refused"})
            continue

        remaining_mwh -= win_qty
        auction_allocs[b.bidder_id] = auction_allocs.get(b.bidder_id, 0) + win_qty
        total_allocs[b.bidder_id] = total_allocs.get(b.bidder_id, 0) + win_qty
        power_firm.revenue_month += posting.total
        if b.bidder_id in firms:
            firms[b.bidder_id].expense_month += posting.total
        elif b.bidder_id in residents:
            residents[b.bidder_id].bought_spare_power_mwh += win_qty

    return PowerAllocationResult(
        day=day,
        available_capacity_mwh=available_mwh,
        priority_allocations=priority_allocs,
        auction_allocations=auction_allocs,
        total_allocations=total_allocs,
        clearing_price=clearing_price,
        generated_mwh=0,
        curtailed_mwh=0,
        waste_heat_mwh=0,
        fuel_burned_g=0,
        parts_used=0,
        batches=0,
        penalties=penalties,
        rejected_bids=rejected_bids,
    )
