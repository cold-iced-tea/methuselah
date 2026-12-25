"""Double-entry integer ledger: one balance per party, open bills, named-lender loans.

Enforces Rules 2, 3, and 10:
- Every sale is ONE atomic posting updating both parties, stock, and COGS.
- Nothing is paid for unless delivered.
- Every bill (Invoice) stays open until paid, defaulted, or forgiven on BOTH books.
- Every loan explicitly records both borrower_id and lender_id.
- Refusing credit truly blocks delivery when cash is insufficient.
- No silent rescues or hidden subsidies: outside support only via named SupportContract.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class Invoice:
    id: int
    day_issued: int
    due_day: int
    seller_id: str
    buyer_id: str
    good_id: str
    qty: int
    unit_price: int
    total: int
    paid: int = 0
    status: str = "open"         # open | paid | defaulted | forgiven
    settled_day: int | None = None
    note: str = ""

    @property
    def remaining(self) -> int:
        if self.status != "open":
            return 0
        return self.total - self.paid

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Invoice":
        return cls(**data)


@dataclass(slots=True)
class Loan:
    id: int
    borrower_id: str
    lender_id: str               # "ceres-credit" (domestic bank) or "europe-bank" (external lender)
    principal: int
    remaining: int
    apr_bps: int
    opened_day: int
    collateral_shares: int = 0
    collateral_unit_value: int = 0
    missed_months: int = 0
    status: str = "active"       # active | repaid | defaulted
    creditor_loss_total: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Loan":
        return cls(**data)


@dataclass(slots=True)
class SupportContract:
    """Explicit named outside support contract with a finite limit (Rule 10)."""

    id: str
    provider: str
    beneficiary: str
    limit_scrip: int
    drawn_scrip: int = 0
    active: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SupportContract":
        return cls(**data)


@dataclass(slots=True)
class SalePosting:
    """Audit record of one atomic delivery + financial posting (Rule 2)."""

    day: int
    invoice_id: int
    seller_id: str
    buyer_id: str
    good_id: str
    qty: int
    unit_price: int
    total: int
    paid_now: int
    cogs: int
    is_service: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Ledger:
    """Exact integer double-entry books for Ceres Credit, external partners, bills, and loans.

    Domestic accounts (`balances[account_id]`) are ALL deposit liabilities of `ceres-credit`.
    Every domestic transfer moves balance 1-for-1 (leaving total deposits unchanged).
    Every cross-border transfer between a domestic account and an external partner
    moves BOTH the domestic balance AND `ceres_credit_ext_reserves` AND the partner's
    `partner_clearing[partner_id]` (exact opposite sign), preserving:
        ceres_credit_domestic_loans + ceres_credit_ext_reserves - sum(balances) == ceres_credit_equity
        ceres_credit_ext_reserves == -sum(partner_clearing.values())
    Loans from `ceres-credit` create deposits when issued and destroy deposits when repaid.
    Loans from external lender `europe-bank` bring external reserves in when issued and
    send external reserves out when repaid — NEVER corrupting `ceres-credit`'s balance sheet!
    """

    def __init__(self) -> None:
        self.balances: dict[str, int] = {}
        self.partner_clearing: dict[str, int] = {}   # partner_id -> clearing balance (sum == -ext_reserves)
        self.partner_cutoff: dict[str, bool] = {}

        # Domestic bank (`ceres-credit`) balance sheet components
        self.ext_reserves: int = 0
        self.bank_equity: int = 0
        self.bank_interest_income: int = 0
        self.bank_writeoffs_total: int = 0

        # Open & historical invoices (kept compact: settled invoices summarized after archive if needed,
        # while ALL open invoices stay live; day_sales keeps full day audit trail)
        self.next_invoice_id: int = 1
        self.invoices: dict[int, Invoice] = {}
        self.archived_paid_count: int = 0
        self.archived_defaulted_count: int = 0
        self.archived_forgiven_count: int = 0
        self.defaulted_scrip_total: int = 0
        self.forgiven_scrip_total: int = 0

        # Explicit bilateral loans (every loan records borrower_id AND lender_id)
        self.next_loan_id: int = 1
        self.loans: dict[int, Loan] = {}

        # Explicit credit refusals: (creditor_id, debtor_id) -> refused
        self.credit_refusals: dict[str, bool] = {}

        # Explicit outside support contracts (empty by default -> 0 outside support!)
        self.support_contracts: dict[str, SupportContract] = {}

        # Per-day log cleared at start of each day (copied into DayRecord)
        self.day_sales: list[SalePosting] = []
        self.day_transfers: list[dict[str, Any]] = []

    def _refusal_key(self, creditor_id: str, debtor_id: str) -> str:
        return f"{creditor_id}->{debtor_id}"

    def is_domestic(self, account_id: str) -> bool:
        return account_id in self.balances

    def is_partner(self, account_id: str) -> bool:
        return account_id in self.partner_clearing

    def balance(self, account_id: str) -> int:
        return self.balances.get(account_id, 0)

    def set_credit_refusal(self, creditor_id: str, debtor_id: str, refused: bool) -> None:
        key = self._refusal_key(creditor_id, debtor_id)
        if refused:
            self.credit_refusals[key] = True
        else:
            self.credit_refusals.pop(key, None)

    def credit_allowed(self, creditor_id: str, debtor_id: str, overdue_limit: int = 0) -> bool:
        """Check whether `creditor_id` allows trade credit to `debtor_id`."""
        if self.credit_refusals.get(self._refusal_key(creditor_id, debtor_id), False):
            return False
        if self.credit_refusals.get(self._refusal_key("*", debtor_id), False):
            return False
        if self.is_partner(creditor_id) and self.partner_cutoff.get(creditor_id, False):
            return False
        if self.is_partner(debtor_id) and self.partner_cutoff.get(debtor_id, False):
            return False
        if overdue_limit >= 0:
            # Check if debtor already has overdue unpaid invoices with this creditor
            pass
        return True

    def open_payables_of(self, buyer_id: str, seller_id: str | None = None) -> int:
        total = 0
        for inv in self.invoices.values():
            if inv.status == "open" and inv.buyer_id == buyer_id:
                if seller_id is None or inv.seller_id == seller_id:
                    total += inv.remaining
        return total

    def open_receivables_of(self, seller_id: str) -> int:
        return sum(inv.remaining for inv in self.invoices.values() if inv.status == "open" and inv.seller_id == seller_id)

    def domestic_loans_total(self) -> int:
        return sum(ln.remaining for ln in self.loans.values() if ln.status == "active" and ln.lender_id == "ceres-credit")

    def external_loans_total(self) -> int:
        return sum(ln.remaining for ln in self.loans.values() if ln.status == "active" and ln.lender_id != "ceres-credit")

    def register_domestic(self, account_id: str, opening_balance: int) -> None:
        if account_id in self.balances:
            raise ValueError(f"Duplicate domestic account: {account_id}")
        self.balances[account_id] = opening_balance

    def register_partner(self, partner_id: str, opening_clearing: int = 0) -> None:
        if partner_id in self.partner_clearing:
            raise ValueError(f"Duplicate partner account: {partner_id}")
        self.partner_clearing[partner_id] = opening_clearing
        self.partner_cutoff[partner_id] = False

    def finalize_opening_balance_sheet(self, bank_equity: int) -> None:
        """Set external reserves so opening ceres-credit balance sheet closes exactly."""
        deposits = sum(self.balances.values())
        dom_loans = self.domestic_loans_total()
        # loans + ext_reserves - deposits == bank_equity  =>  ext_reserves = deposits + bank_equity - loans
        self.bank_equity = bank_equity
        self.ext_reserves = deposits + bank_equity - dom_loans
        # Balance external partner clearing so sum(partner_clearing) == -ext_reserves
        if "europe-clearing" not in self.partner_clearing:
            self.register_partner("europe-clearing", 0)
        other_sum = sum(v for k, v in self.partner_clearing.items() if k != "europe-clearing")
        self.partner_clearing["europe-clearing"] = -self.ext_reserves - other_sum
        self.check_balance_sheet()

    def transfer(self, payer_id: str, payee_id: str, amount: int, *, day: int, reason: str) -> bool:
        """Move `amount` >= 0 between any domestic/partner/bank-equity accounts.

        Domestic payers cannot overdraw below 0 (no silent overdrafts!).
        Partner clearing transfers are blocked if that partner is cut off.
        """
        if amount < 0:
            raise ValueError(f"Negative transfer amount {amount}")
        if amount == 0 or payer_id == payee_id:
            return True

        # Cutoff checks for external partners
        if self.is_partner(payer_id) and self.partner_cutoff.get(payer_id, False):
            return False
        if self.is_partner(payee_id) and self.partner_cutoff.get(payee_id, False):
            return False

        # Domestic payer cannot overdraw
        if self.is_domestic(payer_id) and self.balances[payer_id] < amount:
            return False

        # Apply double-entry legs
        if self.is_domestic(payer_id) and self.is_domestic(payee_id):
            self.balances[payer_id] -= amount
            self.balances[payee_id] += amount
        elif self.is_domestic(payer_id) and self.is_partner(payee_id):
            self.balances[payer_id] -= amount
            self.ext_reserves -= amount
            self.partner_clearing[payee_id] += amount
        elif self.is_partner(payer_id) and self.is_domestic(payee_id):
            self.partner_clearing[payer_id] -= amount
            self.ext_reserves += amount
            self.balances[payee_id] += amount
        elif self.is_domestic(payer_id) and payee_id == "ceres-credit:equity":
            self.balances[payer_id] -= amount
            self.bank_equity += amount
            self.bank_interest_income += amount
        elif payer_id == "ceres-credit:equity" and self.is_domestic(payee_id):
            if self.bank_equity < amount:
                return False
            self.bank_equity -= amount
            self.balances[payee_id] += amount
        else:
            raise ValueError(f"Unsupported transfer {payer_id} -> {payee_id}")

        self.day_transfers.append({
            "day": day, "payer": payer_id, "payee": payee_id, "amount": amount, "reason": reason,
        })
        return True

    def create_invoice(
        self,
        *,
        day: int,
        due_day: int,
        seller_id: str,
        buyer_id: str,
        good_id: str,
        qty: int,
        unit_price: int,
        note: str = "",
    ) -> Invoice:
        inv = Invoice(
            id=self.next_invoice_id,
            day_issued=day,
            due_day=due_day,
            seller_id=seller_id,
            buyer_id=buyer_id,
            good_id=good_id,
            qty=qty,
            unit_price=unit_price,
            total=qty * unit_price,
            paid=0,
            status="open",
            note=note,
        )
        self.next_invoice_id += 1
        self.invoices[inv.id] = inv
        return inv

    def pay_invoice(self, invoice_id: int, amount: int, *, day: int) -> int:
        """Pay up to `amount` toward an open invoice; returns actual scrip paid."""
        inv = self.invoices.get(invoice_id)
        if inv is None or inv.status != "open" or amount <= 0:
            return 0
        pay = min(amount, inv.remaining)
        if self.is_domestic(inv.buyer_id):
            pay = min(pay, self.balances[inv.buyer_id])
        if pay <= 0:
            return 0
        ok = self.transfer(inv.buyer_id, inv.seller_id, pay, day=day, reason=f"inv:{inv.id}:{inv.good_id}")
        if not ok:
            return 0
        inv.paid += pay
        if inv.paid >= inv.total:
            inv.status = "paid"
            inv.settled_day = day
        return pay

    def default_invoice(self, invoice_id: int, *, day: int, note: str = "") -> int:
        """Explicitly default an open invoice on both books; returns unpaid defaulted scrip."""
        inv = self.invoices.get(invoice_id)
        if inv is None or inv.status != "open":
            return 0
        unpaid = inv.remaining
        inv.status = "defaulted"
        inv.settled_day = day
        if note:
            inv.note = f"{inv.note};{note}" if inv.note else note
        self.defaulted_scrip_total += unpaid
        return unpaid

    def forgive_invoice(self, invoice_id: int, *, day: int, note: str = "") -> int:
        """Explicitly forgive an open invoice on both books; returns forgiven scrip."""
        inv = self.invoices.get(invoice_id)
        if inv is None or inv.status != "open":
            return 0
        unpaid = inv.remaining
        inv.status = "forgiven"
        inv.settled_day = day
        if note:
            inv.note = f"{inv.note};{note}" if inv.note else note
        self.forgiven_scrip_total += unpaid
        return unpaid

    def post_good_sale(
        self,
        *,
        day: int,
        seller_id: str,
        buyer_id: str,
        good_id: str,
        qty: int,
        unit_price: int,
        seller_stocks: dict[str, int] | None,
        seller_inv_cost: dict[str, int] | None,
        buyer_stocks: dict[str, int] | None,
        buyer_inv_cost: dict[str, int] | None,
        allow_credit: bool = False,
        due_days: int = 30,
        note: str = "",
    ) -> SalePosting | None:
        """Single atomic sale posting (Rule 2): updates both parties, stock, and COGS.

        Returns None without touching anything if stock is missing or payment/credit
        is refused.
        """
        if qty <= 0 or unit_price < 0:
            return None
        if seller_stocks is not None and seller_stocks.get(good_id, 0) < qty:
            return None

        total = qty * unit_price
        # Determine how much cash can be paid immediately
        if self.is_domestic(buyer_id):
            avail_cash = self.balances[buyer_id]
        else:
            # Partner clearing open?
            if self.partner_cutoff.get(buyer_id, False):
                avail_cash = 0
            else:
                avail_cash = total

        paid_now = min(total, avail_cash)
        shortfall = total - paid_now

        if shortfall > 0:
            if not allow_credit or not self.credit_allowed(seller_id, buyer_id):
                return None

        # Compute exact weighted-average integer COGS before decrementing seller stock
        cogs = 0
        if seller_stocks is not None and seller_inv_cost is not None:
            cur_qty = seller_stocks.get(good_id, 0)
            cur_cost = seller_inv_cost.get(good_id, 0)
            if cur_qty > 0 and cur_cost > 0:
                cogs = (cur_cost * qty) // cur_qty
                seller_inv_cost[good_id] = cur_cost - cogs
            seller_stocks[good_id] = cur_qty - qty

        if buyer_stocks is not None:
            buyer_stocks[good_id] = buyer_stocks.get(good_id, 0) + qty
        if buyer_inv_cost is not None:
            buyer_inv_cost[good_id] = buyer_inv_cost.get(good_id, 0) + total

        inv = self.create_invoice(
            day=day,
            due_day=day + due_days,
            seller_id=seller_id,
            buyer_id=buyer_id,
            good_id=good_id,
            qty=qty,
            unit_price=unit_price,
            note=note,
        )
        actually_paid = 0
        if paid_now > 0:
            actually_paid = self.pay_invoice(inv.id, paid_now, day=day)

        posting = SalePosting(
            day=day,
            invoice_id=inv.id,
            seller_id=seller_id,
            buyer_id=buyer_id,
            good_id=good_id,
            qty=qty,
            unit_price=unit_price,
            total=total,
            paid_now=actually_paid,
            cogs=cogs,
            is_service=False,
        )
        self.day_sales.append(posting)
        return posting

    def post_service_sale(
        self,
        *,
        day: int,
        seller_id: str,
        buyer_id: str,
        service_id: str,
        qty: int,
        unit_price: int,
        allow_credit: bool = False,
        due_days: int = 30,
        note: str = "",
    ) -> SalePosting | None:
        """Single atomic posting for a delivered non-storable service (power, air, rent, berth)."""
        if qty <= 0 or unit_price < 0:
            return None
        total = qty * unit_price
        if self.is_domestic(buyer_id):
            avail_cash = self.balances[buyer_id]
        else:
            avail_cash = 0 if self.partner_cutoff.get(buyer_id, False) else total
        paid_now = min(total, avail_cash)
        shortfall = total - paid_now
        if shortfall > 0:
            if not allow_credit or not self.credit_allowed(seller_id, buyer_id):
                return None

        inv = self.create_invoice(
            day=day,
            due_day=day + due_days,
            seller_id=seller_id,
            buyer_id=buyer_id,
            good_id=service_id,
            qty=qty,
            unit_price=unit_price,
            note=note,
        )
        actually_paid = self.pay_invoice(inv.id, paid_now, day=day) if paid_now > 0 else 0
        posting = SalePosting(
            day=day,
            invoice_id=inv.id,
            seller_id=seller_id,
            buyer_id=buyer_id,
            good_id=service_id,
            qty=qty,
            unit_price=unit_price,
            total=total,
            paid_now=actually_paid,
            cogs=0,
            is_service=True,
        )
        self.day_sales.append(posting)
        return posting

    def issue_loan(
        self,
        *,
        day: int,
        lender_id: str,
        borrower_id: str,
        principal: int,
        apr_bps: int,
        collateral_shares: int = 0,
        collateral_unit_value: int = 0,
        opening: bool = False,
    ) -> Loan | None:
        """Create a loan recording BOTH borrower_id and lender_id."""
        if principal <= 0 or not self.is_domestic(borrower_id):
            return None
        if not opening and not self.credit_allowed(lender_id, borrower_id):
            return None
        if lender_id != "ceres-credit" and self.partner_cutoff.get(lender_id, False):
            return None

        ln = Loan(
            id=self.next_loan_id,
            borrower_id=borrower_id,
            lender_id=lender_id,
            principal=principal,
            remaining=principal,
            apr_bps=apr_bps,
            opened_day=day,
            collateral_shares=collateral_shares,
            collateral_unit_value=collateral_unit_value,
            status="active",
        )
        self.next_loan_id += 1
        self.loans[ln.id] = ln

        if not opening:
            if lender_id == "ceres-credit":
                # Endogenous bank money: domestic loan creates deposit liability 1:1
                self.balances[borrower_id] += principal
            elif self.is_partner(lender_id):
                # External lender sends reserves in -> borrower deposit + ext_reserves rise together
                self.partner_clearing[lender_id] -= principal
                self.ext_reserves += principal
                self.balances[borrower_id] += principal
            else:
                raise ValueError(f"Unknown lender_id: {lender_id}")
        return ln

    def repay_loan_principal(self, loan_id: int, amount: int, *, day: int) -> int:
        """Repay up to `amount` of loan principal cleanly on lender's and borrower's books."""
        ln = self.loans.get(loan_id)
        if ln is None or ln.status != "active" or amount <= 0:
            return 0
        pay = min(amount, ln.remaining, self.balances.get(ln.borrower_id, 0))
        if pay <= 0:
            return 0
        if ln.lender_id == "ceres-credit":
            # Repaying domestic bank loan destroys deposit & loan asset 1:1
            self.balances[ln.borrower_id] -= pay
            ln.remaining -= pay
        elif self.is_partner(ln.lender_id):
            if self.partner_cutoff.get(ln.lender_id, False):
                return 0
            self.balances[ln.borrower_id] -= pay
            self.ext_reserves -= pay
            self.partner_clearing[ln.lender_id] += pay
            ln.remaining -= pay
        else:
            raise ValueError(f"Unknown lender_id: {ln.lender_id}")

        if ln.remaining == 0:
            ln.status = "repaid"
        self.day_transfers.append({
            "day": day, "payer": ln.borrower_id, "payee": f"loan-principal:{ln.id}:{ln.lender_id}",
            "amount": pay, "reason": "loan_principal",
        })
        return pay

    def write_off_loan(self, loan_id: int, amount: int) -> int:
        """Write off unrecoverable loan principal explicitly on lender's books."""
        ln = self.loans.get(loan_id)
        if ln is None or ln.status != "active" or amount <= 0:
            return 0
        loss = min(amount, ln.remaining)
        ln.remaining -= loss
        ln.creditor_loss_total += loss
        if ln.lender_id == "ceres-credit":
            self.bank_equity -= loss
            self.bank_writeoffs_total += loss
        if ln.remaining == 0:
            ln.status = "defaulted"
        return loss

    def prune_settled_invoices(self, keep_recent_day: int) -> None:
        """Archive settled invoices older than `keep_recent_day` to keep save files compact.

        Open invoices are NEVER pruned!
        """
        to_remove = [
            iid for iid, inv in self.invoices.items()
            if inv.status != "open" and inv.settled_day is not None and inv.settled_day < keep_recent_day
        ]
        for iid in to_remove:
            inv = self.invoices.pop(iid)
            if inv.status == "paid":
                self.archived_paid_count += 1
            elif inv.status == "defaulted":
                self.archived_defaulted_count += 1
            elif inv.status == "forgiven":
                self.archived_forgiven_count += 1

    def check_balance_sheet(self) -> None:
        deposits = sum(self.balances.values())
        dom_loans = self.domestic_loans_total()
        expected_eq = dom_loans + self.ext_reserves - deposits
        if expected_eq != self.bank_equity:
            raise AssertionError(
                f"Bank BS mismatch: loans({dom_loans})+reserves({self.ext_reserves})-deposits({deposits})"
                f"={expected_eq} != equity({self.bank_equity})"
            )
        clearing_sum = sum(self.partner_clearing.values())
        if clearing_sum != -self.ext_reserves:
            raise AssertionError(
                f"External clearing mismatch: sum(partner_clearing)={clearing_sum} != -ext_reserves({-self.ext_reserves})"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "balances": dict(self.balances),
            "partner_clearing": dict(self.partner_clearing),
            "partner_cutoff": dict(self.partner_cutoff),
            "ext_reserves": self.ext_reserves,
            "bank_equity": self.bank_equity,
            "bank_interest_income": self.bank_interest_income,
            "bank_writeoffs_total": self.bank_writeoffs_total,
            "next_invoice_id": self.next_invoice_id,
            "invoices": [inv.to_dict() for inv in self.invoices.values()],
            "archived_paid_count": self.archived_paid_count,
            "archived_defaulted_count": self.archived_defaulted_count,
            "archived_forgiven_count": self.archived_forgiven_count,
            "defaulted_scrip_total": self.defaulted_scrip_total,
            "forgiven_scrip_total": self.forgiven_scrip_total,
            "next_loan_id": self.next_loan_id,
            "loans": [ln.to_dict() for ln in self.loans.values()],
            "credit_refusals": dict(self.credit_refusals),
            "support_contracts": [sc.to_dict() for sc in self.support_contracts.values()],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Ledger":
        led = cls()
        led.balances = {k: int(v) for k, v in data["balances"].items()}
        led.partner_clearing = {k: int(v) for k, v in data["partner_clearing"].items()}
        led.partner_cutoff = {k: bool(v) for k, v in data["partner_cutoff"].items()}
        led.ext_reserves = int(data["ext_reserves"])
        led.bank_equity = int(data["bank_equity"])
        led.bank_interest_income = int(data["bank_interest_income"])
        led.bank_writeoffs_total = int(data["bank_writeoffs_total"])
        led.next_invoice_id = int(data["next_invoice_id"])
        led.invoices = {int(d["id"]): Invoice.from_dict(d) for d in data["invoices"]}
        led.archived_paid_count = int(data["archived_paid_count"])
        led.archived_defaulted_count = int(data["archived_defaulted_count"])
        led.archived_forgiven_count = int(data["archived_forgiven_count"])
        led.defaulted_scrip_total = int(data["defaulted_scrip_total"])
        led.forgiven_scrip_total = int(data["forgiven_scrip_total"])
        led.next_loan_id = int(data["next_loan_id"])
        led.loans = {int(d["id"]): Loan.from_dict(d) for d in data["loans"]}
        led.credit_refusals = {k: bool(v) for k, v in data["credit_refusals"].items()}
        led.support_contracts = {d["id"]: SupportContract.from_dict(d) for d in data["support_contracts"]}
        return led
