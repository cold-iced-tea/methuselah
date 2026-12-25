"""Founding shares registry (60,000 numbered certificates) and water agreement contract.

From docs/history.md:
- About 60,000 physical numbered certificates (1..60,000), one per worker at
  the 2105 takeover.
- Each certificate = 1 vote + 1/60,000 cut of the water royalty pool, passing
  whole to one heir.
- Serious families keep a service running and refuse to proxy votes unless
  wiped out. Checked-out families may sign their vote to a company for a cash
  advance against next year's water money.
- Duty clause: 1 duty shift per share per month; worked by holder or hired out.
- Sale is possible and very rare, from ruin.

Represented with exact run-length-encoded integer ranges [start, end] so all
60,000 numbered certificates use only a few KB of memory and serialize instantly.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .calibration import val

TOTAL_SHARES = int(val("macro", "total_founding_shares"))


@dataclass(slots=True)
class ShareRange:
    start: int  # 1-indexed inclusive
    end: int    # 1-indexed inclusive
    holder: str  # 'cohort:<id>' or person id
    proxy: str | None  # company id holding vote, or None if direct
    proxy_until_day: int
    serious: bool

    @property
    def count(self) -> int:
        return self.end - self.start + 1


@dataclass(slots=True)
class WaterContract:
    """Ordinary contract: first call on Ceres water at a fixed price until end_day."""

    id: str
    seller: str
    buyer: str
    yearly_quota: int
    fixed_price: int
    start_day: int
    end_day: int
    called_this_year: int = 0
    total_called: int = 0
    active: bool = True
    renewed: bool = False
    year_index: int = 0


class ShareRegistry:
    """Exact tracker for 60,000 numbered founding share certificates."""

    def __init__(self, ranges: list[ShareRange] | None = None) -> None:
        self.ranges: list[ShareRange] = ranges or []
        self.duty_worked_total = 0
        self.duty_hired_total = 0
        self.duty_worked_month = 0
        self.duty_hired_month = 0
        self.sales_from_ruin = 0
        self.inheritances = 0
        self.heirs_drifted_out = 0
        self.heirs_stepped_up = 0
        self.proxies_signed = 0
        self.proxies_expired = 0
        self.history: list[dict[str, Any]] = []

    @classmethod
    def from_cohorts(cls, cohorts: dict[str, Any], total: int = TOTAL_SHARES) -> "ShareRegistry":
        ranges: list[ShareRange] = []
        cursor = 1
        for c in cohorts.values():
            if c.shares <= 0:
                continue
            if cursor > total:
                break
            take = min(c.shares, total - cursor + 1)
            ranges.append(ShareRange(
                start=cursor,
                end=cursor + take - 1,
                holder=c.account_id,
                proxy=None,
                proxy_until_day=-1,
                serious=c.serious,
            ))
            cursor += take
        if cursor <= total and ranges:
            # Assign any rounding remainder cleanly to the last shareholder cohort
            ranges[-1].end = total
        return cls(ranges)

    def total_shares(self) -> int:
        return sum(r.count for r in self.ranges)

    def check_invariants(self, expected: int = TOTAL_SHARES) -> None:
        tot = self.total_shares()
        if tot != expected:
            raise AssertionError(f"Share count mismatch: total={tot} expected={expected}")
        # Confirm strictly contiguous 1..expected with no gaps or overlaps
        cursor = 1
        for r in self.ranges:
            if r.start != cursor or r.end < r.start:
                raise AssertionError(f"Corrupt share range [{r.start},{r.end}] expected start {cursor}")
            cursor = r.end + 1

    def split_out_one(self, old_holder: str, new_holder: str) -> int | None:
        """Detach 1 exact numbered certificate from `old_holder` to `new_holder`."""
        for idx, r in enumerate(self.ranges):
            if r.holder == old_holder:
                cert_num = r.start
                new_r = ShareRange(
                    start=cert_num, end=cert_num, holder=new_holder,
                    proxy=r.proxy, proxy_until_day=r.proxy_until_day, serious=r.serious,
                )
                if r.count == 1:
                    self.ranges[idx] = new_r
                else:
                    r.start += 1
                    self.ranges.insert(idx, new_r)
                return cert_num
        return None

    def transfer_some(
        self,
        old_holder: str,
        new_holder: str,
        qty: int,
        clear_proxy: bool = True,
        new_serious: bool | None = None,
    ) -> int:
        """Transfer up to `qty` whole certificates from `old_holder` to `new_holder`."""
        moved = 0
        idx = 0
        while idx < len(self.ranges) and moved < qty:
            r = self.ranges[idx]
            if r.holder != old_holder:
                idx += 1
                continue
            take = min(r.count, qty - moved)
            np = None if clear_proxy else r.proxy
            nu = -1 if clear_proxy else r.proxy_until_day
            ns = r.serious if new_serious is None else new_serious
            if take == r.count:
                r.holder = new_holder
                r.proxy = np
                r.proxy_until_day = nu
                r.serious = ns
                moved += take
                idx += 1
            else:
                head = ShareRange(
                    start=r.start, end=r.start + take - 1,
                    holder=new_holder, proxy=np, proxy_until_day=nu, serious=ns,
                )
                r.start += take
                self.ranges.insert(idx, head)
                moved += take
                idx += 2
        self._coalesce()
        return moved

    def grant_proxy(self, holder: str, qty: int, company_id: str, until_day: int) -> int:
        """Sign vote proxy over up to `qty` unproxied certificates of `holder`."""
        signed = 0
        idx = 0
        while idx < len(self.ranges) and signed < qty:
            r = self.ranges[idx]
            if r.holder != holder or r.proxy is not None:
                idx += 1
                continue
            take = min(r.count, qty - signed)
            if take == r.count:
                r.proxy = company_id
                r.proxy_until_day = until_day
                signed += take
                idx += 1
            else:
                head = ShareRange(
                    start=r.start, end=r.start + take - 1,
                    holder=r.holder, proxy=company_id, proxy_until_day=until_day, serious=r.serious,
                )
                r.start += take
                self.ranges.insert(idx, head)
                signed += take
                idx += 2
        self.proxies_signed += signed
        self._coalesce()
        return signed

    def flip_seriousness(self, holder: str, qty: int, to_serious: bool) -> int:
        """Flip up to `qty` certificates of `holder` between serious and checked-out."""
        flipped = 0
        idx = 0
        while idx < len(self.ranges) and flipped < qty:
            r = self.ranges[idx]
            if r.holder != holder or r.serious == to_serious or r.proxy is not None:
                idx += 1
                continue
            take = min(r.count, qty - flipped)
            if take == r.count:
                r.serious = to_serious
                flipped += take
                idx += 1
            else:
                head = ShareRange(
                    start=r.start, end=r.start + take - 1,
                    holder=r.holder, proxy=None, proxy_until_day=-1, serious=to_serious,
                )
                r.start += take
                self.ranges.insert(idx, head)
                flipped += take
                idx += 2
        if to_serious:
            self.heirs_stepped_up += flipped
        else:
            self.heirs_drifted_out += flipped
        self._coalesce()
        return flipped

    def expire_proxies(self, day: int) -> int:
        expired = 0
        for r in self.ranges:
            if r.proxy is not None and day >= r.proxy_until_day:
                expired += r.count
                r.proxy = None
                r.proxy_until_day = -1
        if expired > 0:
            self.proxies_expired += expired
            self._coalesce()
        return expired

    def _coalesce(self) -> None:
        if len(self.ranges) <= 1:
            return
        merged: list[ShareRange] = [self.ranges[0]]
        for r in self.ranges[1:]:
            prev = merged[-1]
            if (
                prev.end + 1 == r.start
                and prev.holder == r.holder
                and prev.proxy == r.proxy
                and prev.proxy_until_day == r.proxy_until_day
                and prev.serious == r.serious
            ):
                prev.end = r.end
            else:
                merged.append(r)
        self.ranges = merged

    def vote_tally(self) -> dict[str, Any]:
        serious_direct = 0
        checked_out_direct = 0
        proxies: dict[str, int] = {}
        by_holder_count: dict[str, int] = {}
        for r in self.ranges:
            cnt = r.count
            by_holder_count[r.holder] = by_holder_count.get(r.holder, 0) + cnt
            if r.proxy is not None:
                proxies[r.proxy] = proxies.get(r.proxy, 0) + cnt
            elif r.serious:
                serious_direct += cnt
            else:
                checked_out_direct += cnt
        return {
            "total": serious_direct + checked_out_direct + sum(proxies.values()),
            "serious_direct": serious_direct,
            "checked_out_direct": checked_out_direct,
            "proxied_total": sum(proxies.values()),
            "proxies": proxies,
            "holders_distinct": len(by_holder_count),
            "duty_worked_total": self.duty_worked_total,
            "duty_hired_total": self.duty_hired_total,
            "sales_from_ruin": self.sales_from_ruin,
            "inheritances": self.inheritances,
            "heirs_drifted_out": self.heirs_drifted_out,
            "heirs_stepped_up": self.heirs_stepped_up,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "ranges": [[r.start, r.end, r.holder, r.proxy, r.proxy_until_day, r.serious] for r in self.ranges],
            "duty_worked_total": self.duty_worked_total,
            "duty_hired_total": self.duty_hired_total,
            "duty_worked_month": self.duty_worked_month,
            "duty_hired_month": self.duty_hired_month,
            "sales_from_ruin": self.sales_from_ruin,
            "inheritances": self.inheritances,
            "heirs_drifted_out": self.heirs_drifted_out,
            "heirs_stepped_up": self.heirs_stepped_up,
            "proxies_signed": self.proxies_signed,
            "proxies_expired": self.proxies_expired,
            "history": self.history,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ShareRegistry":
        reg = cls([ShareRange(*row) for row in data["ranges"]])
        reg.duty_worked_total = int(data["duty_worked_total"])
        reg.duty_hired_total = int(data["duty_hired_total"])
        reg.duty_worked_month = int(data["duty_worked_month"])
        reg.duty_hired_month = int(data["duty_hired_month"])
        reg.sales_from_ruin = int(data["sales_from_ruin"])
        reg.inheritances = int(data["inheritances"])
        reg.heirs_drifted_out = int(data.get("heirs_drifted_out", 0))
        reg.heirs_stepped_up = int(data.get("heirs_stepped_up", 0))
        reg.proxies_signed = int(data["proxies_signed"])
        reg.proxies_expired = int(data["proxies_expired"])
        reg.history = list(data["history"])
        return reg
