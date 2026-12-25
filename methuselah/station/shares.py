"""Exact numbered founding share certificates (1..60,000) with liens.

Fixes Astra Finding #9: ownership, dividend rights, and collateral liens all
live directly on the numbered certificate ranges. Foreclosure settles against
agreed valuation and releases liens cleanly on full repayment.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class ShareRange:
    start: int                 # 1-indexed inclusive
    end: int                   # 1-indexed inclusive
    holder: str                # account_id ('group:...' or 'person:...' or lender id)
    lien_loan_id: int | None = None

    @property
    def count(self) -> int:
        return self.end - self.start + 1


class ShareRegistry:
    """Run-length-encoded exact registry for all 60,000 numbered certificates."""

    def __init__(self, ranges: list[ShareRange], total_expected: int = 60_000) -> None:
        self.ranges: list[ShareRange] = ranges
        self.total_expected: int = total_expected
        self.foreclosures_total: int = 0
        self.shares_foreclosed_total: int = 0

    @classmethod
    def build(cls, allocations: list[tuple[str, int]], total_expected: int = 60_000) -> "ShareRegistry":
        ranges: list[ShareRange] = []
        cursor = 1
        for holder, qty in allocations:
            if qty <= 0:
                continue
            ranges.append(ShareRange(start=cursor, end=cursor + qty - 1, holder=holder))
            cursor += qty
        reg = cls(ranges, total_expected=total_expected)
        reg.check_invariants()
        return reg

    def check_invariants(self) -> None:
        cursor = 1
        for r in self.ranges:
            if r.start != cursor or r.end < r.start:
                raise AssertionError(f"Corrupt share range [{r.start},{r.end}] expected start {cursor}")
            cursor = r.end + 1
        if cursor - 1 != self.total_expected:
            raise AssertionError(f"Share total {cursor - 1} != expected {self.total_expected}")

    def counts_by_holder(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.ranges:
            out[r.holder] = out.get(r.holder, 0) + r.count
        return out

    def count_for_holder(self, holder: str, *, unencumbered_only: bool = False) -> int:
        total = 0
        for r in self.ranges:
            if r.holder == holder and (not unencumbered_only or r.lien_loan_id is None):
                total += r.count
        return total

    def count_pledged_to_loan(self, loan_id: int) -> int:
        return sum(r.count for r in self.ranges if r.lien_loan_id == loan_id)

    def pledge_shares(self, holder: str, qty: int, loan_id: int) -> int:
        """Place a lien on up to `qty` unencumbered numbered certificates of `holder`."""
        if qty <= 0:
            return 0
        pledged = 0
        idx = 0
        while idx < len(self.ranges) and pledged < qty:
            r = self.ranges[idx]
            if r.holder != holder or r.lien_loan_id is not None:
                idx += 1
                continue
            take = min(r.count, qty - pledged)
            if take == r.count:
                r.lien_loan_id = loan_id
                pledged += take
                idx += 1
            else:
                head = ShareRange(start=r.start, end=r.start + take - 1, holder=r.holder, lien_loan_id=loan_id)
                r.start += take
                self.ranges.insert(idx, head)
                pledged += take
                idx += 2
        self._coalesce()
        return pledged

    def release_lien(self, loan_id: int) -> int:
        """Release all share liens attached to `loan_id` (on full payoff or foreclosure close)."""
        released = 0
        for r in self.ranges:
            if r.lien_loan_id == loan_id:
                r.lien_loan_id = None
                released += r.count
        if released:
            self._coalesce()
        return released

    def foreclose_shares(self, loan_id: int, new_holder: str, max_qty: int) -> int:
        """Seize up to `max_qty` certificates pledged to `loan_id` and transfer to `new_holder`."""
        if max_qty <= 0:
            return 0
        seized = 0
        idx = 0
        while idx < len(self.ranges) and seized < max_qty:
            r = self.ranges[idx]
            if r.lien_loan_id != loan_id:
                idx += 1
                continue
            take = min(r.count, max_qty - seized)
            if take == r.count:
                r.holder = new_holder
                r.lien_loan_id = None
                seized += take
                idx += 1
            else:
                head = ShareRange(start=r.start, end=r.start + take - 1, holder=new_holder, lien_loan_id=None)
                r.start += take
                self.ranges.insert(idx, head)
                seized += take
                idx += 2
        if seized > 0:
            self.foreclosures_total += 1
            self.shares_foreclosed_total += seized
            self._coalesce()
        return seized

    def _coalesce(self) -> None:
        if len(self.ranges) <= 1:
            return
        merged: list[ShareRange] = [self.ranges[0]]
        for r in self.ranges[1:]:
            prev = merged[-1]
            if prev.end + 1 == r.start and prev.holder == r.holder and prev.lien_loan_id == r.lien_loan_id:
                prev.end = r.end
            else:
                merged.append(r)
        self.ranges = merged

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_expected": self.total_expected,
            "foreclosures_total": self.foreclosures_total,
            "shares_foreclosed_total": self.shares_foreclosed_total,
            "ranges": [[r.start, r.end, r.holder, r.lien_loan_id] for r in self.ranges],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ShareRegistry":
        reg = cls(
            ranges=[ShareRange(int(a), int(b), str(h), l) for a, b, h, l in data["ranges"]],
            total_expected=int(data["total_expected"]),
        )
        reg.foreclosures_total = int(data["foreclosures_total"])
        reg.shares_foreclosed_total = int(data["shares_foreclosed_total"])
        return reg
