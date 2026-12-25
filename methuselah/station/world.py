"""Stage 1 Ceres station core simulation engine (stdlib only, deterministic).

No imports from `methuselah.society`. Every rule in Stage 1 holds:
1. Single-source recipes in `recipes.py` shared by planning and execution.
2. Atomic sale postings (`ledger.post_good_sale` / `post_service_sale`).
3. Open invoices until paid/defaulted/forgiven; bilateral loans with lender & borrower.
4. Explicit daily power priority policy + shared auction for people and companies.
5. Planning from orders received (including refused/short-filled) + restart target.
6. Visiting ships decide purely from voyage margin vs rival (no air/unemp direct hooks).
7. Lack of air, food, or heat harms people; they notice and act within their means.
8. Pure read queries (zero mutation, zero RNG calls).
9. Exact atomic save/load with schema and rules version checks.
10. Zero silent rescues; any outside support only via named SupportContract.
"""

from __future__ import annotations

import json
import os
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .commands import (
    AdjustStock,
    BreakReactor,
    Command,
    ForgiveInvoice,
    IssueLoan,
    RepairReactor,
    SetCreditRefusal,
    SetPartnerCutoff,
    SetPowerPolicy,
    SetStaff,
    SubmitPowerBid,
    command_from_dict,
    command_to_dict,
)
from .config import RULES_VERSION, SAVE_SCHEMA_VERSION, StationConfig
from .ledger import Ledger
from .models import (
    AtmosphereState,
    CargoManifest,
    Firm,
    PowerBid,
    PowerPolicy,
    ProductionRecord,
    ReactorPark,
    ResidentUnit,
)
from .port import PortTrafficState, compute_ship_demand_today, record_port_outcome
from .power import (
    PRIORITY_TIER_TO_FIRM,
    PowerAllocationResult,
    allocate_power,
    apply_power_nonpayment_penalty,
    submit_power_bid,
)
from .recipes import (
    RECIPES,
    SHIP_CALL_RECIPE,
    feasible_batches,
    recipe_inputs_for_batches,
    recipe_unit_replacement_cost,
)
from .shares import ShareRegistry

FIRST_NAMES = (
    "Amina", "Chidi", "Ngozi", "Kwame", "Zainab", "Tendai", "Folake", "Babatunde",
    "Ananya", "Rohan", "Priya", "Vikram", "Kavya", "Arjun", "Deepa", "Siddharth",
    "Wambui", "Kagiso", "Naledi", "Tariq", "Nadia", "Bilal", "Mei", "Ines",
)
SURNAMES = (
    "Okafor", "Adeyemi", "Mensah", "Diallo", "Mwangi", "Kamau", "Osei", "Ndlovu",
    "Rao", "Bhatt", "Patel", "Nair", "Iyer", "Deshmukh", "Kulkarni", "Reddy",
    "Menon", "Sharma", "Khan", "Qureshi", "Solis", "Keller", "Chen", "Sorensen",
)

# 20 named people spanning every role, employer, ring, and founding-share status.
# Each runs through the exact same ResidentUnit rules as aggregate groups.
NAMED_SPECS: tuple[tuple[str, str, str, str | None, int], ...] = (
    # (id, role, ring, employer_id, opening_balance)
    ("person:sh-01", "worker",     "outer",         "ceres-council",             220_000),  # 50 shares + europe-bank secured loan
    ("person:sh-02", "worker",     "middle",        "polar-ice",                 140_000),  # 25 shares, unencumbered
    ("person:p-03",  "worker",     "middle",        "ceres-power",                18_000),
    ("person:p-04",  "worker",     "inner",         "propellant-plant",           14_000),
    ("person:p-05",  "worker",     "company-decks", "ceres-vats",                  6_500),
    ("person:p-06",  "worker",     "inner",         "air-plant",                  15_000),
    ("person:p-07",  "worker",     "company-decks", "ring-housing",                7_000),
    ("person:p-08",  "worker",     "inner",         "port-yard",                  12_000),
    ("person:p-09",  "worker",     "company-decks", "belt-workshop-placeholder",   5_500),
    ("person:p-10",  "worker",     "inner",         "belt-workshop-placeholder",   9_500),
    ("person:p-11",  "worker",     "middle",        "belt-workshop-placeholder",  16_000),
    ("person:p-12",  "worker",     "company-decks", "belt-workshop-placeholder",   4_800),
    ("person:p-13",  "worker",     "inner",         "port-yard",                  11_000),
    ("person:p-14",  "worker",     "company-decks", "ceres-vats",                  5_200),
    ("person:p-15",  "unemployed", "company-decks", None,                          2_800),
    ("person:p-16",  "unemployed", "inner",         None,                          4_200),
    ("person:p-17",  "dependent",  "company-decks", None,                          2_000),
    ("person:p-18",  "dependent",  "inner",         None,                          3_500),
    ("person:p-19",  "dependent",  "middle",        None,                          6_000),
    ("person:p-20",  "dependent",  "outer",         None,                         14_000),
)

CORE_STAFF_TARGETS: dict[str, tuple[int, int]] = {
    # employer_id -> (target_staff, min_staff)
    "ceres-power":      (14_000, 10_000),
    "polar-ice":        ( 5_000,  3_000),
    "propellant-plant": ( 5_000,  3_000),
    "ceres-vats":       (30_000, 20_000),
    "air-plant":        (10_000,  7_000),
    "ring-housing":     (36_000, 24_000),
    "port-yard":        (20_000, 12_000),
    "ceres-council":    (26_000, 18_000),
}

RING_SHARES: tuple[tuple[str, int], ...] = (
    ("company-decks", 44),
    ("inner", 28),
    ("middle", 20),
    ("outer", 8),
)


def _split_counts(total: int, weights: tuple[tuple[str, int], ...]) -> dict[str, int]:
    wsum = sum(w for _, w in weights)
    raw = [(k, (total * w) // wsum, (total * w) % wsum) for k, w in weights]
    out = {k: q for k, q, _ in raw}
    rem = total - sum(out.values())
    for k, _, _ in sorted(raw, key=lambda row: -row[2])[:rem]:
        out[k] += 1
    return out


class World:
    """Authoritative Stage 1 Ceres simulation state."""

    def __init__(self, seed: int, config: StationConfig) -> None:
        self.seed: int = seed
        self.config: StationConfig = config
        self.rules_version: str = RULES_VERSION
        self.schema_version: int = SAVE_SCHEMA_VERSION
        self.rng: random.Random = random.Random(seed)

        self.day: int = 0
        self.minute_remainder: int = 0

        # Physical resource deposit (checks/ceres.md: ~5e11 t shallow polar ice >50 lat)
        self.polar_ice_reserve_t: int = 500_000_000_000
        self.hydrogen_vented_total_t: int = 0

        self.reactors: dict[str, ReactorPark] = {}
        self.power_policy: PowerPolicy = PowerPolicy(base_tariff=config.power_base_tariff)
        self.firms: dict[str, Firm] = {}
        self.residents: dict[str, ResidentUnit] = {}
        self.ledger: Ledger = Ledger()
        self.shares: ShareRegistry = ShareRegistry([], total_expected=config.total_founding_shares)
        self.port: PortTrafficState = PortTrafficState(rival_capacity_calls=config.rival_initial_capacity_calls)
        self.atmosphere: AtmosphereState = AtmosphereState(co2_ppm=config.co2_baseline_ppm)

        self.next_cargo_id: int = 1
        self.cargo_manifests: list[CargoManifest] = []

        # Ordered command queue: list of (scheduled_day, seq, Command)
        self.next_cmd_seq: int = 1
        self.command_queue: list[tuple[int, int, Command]] = []

        # Standing power bids for today (populated by SubmitPowerBid commands + resident cold responses)
        self.pending_power_bids: list[PowerBid] = []
        self.next_bid_seq: int = 1

        # Event log (bounded ring buffer with monotonic sequence & gap tracking)
        self.next_event_seq: int = 1
        self.events: list[dict[str, Any]] = []
        self.max_events: int = 10_000

        # Cumulative metrics for reporting
        self.service_failure_days: dict[str, int] = {
            "air": 0, "heat": 0, "food": 0, "power": 0, "port": 0,
        }
        self.last_day_record: dict[str, Any] | None = None
        self.last_power_result: PowerAllocationResult | None = None
        self.monthly_history: list[dict[str, Any]] = []
        self.total_deaths: int = 0
        self.total_waste_heat_mwh: int = 0
        self.total_power_generated_mwh: int = 0
        self.total_dividends_paid: int = 0

    @classmethod
    def new(
        cls,
        seed: int = 413,
        config: StationConfig | None = None,
        *,
        warm_start_days: int = 0,
    ) -> "World":
        cfg = config if config is not None else StationConfig()
        w = cls(seed=seed, config=cfg)
        w._initialize()
        if warm_start_days > 0:
            w.advance_days(warm_start_days)
        return w

    # ------------------------------------------------------------------
    # Initialization
    # ------------------------------------------------------------------
    def _initialize(self) -> None:
        cfg = self.config

        # 1. External partners
        for pid in (
            "earth-fuel-exporter",
            "mars-belt-parts",
            "belt-shipping",
            "belt-workshop-buyer",
            "europe-bank",
            "europe-clearing",
        ):
            self.ledger.register_partner(pid, 0)

        # 2. Reactor parks (7 x 4 GW = 28 GW = 672,000 MWh/day)
        for i in range(1, cfg.reactor_park_count + 1):
            pid = f"reactor-park-{i}"
            self.reactors[pid] = ReactorPark(id=pid, capacity_mw=cfg.reactor_park_mw)

        # 3. Firms in the Stage 1 chain + ONE labelled Stage 5 placeholder
        ws_batches = max(0, int(round(cfg.workshop_base_batches_daily * cfg.workshop_scale)))
        ws_staff = ws_batches * 1_000

        firm_defs: list[tuple[str, str, str, int, int, int, str | None, int, int, int, bool]] = [
            # id, name, kind, staff, min_staff, opening_cash, output_good, base_price, target_days, min_restart_stock, is_placeholder
            ("ceres-power", "Ceres Reactor Parks", "utility", 14_000, 10_000, 1_400_000_000, "power", cfg.power_base_tariff, 4, 0, False),
            ("polar-ice", "North Polar Ice Works", "industrial", 5_000, 3_000, 400_000_000, "water", cfg.water_base_price, 14, 280_000, False),
            ("propellant-plant", "Ceres Propellant Works", "industrial", 5_000, 3_000, 900_000_000, "propellant", cfg.propellant_base_price, 14, 110_000, False),
            ("ceres-vats", "Ceres Food Vats", "industrial", 30_000, 20_000, 600_000_000, "food", cfg.food_base_price, 14, 6_000_000, False),
            ("air-plant", "Ishaan Air & Life Support", "utility", 10_000, 7_000, 350_000_000, "oxygen", 0, 5, 2_700, False),
            ("ring-housing", "Buried Ring Habitats", "housing", 36_000, 24_000, 1_200_000_000, None, 0, 14, 0, False),
            ("port-yard", "Ceres Port & Repair Yard", "port", 20_000, 12_000, 2_500_000_000, "parts", cfg.parts_local_price, 45, 0, False),
            ("ceres-council", "Ceres Council", "civic", 26_000, 18_000, 800_000_000, None, 0, 14, 0, False),
            (
                "belt-workshop-placeholder",
                "Belt Workshop (Stage 5 Placeholder)",
                "placeholder",
                ws_staff,
                ws_staff,
                2_000_000_000,
                "workshop_unit",
                cfg.workshop_order_price,
                7,
                0,
                True,
            ),
        ]

        for fid, name, kind, staff, min_s, cash, out_g, bprice, tdays, restart_s, is_ph in firm_defs:
            firm = Firm(
                id=fid,
                name=name,
                kind=kind,
                staff=staff,
                target_staff=staff,
                min_staff=min_s,
                wage=cfg.wages[fid],
                output_good=out_g,
                price=bprice,
                base_price=bprice,
                unit_cost=bprice,
                target_days=tdays,
                min_restart_stock=restart_s,
                is_placeholder=is_ph,
            )
            self.firms[fid] = firm
            self.ledger.register_domestic(fid, cash)

        # Opening stocks + matching exact book inventory costs (`inv_cost` for true COGS!)
        self._seed_stock("ceres-power", "reactor_fuel", 34_400_000, cfg.reactor_fuel_import_price)  # 500 days cover
        self._seed_stock("ceres-power", "parts", 85_000, cfg.parts_local_price)                     # ~30 days cover

        self._seed_stock("polar-ice", "water", 1_960_000, 12)                                       # 14 days cover at ~12 cost
        self._seed_stock("polar-ice", "parts", 42_000, cfg.parts_local_price)

        self._seed_stock("propellant-plant", "propellant", 770_000, 118)                            # 14 days cover at ~118 cost
        self._seed_stock("propellant-plant", "water", 550_000, cfg.water_base_price)                # 10 days feed
        self._seed_stock("propellant-plant", "parts", 33_000, cfg.parts_local_price)

        self._seed_stock("ceres-vats", "food", 42_000_000, 2)                                       # 14 days meals at ~2 cost
        self._seed_stock("ceres-vats", "water", 30_000, cfg.water_base_price)
        self._seed_stock("ceres-vats", "parts", 45_000, cfg.parts_local_price)

        self._seed_stock("air-plant", "oxygen", 5_376, 800)                                         # 4 days pressurized O2 buffer
        self._seed_stock("air-plant", "water", 15_120, cfg.water_base_price)
        self._seed_stock("air-plant", "parts", 78_000, cfg.parts_local_price)

        self._seed_stock("ring-housing", "water", 100_000, cfg.water_base_price)
        self._seed_stock("ring-housing", "parts", 360_000, cfg.parts_local_price)

        # Parts depot sized to actual station + workshop demand (~60 days cover)
        daily_parts_est = 28_895 + ws_batches * 100
        self._seed_stock("port-yard", "parts", daily_parts_est * 60, cfg.parts_import_price)

        self._seed_stock("belt-workshop-placeholder", "water", max(2_000, ws_batches * 2 * 10), cfg.water_base_price)
        self._seed_stock("belt-workshop-placeholder", "parts", max(10_000, ws_batches * 100 * 14), cfg.parts_local_price)

        # Seed baseline demand EMAs and trailing daily costs so Day 1 planning & Month 1 reserves are realistic
        self.firms["polar-ice"].demand_ma = 140_000
        self.firms["polar-ice"].trailing_daily_cost = 1_658_000
        self.firms["propellant-plant"].demand_ma = cfg.base_calls_per_day * SHIP_CALL_RECIPE.inputs["propellant"]
        self.firms["propellant-plant"].trailing_daily_cost = 6_002_955
        self.firms["ceres-vats"].demand_ma = cfg.total_population * 2
        self.firms["ceres-vats"].trailing_daily_cost = 5_586_000
        self.firms["air-plant"].demand_ma = 1_344
        self.firms["air-plant"].trailing_daily_cost = 2_742_632
        self.firms["port-yard"].demand_ma = daily_parts_est
        self.firms["port-yard"].trailing_daily_cost = 15_024_905
        self.firms["ceres-power"].trailing_daily_cost = 5_389_280
        self.firms["ring-housing"].trailing_daily_cost = 10_930_000
        self.firms["belt-workshop-placeholder"].demand_ma = ws_batches * 10
        self.firms["belt-workshop-placeholder"].trailing_daily_cost = max(1, ws_batches * 170_352)

        # 4. Seed cargo manifests ALREADY IN TRANSIT at Day 0 (realistic voyage pipelines!)
        # Two Earth reactor fuel shipments en route (467-day synodic cadence, ~240 days of fuel each)
        self._add_in_transit("earth-fuel-exporter", "ceres-power", "reactor_fuel", 16_500_000, cfg.reactor_fuel_import_price, depart_day=-240, arrive_day=160, voyage_kind="freight")
        self._add_in_transit("earth-fuel-exporter", "ceres-power", "reactor_fuel", 16_500_000, cfg.reactor_fuel_import_price, depart_day=-60, arrive_day=390, voyage_kind="freight")
        # Staggered parts shipments en route from Mars & Belt (every 15 days out to Day 135)
        batch_parts = daily_parts_est * 15
        for idx, arr_d in enumerate((15, 30, 45, 60, 75, 90, 105, 120, 135)):
            vkind = "belt_local" if idx % 3 != 0 else "fast"
            dep_d = arr_d - (95 if vkind == "belt_local" else 165)
            self._add_in_transit("mars-belt-parts", "port-yard", "parts", batch_parts, cfg.parts_import_price, depart_day=dep_d, arrive_day=arr_d, voyage_kind=vkind)

        # 5. Build the 20 named people + aggregate groups summing to exact total_population
        self._build_population()

        # 6. Founding Share Registry (60,000 numbered certificates)
        share_allocs = [
            ("person:sh-01", 50),
            ("person:sh-02", 25),
            ("group:worker:ceres-council:outer", 15_000),
            ("group:worker:polar-ice:outer", 400),
            ("group:worker:ceres-power:outer", 1_120),
            ("group:worker:belt-workshop-placeholder:outer", 23_480),
            ("group:worker:belt-workshop-placeholder:middle", 19_925),
        ]
        # Fallback if workshop_scale == 0 leaves outer/middle workshop groups small: assign cleanly to existing groups
        final_allocs: list[tuple[str, int]] = []
        remaining_sh = cfg.total_founding_shares
        for holder, qty in share_allocs:
            if holder in self.residents and self.residents[holder].count > 0:
                take = min(qty, remaining_sh)
                if take > 0:
                    final_allocs.append((holder, take))
                    remaining_sh -= take
        if remaining_sh > 0:
            # Put any residual shares on an existing outer/middle resident group
            for rid, ru in self.residents.items():
                if not ru.is_named and ru.count > 0:
                    final_allocs.append((rid, remaining_sh))
                    remaining_sh = 0
                    break
        self.shares = ShareRegistry.build(final_allocs, total_expected=cfg.total_founding_shares)

        # 7. Opening loans (bilateral: domestic ceres-credit + external europe-bank secured by numbered shares!)
        # Loan #1: Habitat construction loan (ring-housing owes ceres-credit)
        self.ledger.issue_loan(
            day=0,
            lender_id="ceres-credit",
            borrower_id="ring-housing",
            principal=cfg.habitat_loan_principal,
            apr_bps=cfg.habitat_loan_apr_bps,
            opening=True,
        )
        # Loan #2: Secured share loan to named shareholder person:sh-01 (50 shares pledged to europe-bank)
        named_loan_principal = min(300_000, cfg.share_loan_principal)
        ln2 = self.ledger.issue_loan(
            day=0,
            lender_id="europe-bank",
            borrower_id="person:sh-01",
            principal=named_loan_principal,
            apr_bps=cfg.share_loan_apr_bps,
            collateral_shares=50,
            collateral_unit_value=cfg.share_collateral_unit_value,
            opening=True,
        )
        if ln2 is not None:
            pledged = self.shares.pledge_shares("person:sh-01", 50, ln2.id)
            ln2.collateral_shares = pledged

        # Loan #3: Secured share loan to founding shareholder group (5,000 shares pledged to europe-bank)
        group_loan_principal = max(0, cfg.share_loan_principal - named_loan_principal)
        if group_loan_principal > 0:
            sh_holder = "group:worker:ceres-council:outer"
            avail_sh = self.shares.count_for_holder(sh_holder, unencumbered_only=True)
            pledge_want = min(5_000, avail_sh)
            ln3 = self.ledger.issue_loan(
                day=0,
                lender_id="europe-bank",
                borrower_id=sh_holder,
                principal=group_loan_principal,
                apr_bps=cfg.share_loan_apr_bps,
                collateral_shares=pledge_want,
                collateral_unit_value=cfg.share_collateral_unit_value,
                opening=True,
            )
            if ln3 is not None and pledge_want > 0:
                pledged = self.shares.pledge_shares(sh_holder, pledge_want, ln3.id)
                ln3.collateral_shares = pledged

        # 8. Close opening bank balance sheet cleanly (ceres-credit equity = ~15% CAR on domestic loans)
        opening_bank_equity = max(500_000_000, (cfg.habitat_loan_principal * 15) // 100)
        self.ledger.finalize_opening_balance_sheet(opening_bank_equity)

    def _seed_stock(self, firm_id: str, good_id: str, qty: int, unit_cost: int) -> None:
        firm = self.firms[firm_id]
        firm.stocks[good_id] = firm.stocks.get(good_id, 0) + qty
        firm.inv_cost[good_id] = firm.inv_cost.get(good_id, 0) + qty * unit_cost

    def _add_in_transit(
        self,
        partner_id: str,
        buyer_id: str,
        good_id: str,
        qty: int,
        unit_price: int,
        depart_day: int,
        arrive_day: int,
        voyage_kind: str,
    ) -> CargoManifest:
        cm = CargoManifest(
            id=self.next_cargo_id,
            partner_id=partner_id,
            buyer_id=buyer_id,
            good_id=good_id,
            qty=qty,
            unit_price=unit_price,
            depart_day=depart_day,
            arrive_day=arrive_day,
            voyage_kind=voyage_kind,
            status="in_transit",
        )
        self.next_cargo_id += 1
        self.cargo_manifests.append(cm)
        return cm

    def _build_population(self) -> None:
        cfg = self.config
        named_counts_by_emp_ring: dict[tuple[str | None, str, str], int] = {}

        # Create the 20 named people first
        ws_staff_avail = self.firms["belt-workshop-placeholder"].staff
        ws_named_assigned = 0
        for idx, (pid, role, ring, emp_id, open_bal) in enumerate(NAMED_SPECS[: cfg.named_people_count]):
            actual_role = role
            actual_emp = emp_id
            if actual_emp == "belt-workshop-placeholder":
                if ws_named_assigned >= ws_staff_avail:
                    actual_role = "unemployed"
                    actual_emp = None
                else:
                    ws_named_assigned += 1
            fname = FIRST_NAMES[(idx + self.rng.randrange(len(FIRST_NAMES))) % len(FIRST_NAMES)]
            sname = SURNAMES[(idx * 3 + self.rng.randrange(len(SURNAMES))) % len(SURNAMES)]
            age = self.rng.randint(20, 62) if actual_role != "dependent" else self.rng.choice([12, 19, 64, 71])
            ru = ResidentUnit(
                id=pid,
                name=f"{fname} {sname}",
                is_named=True,
                role=actual_role,
                ring=ring,
                employer_id=actual_emp,
                count=1,
                age=age,
            )
            self.residents[pid] = ru
            self.ledger.register_domestic(pid, open_bal)
            key = (actual_emp, actual_role, ring)
            named_counts_by_emp_ring[key] = named_counts_by_emp_ring.get(key, 0) + 1

        # Opening per-capita savings by ring (scrip/person)
        bal_by_ring = {
            "company-decks": 3_000,
            "inner": 6_000,
            "middle": 12_000,
            "outer": 28_000,
        }

        # Worker aggregate groups: exact employer staff minus named workers at that employer
        total_employed = 0
        for fid, firm in self.firms.items():
            total_employed += firm.staff
            ring_split = _split_counts(firm.staff, RING_SHARES)
            for ring, r_cnt in ring_split.items():
                named_here = named_counts_by_emp_ring.get((fid, "worker", ring), 0)
                grp_cnt = r_cnt - named_here
                if grp_cnt < 0:
                    # Shift deficit from another ring at this firm cleanly
                    grp_cnt = 0
                gid = f"group:worker:{fid}:{ring}"
                self.residents[gid] = ResidentUnit(
                    id=gid,
                    name=f"{firm.name} workers ({ring})",
                    is_named=False,
                    role="worker",
                    ring=ring,
                    employer_id=fid,
                    count=grp_cnt,
                    age=34,
                )
                self.ledger.register_domestic(gid, grp_cnt * bal_by_ring[ring])
            # Reconcile any rounding/named-shift difference on this firm so sum == firm.staff exactly
            actual_firm_pop = sum(u.count for u in self.residents.values() if u.employer_id == fid)
            diff = firm.staff - actual_firm_pop
            if diff != 0:
                fix_gid = f"group:worker:{fid}:company-decks"
                self.residents[fix_gid].count += diff
                self.ledger.balances[fix_gid] += diff * bal_by_ring["company-decks"]

        # Dependents (44% of population = 660,000) and Unemployed (residual)
        dep_total = (cfg.total_population * 44) // 100
        unemp_total = cfg.total_population - total_employed - dep_total
        if unemp_total < 0:
            dep_total += unemp_total
            unemp_total = 0

        for role, role_total, per_cap_mult in (
            ("unemployed", unemp_total, 0.7),
            ("dependent", dep_total, 0.5),
        ):
            ring_split = _split_counts(role_total, RING_SHARES)
            for ring, r_cnt in ring_split.items():
                named_here = named_counts_by_emp_ring.get((None, role, ring), 0)
                grp_cnt = max(0, r_cnt - named_here)
                gid = f"group:{role}:{ring}"
                self.residents[gid] = ResidentUnit(
                    id=gid,
                    name=f"{role.title()} residents ({ring})",
                    is_named=False,
                    role=role,
                    ring=ring,
                    employer_id=None,
                    count=grp_cnt,
                    age=26 if role == "unemployed" else 42,
                )
                self.ledger.register_domestic(gid, grp_cnt * int(bal_by_ring[ring] * per_cap_mult))
            actual_role_pop = sum(u.count for u in self.residents.values() if u.role == role)
            diff = role_total - actual_role_pop
            if diff != 0:
                fix_gid = f"group:{role}:company-decks"
                self.residents[fix_gid].count += diff
                self.ledger.balances[fix_gid] += diff * int(bal_by_ring["company-decks"] * per_cap_mult)

        # Verify exact opening population and employer headcounts
        tot_pop = sum(u.count for u in self.residents.values())
        if tot_pop != cfg.total_population:
            raise AssertionError(f"Opening pop {tot_pop} != {cfg.total_population}")

    # ------------------------------------------------------------------
    # Ordered Command Interface (for players, AIs, companies, tests)
    # ------------------------------------------------------------------
    def submit_command(self, cmd: Command, *, day: int | None = None) -> int:
        """Queue a plain ordered command for `day` (defaults to current day)."""
        sched = self.day if day is None else day
        seq = self.next_cmd_seq
        self.next_cmd_seq += 1
        self.command_queue.append((sched, seq, cmd))
        return seq

    def _emit_event(self, kind: str, detail: dict[str, Any]) -> None:
        ev = {"seq": self.next_event_seq, "day": self.day, "kind": kind, **detail}
        self.next_event_seq += 1
        self.events.append(ev)
        if len(self.events) > self.max_events:
            del self.events[: len(self.events) - self.max_events]

    def _process_commands_for_today(self, stock_adjustments: list[dict[str, Any]]) -> None:
        due = [item for item in self.command_queue if item[0] <= self.day]
        self.command_queue = [item for item in self.command_queue if item[0] > self.day]
        due.sort(key=lambda x: (x[0], x[1]))

        for _d, _seq, cmd in due:
            if isinstance(cmd, SetPowerPolicy):
                if cmd.authority != self.power_policy.authority:
                    self._emit_event("power_policy_rejected", {"authority": cmd.authority, "reason": "unauthorized"})
                    continue
                old_order = list(self.power_policy.priority_order)
                self.power_policy.priority_order = tuple(cmd.priority_order)
                entry = {
                    "day": self.day,
                    "authority": cmd.authority,
                    "old_order": old_order,
                    "new_order": list(cmd.priority_order),
                    "reason": cmd.reason,
                }
                self.power_policy.history.append(entry)
                self._emit_event("power_policy_changed", entry)

            elif isinstance(cmd, SubmitPowerBid):
                ok, reason, self.next_bid_seq = submit_power_bid(
                    self.pending_power_bids,
                    self.next_bid_seq,
                    day=self.day,
                    bidder_id=cmd.bidder_id,
                    qty_mwh=cmd.qty_mwh,
                    max_price=cmd.max_price,
                    on_credit=cmd.on_credit,
                    firms=self.firms,
                    residents=self.residents,
                    ledger=self.ledger,
                    purpose="command_bid",
                )
                self._emit_event(
                    "power_bid_submitted",
                    {"bidder_id": cmd.bidder_id, "qty_mwh": cmd.qty_mwh, "max_price": cmd.max_price, "ok": ok, "reason": reason},
                )

            elif isinstance(cmd, BreakReactor):
                park = self.reactors.get(cmd.park_id)
                if park is not None:
                    park.broken_until_day = self.day + max(1, cmd.duration_days)
                    park.fault_reason = cmd.reason
                    self._emit_event("reactor_broken", {"park_id": park.id, "until_day": park.broken_until_day, "reason": cmd.reason})

            elif isinstance(cmd, RepairReactor):
                park = self.reactors.get(cmd.park_id)
                if park is not None:
                    park.broken_until_day = -1
                    park.fault_reason = ""
                    self._emit_event("reactor_repaired", {"park_id": park.id, "reason": cmd.reason})

            elif isinstance(cmd, SetCreditRefusal):
                self.ledger.set_credit_refusal(cmd.creditor_id, cmd.debtor_id, cmd.refused)
                self._emit_event("credit_refusal_set", {"creditor": cmd.creditor_id, "debtor": cmd.debtor_id, "refused": cmd.refused, "reason": cmd.reason})

            elif isinstance(cmd, ForgiveInvoice):
                forgiven = self.ledger.forgive_invoice(cmd.invoice_id, day=self.day, note=f"forgiven:{cmd.authority}:{cmd.reason}")
                self._emit_event("invoice_forgiven", {"invoice_id": cmd.invoice_id, "amount": forgiven, "authority": cmd.authority, "reason": cmd.reason})

            elif isinstance(cmd, AdjustStock):
                firm = self.firms.get(cmd.holder_id)
                if firm is not None:
                    cur = firm.stocks.get(cmd.good_id, 0)
                    new_qty = max(0, cur + cmd.delta)
                    actual_delta = new_qty - cur
                    if actual_delta != 0:
                        if actual_delta < 0 and cur > 0:
                            old_cost = firm.inv_cost.get(cmd.good_id, 0)
                            removed_cost = (old_cost * (-actual_delta)) // cur
                            firm.inv_cost[cmd.good_id] = old_cost - removed_cost
                        firm.stocks[cmd.good_id] = new_qty
                        adj = {"holder_id": cmd.holder_id, "good_id": cmd.good_id, "delta": actual_delta, "reason": cmd.reason}
                        stock_adjustments.append(adj)
                        self._emit_event("stock_adjusted", adj)

            elif isinstance(cmd, SetStaff):
                firm = self.firms.get(cmd.employer_id)
                if firm is not None:
                    old_staff = firm.staff
                    new_staff = max(0, cmd.staff)
                    self._set_employer_staff(firm.id, new_staff)
                    self._emit_event("staff_adjusted", {"employer_id": firm.id, "old_staff": old_staff, "new_staff": firm.staff, "reason": cmd.reason})

            elif isinstance(cmd, IssueLoan):
                ln = self.ledger.issue_loan(
                    day=self.day,
                    lender_id=cmd.lender_id,
                    borrower_id=cmd.borrower_id,
                    principal=cmd.principal,
                    apr_bps=cmd.apr_bps,
                    collateral_shares=cmd.collateral_shares,
                    collateral_unit_value=cmd.collateral_unit_value,
                )
                if ln is not None and cmd.collateral_shares > 0:
                    ln.collateral_shares = self.shares.pledge_shares(cmd.borrower_id, cmd.collateral_shares, ln.id)
                self._emit_event("loan_issued", {"loan_id": ln.id if ln else None, "lender": cmd.lender_id, "borrower": cmd.borrower_id, "principal": cmd.principal})

            elif isinstance(cmd, SetPartnerCutoff):
                if cmd.partner_id in self.ledger.partner_cutoff:
                    self.ledger.partner_cutoff[cmd.partner_id] = cmd.cut_off
                    self._emit_event("partner_cutoff_set", {"partner_id": cmd.partner_id, "cut_off": cmd.cut_off, "reason": cmd.reason})

    def _set_employer_staff(self, employer_id: str, new_staff: int) -> None:
        """Move workers cleanly between an employer's aggregate groups and unemployed groups."""
        firm = self.firms[employer_id]
        diff = new_staff - firm.staff
        if diff == 0:
            return
        if diff < 0:
            # Lay off from aggregate groups at this employer (never delete named people)
            need = -diff
            for ring in ("company-decks", "inner", "middle", "outer"):
                if need <= 0:
                    break
                gid = f"group:worker:{employer_id}:{ring}"
                ugid = f"group:unemployed:{ring}"
                grp = self.residents.get(gid)
                ugrp = self.residents.get(ugid)
                if grp is None or ugrp is None or grp.count <= 0:
                    continue
                move = min(need, grp.count)
                # Transfer exact proportional balance along with the people!
                bal_move = (self.ledger.balance(gid) * move) // grp.count if grp.count > 0 else 0
                grp.count -= move
                ugrp.count += move
                if bal_move > 0:
                    self.ledger.transfer(gid, ugid, bal_move, day=self.day, reason="layoff_bal_move")
                need -= move
            # If still short (only named workers left at employer), convert named worker to unemployed
            if need > 0:
                for u in self.residents.values():
                    if need <= 0:
                        break
                    if u.is_named and u.employer_id == employer_id:
                        u.employer_id = None
                        u.role = "unemployed"
                        need -= 1
            firm.staff = sum(u.count for u in self.residents.values() if u.employer_id == employer_id)
        else:
            # Hire from unemployed aggregate groups
            need = diff
            for ring in ("company-decks", "inner", "middle", "outer"):
                if need <= 0:
                    break
                gid = f"group:worker:{employer_id}:{ring}"
                ugid = f"group:unemployed:{ring}"
                grp = self.residents.get(gid)
                ugrp = self.residents.get(ugid)
                if grp is None or ugrp is None or ugrp.count <= 0:
                    continue
                move = min(need, ugrp.count)
                bal_move = (self.ledger.balance(ugid) * move) // ugrp.count if ugrp.count > 0 else 0
                ugrp.count -= move
                grp.count += move
                if bal_move > 0:
                    self.ledger.transfer(ugid, gid, bal_move, day=self.day, reason="hire_bal_move")
                need -= move
            firm.staff = sum(u.count for u in self.residents.values() if u.employer_id == employer_id)

    # ------------------------------------------------------------------
    # Simulation Stepping
    # ------------------------------------------------------------------
    def advance(self, minutes: int) -> None:
        if minutes < 0:
            raise ValueError("minutes must be >= 0")
        total = self.minute_remainder + minutes
        days = total // 1440
        self.minute_remainder = total % 1440
        if days > 0:
            self.advance_days(days)

    def advance_days(self, days: int) -> None:
        if days < 0:
            raise ValueError("days must be >= 0")
        for _ in range(days):
            self.step_day()

    def _snapshot_physical_stocks(self) -> dict[str, dict[str, int]]:
        return {fid: dict(f.stocks) for fid, f in self.firms.items()}

    def _snapshot_in_transit(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for cm in self.cargo_manifests:
            if cm.status == "in_transit":
                out[cm.good_id] = out.get(cm.good_id, 0) + cm.qty
        return out

    def _available_shifts_for_firm(self, firm_id: str) -> int:
        """Compute active worker-shifts after health absenteeism and strikes (Rule 7)."""
        total_shifts = 0
        for u in self.residents.values():
            if u.employer_id != firm_id or u.count <= 0:
                continue
            if u.on_strike:
                # Striking unit provides 20% skeleton safety crew (0% for named person on strike)
                if u.is_named:
                    continue
                avail_pct = 200  # 20%
            elif u.health >= 800:
                avail_pct = 1000
            elif u.health >= 400:
                avail_pct = 400 + ((u.health - 400) * 600) // 400
            else:
                avail_pct = max(0, u.health)
            if u.is_named:
                total_shifts += 1 if avail_pct >= 600 else 0
            else:
                total_shifts += (u.count * avail_pct) // 1000
        return total_shifts

    def _maybe_trigger_operational_event(self) -> None:
        """Rare, logged, physically grounded operational wear events (never unlogged)."""
        if not self.config.enable_random_events:
            return
        # ~1.5% chance per month (~0.0005/day) of an unplanned single reactor-park outage (10-30 days)
        if self.rng.random() < 0.0005:
            online_parks = [self.reactors[k] for k in sorted(self.reactors.keys()) if self.reactors[k].is_online(self.day)]
            if len(online_parks) >= 5:
                park = self.rng.choice(online_parks)
                dur = self.rng.randint(10, 28)
                park.broken_until_day = self.day + dur
                park.fault_reason = "radiator_coolant_pump_fault"
                self._emit_event("reactor_broken", {"park_id": park.id, "until_day": park.broken_until_day, "reason": park.fault_reason})
        # Slight bounded rival quote drift once per month (day % 30 == 15)
        if self.day > 0 and self.day % 30 == 15:
            drift = self.rng.randint(-1_500, 1_500)
            self.config.rival_base_quote = max(230_000, min(268_000, self.config.rival_base_quote + drift))

    def step_day(self) -> dict[str, Any]:
        """Advance the station by one full deterministic day."""
        cfg = self.config
        self.ledger.day_sales.clear()
        self.ledger.day_transfers.clear()

        start_stocks = self._snapshot_physical_stocks()
        start_ice_reserve = self.polar_ice_reserve_t
        start_in_transit = self._snapshot_in_transit()

        stock_adjustments: list[dict[str, Any]] = []
        cargo_dispatched: list[dict[str, Any]] = []
        cargo_arrived: list[dict[str, Any]] = []
        productions: list[ProductionRecord] = []
        resident_consumed: dict[str, int] = {"food": 0, "oxygen": 0}

        # Reset daily order counters
        for f in self.firms.values():
            f.orders_received_today = 0
            f.orders_delivered_today = 0
            f.orders_refused_today = 0

        # 1. Execute queued commands for today + optional logged operational events
        self._process_commands_for_today(stock_adjustments)
        self._maybe_trigger_operational_event()

        # 2. Settle arriving cargo manifests (Rule 2 & 3: paid only upon delivery; credit refusal stops delivery!)
        for cm in self.cargo_manifests:
            if cm.status == "in_transit" and cm.arrive_day <= self.day:
                buyer = self.firms[cm.buyer_id]
                posting = self.ledger.post_good_sale(
                    day=self.day,
                    seller_id=cm.partner_id,
                    buyer_id=cm.buyer_id,
                    good_id=cm.good_id,
                    qty=cm.qty,
                    unit_price=cm.unit_price,
                    seller_stocks=None,       # external partner warehouse
                    seller_inv_cost=None,
                    buyer_stocks=buyer.stocks,
                    buyer_inv_cost=buyer.inv_cost,
                    allow_credit=True,        # stays open invoice if cash short & credit allowed!
                    due_days=45,
                    note=f"cargo:{cm.id}:{cm.voyage_kind}",
                )
                if posting is not None:
                    cm.status = "arrived"
                    cargo_arrived.append({
                        "manifest_id": cm.id, "partner_id": cm.partner_id, "buyer_id": cm.buyer_id,
                        "good_id": cm.good_id, "qty": cm.qty, "unit_price": cm.unit_price,
                        "invoice_id": posting.invoice_id,
                    })
                else:
                    # Partner cut off or credit refused -> delivery stopped!
                    cm.status = "refused"
                    cargo_arrived.append({
                        "manifest_id": cm.id, "partner_id": cm.partner_id, "buyer_id": cm.buyer_id,
                        "good_id": cm.good_id, "qty": 0, "refused_qty": cm.qty, "reason": "credit_or_cutoff",
                    })
                    self._emit_event("cargo_refused", {"manifest_id": cm.id, "partner": cm.partner_id, "buyer": cm.buyer_id, "good": cm.good_id, "qty": cm.qty})

        # Prune old completed manifests
        self.cargo_manifests = [cm for cm in self.cargo_manifests if cm.status == "in_transit"]

        # 3. Compute available worker-shifts per employer (after sickness & strikes)
        avail_shifts = {fid: self._available_shifts_for_firm(fid) for fid in self.firms}
        total_pop = sum(u.count for u in self.residents.values())

        # 4. Pre-production parts procurement from port-yard (firms keep ~10 days operating parts buffer)
        self._procure_parts_for_firms(avail_shifts)

        # 5. Plan daily production & power requests from orders received + restock + restart targets (Rule 5!)
        planned_batches = self._plan_daily_batches(total_pop, avail_shifts)

        # 6. Allocate scarce power ONCE for today under explicit policy + shared bid auction (Rule 4!)
        power_res = self._run_daily_power_market(planned_batches, avail_shifts)
        self.last_power_result = power_res
        if power_res.batches > 0:
            productions.append(
                ProductionRecord(
                    recipe_id="power_generation",
                    producer="ceres-power",
                    batches=power_res.batches,
                    output_good="power",
                    output_qty=power_res.generated_mwh,
                    inputs_used={"reactor_fuel": power_res.fuel_burned_g, "parts": power_res.parts_used},
                    power_mwh=0,
                    shifts_used=power_res.batches * RECIPES["power_generation"].worker_shifts,
                    waste_heat_mwh=power_res.waste_heat_mwh,
                )
            )
            self.total_power_generated_mwh += power_res.generated_mwh
            self.total_waste_heat_mwh += power_res.waste_heat_mwh

        # 7. Run physical production recipes strictly limited by scarcest input (Rule 1!)
        # 7a. Polar ice -> water first so freshly melted water is available downstream
        ice_rec = self._execute_recipe(
            "ice_melting",
            planned_batches["ice_melting"],
            power_res.total_allocations.get("polar-ice", 0),
            avail_shifts["polar-ice"],
            power_res.clearing_price,
            consume_polar_deposit=True,
        )
        if ice_rec is not None:
            productions.append(ice_rec)

        # 7b. Downstream firms buy water from polar-ice via atomic post_good_sale
        self._procure_water_for_firms(planned_batches)

        # 7c. Air plant: oxygen generation + CO2 scrubbing (sharing air-plant power & shifts)
        air_pwr = power_res.total_allocations.get("air-plant", 0)
        air_sh = avail_shifts["air-plant"]
        # Prioritize scrubbing first (CO2 kills faster than O2 buffer runs out), then O2 generation
        scrub_rec = self._execute_recipe(
            "air_scrubbing",
            planned_batches["air_scrubbing"],
            air_pwr,
            air_sh,
            self.power_policy.base_tariff if "air-plant" in power_res.priority_allocations else power_res.clearing_price,
            is_service=True,
        )
        if scrub_rec is not None:
            productions.append(scrub_rec)
            air_pwr -= scrub_rec.power_mwh
            air_sh -= scrub_rec.shifts_used
        o2_rec = self._execute_recipe(
            "oxygen_generation",
            planned_batches["oxygen_generation"],
            air_pwr,
            air_sh,
            self.power_policy.base_tariff if "air-plant" in power_res.priority_allocations else power_res.clearing_price,
        )
        if o2_rec is not None:
            productions.append(o2_rec)
            self.hydrogen_vented_total_t += o2_rec.batches * 1  # 1 t H2 vented per batch

        # 7d. Habitat heating & domestic water recycling
        heat_rec = self._execute_recipe(
            "habitat_heating",
            planned_batches["habitat_heating"],
            power_res.total_allocations.get("ring-housing", 0),
            avail_shifts["ring-housing"],
            self.power_policy.base_tariff if "ring-housing" in power_res.priority_allocations else power_res.clearing_price,
            is_service=True,
        )
        if heat_rec is not None:
            productions.append(heat_rec)

        # 7e. Vat food
        food_rec = self._execute_recipe(
            "vat_food",
            planned_batches["vat_food"],
            power_res.total_allocations.get("ceres-vats", 0),
            avail_shifts["ceres-vats"],
            power_res.clearing_price,
        )
        if food_rec is not None:
            productions.append(food_rec)

        # 7f. Propellant electrolysis & cryo liquefaction
        prop_rec = self._execute_recipe(
            "propellant_electrolysis",
            planned_batches["propellant_electrolysis"],
            power_res.total_allocations.get("propellant-plant", 0),
            avail_shifts["propellant-plant"],
            power_res.clearing_price,
        )
        if prop_rec is not None:
            productions.append(prop_rec)

        # 7g. Belt workshop placeholder (Stage 5 stand-in: fixed max order book, real inputs, paid only on delivery!)
        ws_rec = self._execute_recipe(
            "workshop_fabrication",
            planned_batches["workshop_fabrication"],
            power_res.total_allocations.get("belt-workshop-placeholder", 0),
            avail_shifts["belt-workshop-placeholder"],
            power_res.clearing_price,
        )
        if ws_rec is not None:
            productions.append(ws_rec)
            ws_firm = self.firms["belt-workshop-placeholder"]
            ws_firm.orders_received_today += planned_batches["workshop_fabrication"] * RECIPES["workshop_fabrication"].output_qty
            if ws_rec.output_qty > 0:
                posting = self.ledger.post_good_sale(
                    day=self.day,
                    seller_id="belt-workshop-placeholder",
                    buyer_id="belt-workshop-buyer",
                    good_id="workshop_unit",
                    qty=ws_rec.output_qty,
                    unit_price=cfg.workshop_order_price,
                    seller_stocks=ws_firm.stocks,
                    seller_inv_cost=ws_firm.inv_cost,
                    buyer_stocks=None,
                    buyer_inv_cost=None,
                    allow_credit=True,
                    due_days=30,
                    note="workshop_export",
                )
                if posting is not None:
                    ws_firm.revenue_month += posting.total
                    ws_firm.cogs_month += posting.cogs
                    ws_firm.orders_delivered_today += ws_rec.output_qty

        # 8. Visiting ship calls (Rule 2 & 6: missing propellant, water, parts, or yard crew/power turns ships away unpaid!)
        port_summary = self._run_visiting_ships(
            yard_shifts=avail_shifts["port-yard"],
            yard_power_mwh=power_res.total_allocations.get("port-yard", 0),
        )

        # 9. Update physical atmosphere (CO2, O2, heat) & Council pays air-plant for delivered air service
        scrubbed_pd = scrub_rec.output_qty if scrub_rec else 0
        heated_pd = heat_rec.output_qty if heat_rec else 0
        self._update_atmosphere_and_air_payment(total_pop, scrubbed_pd, heated_pd, resident_consumed)

        # 10. Pay wages, income tax, family support pool, food bills, rent bills, and update resident health/behavior (Rule 7!)
        self._run_wages_and_residents(total_pop, resident_consumed)

        # 11. Reorder off-station imports (reactor_fuel & parts) with realistic synodic windows & voyage times
        self._reorder_imports(cargo_dispatched)

        # 12. Update demand EMAs (from orders_received including refused!) and replacement-cost prices (Rule 5!)
        self._update_demand_and_prices(power_res.clearing_price)

        # 13. Monthly close every 30 days (interest, loans, foreclosure, corp tax, polar-ice dividend, invoice aging)
        if (self.day + 1) % 30 == 0:
            self._run_monthly_close()

        # 14. Build complete auditable DayRecord for independent checker
        end_stocks = self._snapshot_physical_stocks()
        end_ice_reserve = self.polar_ice_reserve_t
        end_in_transit = self._snapshot_in_transit()

        day_record = {
            "day": self.day,
            "date": self.current_date_str(),
            "start_stocks": start_stocks,
            "end_stocks": end_stocks,
            "start_polar_ice_reserve_t": start_ice_reserve,
            "end_polar_ice_reserve_t": end_ice_reserve,
            "start_in_transit": start_in_transit,
            "end_in_transit": end_in_transit,
            "productions": [p.to_dict() for p in productions],
            "sales": [s.to_dict() for s in self.ledger.day_sales],
            "power": power_res.to_dict(),
            "port": port_summary,
            "cargo_dispatched": cargo_dispatched,
            "cargo_arrived": cargo_arrived,
            "resident_consumed": dict(resident_consumed),
            "stock_adjustments": stock_adjustments,
            "atmosphere": self.atmosphere.to_dict(),
            "bank_snapshot": {
                "deposits": sum(self.ledger.balances.values()),
                "domestic_loans": self.ledger.domestic_loans_total(),
                "external_loans": self.ledger.external_loans_total(),
                "ext_reserves": self.ledger.ext_reserves,
                "bank_equity": self.ledger.bank_equity,
                "partner_clearing": dict(self.ledger.partner_clearing),
                "open_invoices_count": sum(1 for inv in self.ledger.invoices.values() if inv.status == "open"),
                "open_invoices_remaining": sum(inv.remaining for inv in self.ledger.invoices.values() if inv.status == "open"),
            },
            "shares_summary": {
                "total": sum(r.count for r in self.shares.ranges),
                "ranges": [[r.start, r.end, r.holder, r.lien_loan_id] for r in self.shares.ranges],
            },
        }
        self.last_day_record = day_record
        self.day += 1
        return day_record

    # ------------------------------------------------------------------
    # Sub-steps of step_day
    # ------------------------------------------------------------------
    def _procure_parts_for_firms(self, avail_shifts: dict[str, int]) -> None:
        depot = self.firms["port-yard"]
        part_price = depot.price
        # Ordered vital-first: life support & power procure before commercial workshop when parts are tight
        ws_daily_parts = int(round(self.config.workshop_base_batches_daily * self.config.workshop_scale)) * 100
        daily_part_targets: list[tuple[str, int, bool]] = [
            ("air-plant", 2_600, True),
            ("ring-housing", 12_000, True),
            ("ceres-power", 2_900, True),
            ("ceres-vats", 1_500, True),
            ("polar-ice", 1_450, False),
            ("propellant-plant", 1_150, False),
            ("belt-workshop-placeholder", ws_daily_parts, False),
        ]
        # Reserve 7 days of vital life-support parts whenever depot stock is low
        vital_reserve = (2_600 + 12_000 + 2_900 + 1_500) * 7
        for fid, daily_need, is_vital in daily_part_targets:
            if daily_need <= 0:
                continue
            firm = self.firms[fid]
            want_stock = daily_need * 14
            cur = firm.stocks.get("parts", 0)
            buy = min(max(0, want_stock - cur), daily_need * 3)
            if buy <= 0:
                continue
            depot.orders_received_today += buy
            avail_depot = depot.stocks.get("parts", 0)
            if not is_vital:
                avail_depot = max(0, avail_depot - vital_reserve)
            sell_qty = min(buy, avail_depot)
            if sell_qty <= 0:
                depot.orders_refused_today += buy
                continue
            posting = self.ledger.post_good_sale(
                day=self.day,
                seller_id="port-yard",
                buyer_id=fid,
                good_id="parts",
                qty=sell_qty,
                unit_price=part_price,
                seller_stocks=depot.stocks,
                seller_inv_cost=depot.inv_cost,
                buyer_stocks=firm.stocks,
                buyer_inv_cost=firm.inv_cost,
                allow_credit=True,
                due_days=30,
                note="parts_supply",
            )
            if posting is not None:
                depot.revenue_month += posting.total
                depot.cogs_month += posting.cogs
                depot.orders_delivered_today += sell_qty
                if sell_qty < buy:
                    depot.orders_refused_today += buy - sell_qty
            else:
                depot.orders_refused_today += buy

    def _plan_daily_batches(self, total_pop: int, avail_shifts: dict[str, int]) -> dict[str, int]:
        """Plan batches strictly from RECIPES + orders received + restock/restart targets (Rule 1 & 5)."""
        cfg = self.config
        plans: dict[str, int] = {}

        # Air scrubbing: exact population need
        r_scrub = RECIPES["air_scrubbing"]
        plans["air_scrubbing"] = (total_pop + r_scrub.output_qty - 1) // r_scrub.output_qty

        # Oxygen generation: daily O2 consumption + refill 4-day O2 tank buffer
        o2_need_today = (total_pop * cfg.o2_kg_per_person_day_x1000 + 999_999) // 1_000_000
        o2_stock = self.firms["air-plant"].stocks.get("oxygen", 0)
        o2_target = o2_need_today * 4
        o2_want = o2_need_today + max(0, (o2_target - o2_stock + 2) // 3)
        r_o2 = RECIPES["oxygen_generation"]
        plans["oxygen_generation"] = (o2_want + r_o2.output_qty - 1) // r_o2.output_qty

        # Habitat heating: exact population need
        r_heat = RECIPES["habitat_heating"]
        plans["habitat_heating"] = (total_pop + r_heat.output_qty - 1) // r_heat.output_qty

        # Vat food: from demand_ma (orders received!) + restock toward 14-day target + restart floor
        vats = self.firms["ceres-vats"]
        food_stock = vats.stocks.get("food", 0)
        food_demand = max(vats.demand_ma, total_pop * 2)
        food_target = max(vats.min_restart_stock, food_demand * vats.target_days)
        food_want = food_demand + max(0, (food_target - food_stock) // 7)
        if food_stock > food_target * 2:
            food_want = max(0, food_demand // 2)
        r_food = RECIPES["vat_food"]
        max_food_b = avail_shifts["ceres-vats"] // r_food.worker_shifts
        plans["vat_food"] = min(max_food_b, (food_want + r_food.output_qty - 1) // r_food.output_qty)

        # Propellant: plan from orders_received EMA + restock + min_restart_stock (kills Astra #3!)
        prop = self.firms["propellant-plant"]
        prop_stock = prop.stocks.get("propellant", 0)
        # Even if demand_ma dropped during a long shutdown, min_restart_stock triggers restart production!
        prop_target = max(prop.min_restart_stock, prop.demand_ma * prop.target_days)
        if prop_stock < prop.min_restart_stock:
            # Aggressive restart batch so empty tanks recover rapidly once inputs return
            prop_want = max(prop.demand_ma, (prop_target - prop_stock + 4) // 5)
        elif prop_stock < prop_target:
            prop_want = prop.demand_ma + (prop_target - prop_stock + 6) // 7
        elif prop_stock > prop_target * 1.6:
            prop_want = max(0, prop.demand_ma // 2)
        else:
            prop_want = prop.demand_ma
        r_prop = RECIPES["propellant_electrolysis"]
        max_prop_b = avail_shifts["propellant-plant"] // r_prop.worker_shifts
        plans["propellant_electrolysis"] = min(max_prop_b, (prop_want + r_prop.output_qty - 1) // r_prop.output_qty)

        # Belt workshop placeholder: FIXED outside order book (never grows or shrinks to hide trouble!)
        ws_fixed_batches = max(0, int(round(cfg.workshop_base_batches_daily * cfg.workshop_scale)))
        r_ws = RECIPES["workshop_fabrication"]
        max_ws_b = avail_shifts["belt-workshop-placeholder"] // r_ws.worker_shifts
        plans["workshop_fabrication"] = min(ws_fixed_batches, max_ws_b)

        # Polar ice melting: plan from orders_received EMA + downstream water demand + restock
        ice_f = self.firms["polar-ice"]
        water_stock = ice_f.stocks.get("water", 0)
        water_demand = max(
            ice_f.demand_ma,
            plans["propellant_electrolysis"] * r_prop.inputs["water"]
            + plans["oxygen_generation"] * r_o2.inputs["water"]
            + plans["habitat_heating"] * r_heat.inputs["water"]
            + plans["vat_food"] * r_food.inputs["water"]
            + plans["workshop_fabrication"] * r_ws.inputs["water"],
        )
        water_target = max(ice_f.min_restart_stock, water_demand * ice_f.target_days)
        if water_stock < water_target:
            water_want = water_demand + (water_target - water_stock + 6) // 7
        elif water_stock > water_target * 1.8:
            water_want = max(0, water_demand // 2)
        else:
            water_want = water_demand
        r_ice = RECIPES["ice_melting"]
        max_ice_b = avail_shifts["polar-ice"] // r_ice.worker_shifts
        plans["ice_melting"] = min(max_ice_b, (water_want + r_ice.output_qty - 1) // r_ice.output_qty)

        return plans

    def _run_daily_power_market(
        self,
        planned_batches: dict[str, int],
        avail_shifts: dict[str, int],
    ) -> PowerAllocationResult:
        """Compute feasible power capacity, collect bids, allocate once, burn exact fuel."""
        power_firm = self.firms["ceres-power"]
        r_pwr = RECIPES["power_generation"]

        # Available reactor hardware capacity today
        hw_mwh = sum(p.daily_capacity_mwh(self.day) for p in self.reactors.values())
        hw_batches = hw_mwh // r_pwr.output_qty
        max_pwr_batches, _bn = feasible_batches(
            r_pwr,
            hw_batches,
            power_firm.stocks,
            available_power_mwh=0,
            available_shifts=avail_shifts["ceres-power"],
            hardware_cap_batches=hw_batches,
        )
        available_mwh = max_pwr_batches * r_pwr.output_qty

        # Compute each firm's power demand from exact planned batches
        firm_mwh_req: dict[str, int] = {
            "air-plant": (
                planned_batches["air_scrubbing"] * RECIPES["air_scrubbing"].power_mwh
                + planned_batches["oxygen_generation"] * RECIPES["oxygen_generation"].power_mwh
            ),
            "ring-housing": planned_batches["habitat_heating"] * RECIPES["habitat_heating"].power_mwh,
            "ceres-vats": planned_batches["vat_food"] * RECIPES["vat_food"].power_mwh,
            "polar-ice": planned_batches["ice_melting"] * RECIPES["ice_melting"].power_mwh,
            "propellant-plant": planned_batches["propellant_electrolysis"] * RECIPES["propellant_electrolysis"].power_mwh,
            "port-yard": min(
                avail_shifts["port-yard"] // SHIP_CALL_RECIPE.worker_shifts,
                self.config.base_calls_per_day + 10,
            ) * SHIP_CALL_RECIPE.power_mwh,
            "belt-workshop-placeholder": planned_batches["workshop_fabrication"] * RECIPES["workshop_fabrication"].power_mwh,
        }

        # Separate priority requests (in power_policy.priority_order) from auction bids
        priority_firms: set[str] = set()
        priority_requests: dict[str, int] = {}
        for tier in self.power_policy.priority_order:
            fid = PRIORITY_TIER_TO_FIRM.get(tier, tier)
            if fid in firm_mwh_req:
                priority_requests[tier] = firm_mwh_req[fid]
                priority_firms.add(fid)

        # Economic willingness-to-pay for non-priority firms (derived from output margin / MWh)
        firm_bid_max_price: dict[str, int] = {
            "air-plant": 60,
            "ring-housing": 45,
            "ceres-vats": 40,                 # meals have very high value per MWh
            "port-yard": 38,                  # berth fees per MWh are high
            "polar-ice": 34,                  # melting is cheap per t (0.30 MWh/t)
            "belt-workshop-placeholder": 30,  # fixed order book margin
            "propellant-plant": 20,           # most power-intensive (6.5 MWh/t -> marginal bidder!)
        }

        bids = list(self.pending_power_bids)
        self.pending_power_bids.clear()

        for fid, req_mwh in firm_mwh_req.items():
            if fid in priority_firms or req_mwh <= 0:
                continue
            max_p = firm_bid_max_price.get(fid, 20)
            # Only bid what the firm can afford (or on credit if allowed)
            allow_cr = self.ledger.credit_allowed("ceres-power", fid)
            ok, _reason, self.next_bid_seq = submit_power_bid(
                bids,
                self.next_bid_seq,
                day=self.day,
                bidder_id=fid,
                qty_mwh=req_mwh,
                max_price=max_p,
                on_credit=allow_cr,
                firms=self.firms,
                residents=self.residents,
                ledger=self.ledger,
                purpose="production",
            )
            _ = ok

        res = allocate_power(
            day=self.day,
            available_mwh=available_mwh,
            policy=self.power_policy,
            priority_requests=priority_requests,
            auction_bids=bids,
            cfg=self.config,
            ledger=self.ledger,
            firms=self.firms,
            residents=self.residents,
        )

        # Execute exact power_generation recipe batches to supply delivered MWh
        total_delivered = sum(res.total_allocations.values())
        if total_delivered > 0:
            batches_needed = (total_delivered + r_pwr.output_qty - 1) // r_pwr.output_qty
            actual_batches = min(batches_needed, max_pwr_batches)
            gen_mwh = actual_batches * r_pwr.output_qty
            fuel_used = actual_batches * r_pwr.inputs["reactor_fuel"]
            parts_used = actual_batches * r_pwr.inputs["parts"]
            # Consume exact inputs & release book cost to expense_month
            self._consume_firm_input(power_firm, "reactor_fuel", fuel_used, to_expense=True)
            self._consume_firm_input(power_firm, "parts", parts_used, to_expense=True)
            res.batches = actual_batches
            res.generated_mwh = gen_mwh
            res.curtailed_mwh = gen_mwh - total_delivered
            res.waste_heat_mwh = actual_batches * r_pwr.waste_heat_mwh
            res.fuel_burned_g = fuel_used
            res.parts_used = parts_used

        for pen in res.penalties:
            self._emit_event("power_nonpayment_penalty", pen)
        if total_delivered < sum(firm_mwh_req.values()):
            self.service_failure_days["power"] += 1

        return res

    def _consume_firm_input(self, firm: Firm, good_id: str, qty: int, *, to_expense: bool) -> int:
        """Consume `qty` from `firm.stocks[good_id]` and return its weighted-average integer book cost."""
        if qty <= 0:
            return 0
        cur_qty = firm.stocks.get(good_id, 0)
        if cur_qty < qty:
            raise AssertionError(f"{firm.id} underflow consuming {qty} {good_id} (have {cur_qty})")
        cur_cost = firm.inv_cost.get(good_id, 0)
        cost_used = (cur_cost * qty) // cur_qty if cur_qty > 0 and cur_cost > 0 else 0
        firm.stocks[good_id] = cur_qty - qty
        firm.inv_cost[good_id] = cur_cost - cost_used
        if to_expense:
            firm.expense_month += cost_used
        return cost_used

    def _procure_water_for_firms(self, planned_batches: dict[str, int]) -> None:
        ice_firm = self.firms["polar-ice"]
        water_price = ice_firm.price
        # Downstream water buyers ordered with life support first
        buyers: list[tuple[str, int]] = [
            ("air-plant", planned_batches["oxygen_generation"] * RECIPES["oxygen_generation"].inputs["water"]),
            ("ring-housing", planned_batches["habitat_heating"] * RECIPES["habitat_heating"].inputs["water"]),
            ("ceres-vats", planned_batches["vat_food"] * RECIPES["vat_food"].inputs["water"]),
            ("propellant-plant", planned_batches["propellant_electrolysis"] * RECIPES["propellant_electrolysis"].inputs["water"]),
            ("belt-workshop-placeholder", planned_batches["workshop_fabrication"] * RECIPES["workshop_fabrication"].inputs["water"]),
        ]
        for fid, daily_need in buyers:
            if daily_need <= 0:
                continue
            buyer = self.firms[fid]
            want = max(0, daily_need * 5 - buyer.stocks.get("water", 0))
            buy = min(want, daily_need * 2)
            if buy <= 0:
                continue
            ice_firm.orders_received_today += buy
            avail = ice_firm.stocks.get("water", 0)
            qty = min(buy, avail)
            if qty <= 0:
                ice_firm.orders_refused_today += buy
                continue
            posting = self.ledger.post_good_sale(
                day=self.day,
                seller_id="polar-ice",
                buyer_id=fid,
                good_id="water",
                qty=qty,
                unit_price=water_price,
                seller_stocks=ice_firm.stocks,
                seller_inv_cost=ice_firm.inv_cost,
                buyer_stocks=buyer.stocks,
                buyer_inv_cost=buyer.inv_cost,
                allow_credit=True,
                due_days=30,
                note="water_feed",
            )
            if posting is not None:
                ice_firm.revenue_month += posting.total
                ice_firm.cogs_month += posting.cogs
                ice_firm.orders_delivered_today += qty
                if qty < buy:
                    ice_firm.orders_refused_today += buy - qty
            else:
                ice_firm.orders_refused_today += buy

    def _execute_recipe(
        self,
        recipe_id: str,
        desired_batches: int,
        allocated_power_mwh: int,
        available_shifts: int,
        power_unit_price: int,
        *,
        consume_polar_deposit: bool = False,
        is_service: bool = False,
    ) -> ProductionRecord | None:
        """Execute `recipe_id` strictly limited by scarcest input (Rule 1)."""
        recipe = RECIPES[recipe_id]
        firm = self.firms[recipe.producer]

        stocks_view = dict(firm.stocks)
        if consume_polar_deposit:
            stocks_view["ice"] = self.polar_ice_reserve_t

        batches, bottleneck = feasible_batches(
            recipe,
            desired_batches,
            stocks_view,
            available_power_mwh=allocated_power_mwh,
            available_shifts=available_shifts,
        )
        if batches <= 0:
            return ProductionRecord(
                recipe_id=recipe.id,
                producer=firm.id,
                batches=0,
                output_good=recipe.output_good,
                output_qty=0,
                inputs_used={g: 0 for g in recipe.inputs},
                power_mwh=0,
                shifts_used=0,
                waste_heat_mwh=0,
                bottleneck=bottleneck,
            )

        inputs_used = recipe_inputs_for_batches(recipe, batches)
        mat_cost = 0
        for g, qty in inputs_used.items():
            if g == "ice" and consume_polar_deposit:
                self.polar_ice_reserve_t -= qty
            else:
                mat_cost += self._consume_firm_input(firm, g, qty, to_expense=is_service)

        power_used = batches * recipe.power_mwh
        shifts_used = batches * recipe.worker_shifts
        out_qty = batches * recipe.output_qty

        if not is_service:
            # Capitalize direct input materials into inventory book cost (power & payroll are already
            # booked in expense_month on settlement, avoiding double-counting while still capturing
            # exact material COGS when sold!).
            firm.stocks[recipe.output_good] = firm.stocks.get(recipe.output_good, 0) + out_qty
            firm.inv_cost[recipe.output_good] = firm.inv_cost.get(recipe.output_good, 0) + mat_cost

        return ProductionRecord(
            recipe_id=recipe.id,
            producer=firm.id,
            batches=batches,
            output_good=recipe.output_good,
            output_qty=out_qty,
            inputs_used=inputs_used,
            power_mwh=power_used,
            shifts_used=shifts_used,
            waste_heat_mwh=batches * recipe.waste_heat_mwh,
            bottleneck=bottleneck if batches < desired_batches else None,
        )

    def _run_visiting_ships(self, yard_shifts: int, yard_power_mwh: int) -> dict[str, Any]:
        """Run visiting Belt Bulker calls; missing fuel/water/parts/yard turns ships away unpaid."""
        cfg = self.config
        prop_firm = self.firms["propellant-plant"]
        ice_firm = self.firms["polar-ice"]
        yard_firm = self.firms["port-yard"]

        demand = compute_ship_demand_today(
            day=self.day,
            cfg=cfg,
            state=self.port,
            prop_price=prop_firm.price,
            water_price=ice_firm.price,
            parts_price=yard_firm.price,
            berth_fee=cfg.berth_fee_per_call,
            yard_available_shifts=yard_shifts,
            prop_stock_t=prop_firm.stocks.get("propellant", 0),
            water_stock_t=ice_firm.stocks.get("water", 0),
            parts_stock=yard_firm.stocks.get("parts", 0),
        )

        attempted = demand["want_ceres"]
        req_prop = SHIP_CALL_RECIPE.inputs["propellant"]
        req_water = SHIP_CALL_RECIPE.inputs["water"]
        req_parts = SHIP_CALL_RECIPE.inputs["parts"]
        req_shifts = SHIP_CALL_RECIPE.worker_shifts
        req_power = SHIP_CALL_RECIPE.power_mwh

        # Record total orders received (including any that will be refused!) for Rule 5 planning
        prop_firm.orders_received_today += attempted * req_prop
        ice_firm.orders_received_today += attempted * req_water
        yard_firm.orders_received_today += attempted * req_parts

        rem_shifts = yard_shifts
        rem_power = yard_power_mwh
        completed = 0
        refused = 0
        refusal_reasons: dict[str, int] = {}

        partner_open = not self.ledger.partner_cutoff.get("belt-shipping", False)

        for _ in range(attempted):
            if not partner_open:
                refused += 1
                refusal_reasons["partner_cutoff"] = refusal_reasons.get("partner_cutoff", 0) + 1
                continue
            if prop_firm.stocks.get("propellant", 0) < req_prop:
                refused += 1
                refusal_reasons["no_propellant"] = refusal_reasons.get("no_propellant", 0) + 1
                continue
            if ice_firm.stocks.get("water", 0) < req_water:
                refused += 1
                refusal_reasons["no_water"] = refusal_reasons.get("no_water", 0) + 1
                continue
            if yard_firm.stocks.get("parts", 0) < req_parts:
                refused += 1
                refusal_reasons["no_parts"] = refusal_reasons.get("no_parts", 0) + 1
                continue
            if rem_shifts < req_shifts:
                refused += 1
                refusal_reasons["no_yard_staff"] = refusal_reasons.get("no_yard_staff", 0) + 1
                continue
            if rem_power < req_power:
                refused += 1
                refusal_reasons["no_shore_power"] = refusal_reasons.get("no_shore_power", 0) + 1
                continue

            # All 4 physical requirements present -> execute atomic postings!
            p1 = self.ledger.post_good_sale(
                day=self.day, seller_id="propellant-plant", buyer_id="belt-shipping",
                good_id="propellant", qty=req_prop, unit_price=prop_firm.price,
                seller_stocks=prop_firm.stocks, seller_inv_cost=prop_firm.inv_cost,
                buyer_stocks=None, buyer_inv_cost=None, allow_credit=False, note="ship_call",
            )
            p2 = self.ledger.post_good_sale(
                day=self.day, seller_id="polar-ice", buyer_id="belt-shipping",
                good_id="water", qty=req_water, unit_price=ice_firm.price,
                seller_stocks=ice_firm.stocks, seller_inv_cost=ice_firm.inv_cost,
                buyer_stocks=None, buyer_inv_cost=None, allow_credit=False, note="ship_call",
            )
            p3 = self.ledger.post_good_sale(
                day=self.day, seller_id="port-yard", buyer_id="belt-shipping",
                good_id="parts", qty=req_parts, unit_price=yard_firm.price,
                seller_stocks=yard_firm.stocks, seller_inv_cost=yard_firm.inv_cost,
                buyer_stocks=None, buyer_inv_cost=None, allow_credit=False, note="ship_call",
            )
            p4 = self.ledger.post_service_sale(
                day=self.day, seller_id="port-yard", buyer_id="belt-shipping",
                service_id="berth_service", qty=1, unit_price=cfg.berth_fee_per_call,
                allow_credit=False, note="ship_call",
            )
            if p1 and p2 and p3 and p4:
                prop_firm.revenue_month += p1.total
                prop_firm.cogs_month += p1.cogs
                prop_firm.orders_delivered_today += req_prop
                ice_firm.revenue_month += p2.total
                ice_firm.cogs_month += p2.cogs
                ice_firm.orders_delivered_today += req_water
                yard_firm.revenue_month += p3.total + p4.total
                yard_firm.cogs_month += p3.cogs
                yard_firm.orders_delivered_today += req_parts
                rem_shifts -= req_shifts
                rem_power -= req_power
                completed += 1
            else:
                refused += 1

        if refused > 0:
            prop_firm.orders_refused_today += refused * req_prop
            ice_firm.orders_refused_today += refused * req_water
            yard_firm.orders_refused_today += refused * req_parts
            self.service_failure_days["port"] += 1

        record_port_outcome(self.port, attempted=attempted, completed=completed, refused=refused)
        return {
            "potential_calls": demand["potential_calls"],
            "attempted": attempted,
            "completed": completed,
            "refused": refused,
            "diverted_rival": demand["want_rival"],
            "cancelled": demand["cancelled"],
            "refusal_reasons": refusal_reasons,
            "ceres_bill": demand["ceres_bill"],
            "ceres_margin": demand["ceres_margin"],
            "rival_margin": demand["rival_margin"],
            "shore_power_used_mwh": completed * req_power,
            "yard_shifts_used": completed * req_shifts,
        }

    def _update_atmosphere_and_air_payment(
        self,
        total_pop: int,
        scrubbed_pd: int,
        heated_pd: int,
        resident_consumed: dict[str, int],
    ) -> None:
        cfg = self.config
        atm = self.atmosphere
        air_firm = self.firms["air-plant"]

        # Oxygen consumption drawn from air-plant's pressurized O2 buffer
        o2_needed = (total_pop * cfg.o2_kg_per_person_day_x1000 + 999_999) // 1_000_000
        o2_avail = air_firm.stocks.get("oxygen", 0)
        o2_used = min(o2_needed, o2_avail)
        if o2_used > 0:
            self._consume_firm_input(air_firm, "oxygen", o2_used, to_expense=True)
            resident_consumed["oxygen"] += o2_used

        o2_cov_bps = (o2_used * 10_000) // max(1, o2_needed)
        scrub_cov_bps = min(10_000, (scrubbed_pd * 10_000) // max(1, total_pop))
        heat_cov_bps = min(10_000, (heated_pd * 10_000) // max(1, total_pop))

        atm.o2_coverage_bps = o2_cov_bps
        atm.scrub_coverage_bps = scrub_cov_bps
        atm.heat_coverage_bps = heat_cov_bps

        # Physical CO2 buildup (checks/life.md: unvented 100 m3/p reaches 5,200 ppm <1d, 40,000 IDLH ~7d)
        unscrubbed_frac = max(0, 10_000 - scrub_cov_bps)
        if unscrubbed_frac > 0:
            atm.co2_ppm = min(80_000, atm.co2_ppm + (5_500 * unscrubbed_frac) // 10_000)
        else:
            atm.co2_ppm = max(cfg.co2_baseline_ppm, atm.co2_ppm - 6_000)

        # Physical O2 partial pressure (21.30 kPa normal)
        o2_short_frac = max(0, 10_000 - o2_cov_bps)
        if o2_short_frac > 0:
            atm.o2_kpa_x100 = max(600, atm.o2_kpa_x100 - (350 * o2_short_frac) // 10_000)
        else:
            atm.o2_kpa_x100 = min(2_130, atm.o2_kpa_x100 + 350)

        # Air quality index (0..1000) purely from physical CO2 and O2
        co2_pen = 0
        if atm.co2_ppm > cfg.co2_headache_ppm:
            co2_pen = min(1_000, ((atm.co2_ppm - cfg.co2_headache_ppm) * 1_000) // (cfg.co2_idlh_ppm - cfg.co2_headache_ppm))
        o2_pen = 0
        if atm.o2_kpa_x100 < 1_950:
            o2_pen = min(1_000, ((1_950 - atm.o2_kpa_x100) * 1_000) // 750)
        atm.air_quality = max(0, 1_000 - max(co2_pen, o2_pen))

        if atm.air_quality < 900:
            self.service_failure_days["air"] += 1
        if heat_cov_bps < 9_500:
            self.service_failure_days["heat"] += 1

        # Council pays air-plant ONLY in proportion to actual air service delivered (Rule 2!)
        delivered_service_frac_bps = min(o2_cov_bps, scrub_cov_bps)
        billed_10_res_units = (total_pop * delivered_service_frac_bps) // 100_000
        if billed_10_res_units > 0:
            posting = self.ledger.post_service_sale(
                day=self.day,
                seller_id="air-plant",
                buyer_id="ceres-council",
                service_id="air_service",
                qty=billed_10_res_units,
                unit_price=cfg.air_tariff_per_10_res,
                allow_credit=True,
                due_days=30,
                note="municipal_air_tariff",
            )
            if posting is not None:
                air_firm.revenue_month += posting.total
                self.firms["ceres-council"].expense_month += posting.total

    def _run_wages_and_residents(self, total_pop: int, resident_consumed: dict[str, int]) -> None:
        """Pay wages, tax, dependent transfers, food, rent, and update health/behavior identically
        for EVERY ResidentUnit (both aggregate groups AND the 20 named people!).
        """
        cfg = self.config
        vats = self.firms["ceres-vats"]
        housing = self.firms["ring-housing"]
        council = self.firms["ceres-council"]

        # 1. Wages & income tax (exact per-worker integer math so named people and groups match identically!)
        # Explicit family support pool: employed units contribute family_support_bps of net wage
        family_pool = 0
        family_contributors: list[tuple[str, int]] = []

        for uid in sorted(self.residents.keys()):
            u = self.residents[uid]
            if u.count <= 0 or u.role != "worker" or u.employer_id is None:
                continue
            emp = self.firms[u.employer_id]
            # Striking units earn 0 wages; healthy/working units earn wage * count
            paid_workers = 0 if u.on_strike else u.count
            if paid_workers <= 0:
                continue
            tax_per_w = (emp.wage * cfg.income_tax_bps) // 10_000
            net_per_w = emp.wage - tax_per_w
            supp_per_w = (net_per_w * cfg.family_support_bps) // 10_000
            gross = paid_workers * emp.wage
            tax = paid_workers * tax_per_w
            net = paid_workers * net_per_w
            emp.expense_month += gross

            # Pay net wage (if firm lacks cash, open explicit wage-arrears invoice!)
            if self.ledger.balance(emp.id) >= gross:
                self.ledger.transfer(emp.id, u.id, net, day=self.day, reason="wage")
                self.ledger.transfer(emp.id, "ceres-council", tax, day=self.day, reason="income_tax")
                council.revenue_month += tax
                supp = paid_workers * supp_per_w
                if supp > 0:
                    family_pool += supp
                    family_contributors.append((u.id, supp))
            else:
                # Partial cash payment; unpaid wage becomes explicit open invoice!
                avail = self.ledger.balance(emp.id)
                pay_net = min(net, avail)
                if pay_net > 0:
                    self.ledger.transfer(emp.id, u.id, pay_net, day=self.day, reason="wage_partial")
                    supp = (pay_net * cfg.family_support_bps) // 10_000
                    if supp > 0:
                        family_pool += supp
                        family_contributors.append((u.id, supp))
                unpaid_w = net - pay_net
                if unpaid_w > 0:
                    self.ledger.create_invoice(
                        day=self.day, due_day=self.day + 14, seller_id=u.id, buyer_id=emp.id,
                        good_id="wage_arrears", qty=1, unit_price=unpaid_w, note="unpaid_wage",
                    )
                    emp.unpaid_wage_days += 1
                rem_cash = self.ledger.balance(emp.id)
                pay_tax = min(tax, rem_cash)
                if pay_tax > 0:
                    self.ledger.transfer(emp.id, "ceres-council", pay_tax, day=self.day, reason="income_tax_partial")
                    council.revenue_month += pay_tax
                unpaid_t = tax - pay_tax
                if unpaid_t > 0:
                    self.ledger.create_invoice(
                        day=self.day, due_day=self.day + 30, seller_id="ceres-council", buyer_id=emp.id,
                        good_id="tax_arrears", qty=1, unit_price=unpaid_t, note="unpaid_income_tax",
                    )

        # Distribute exact family_pool to all dependent units (sorted deterministically!)
        dep_units = [self.residents[uid] for uid in sorted(self.residents.keys()) if self.residents[uid].role == "dependent" and self.residents[uid].count > 0]
        total_deps = sum(u.count for u in dep_units)
        if family_pool > 0 and total_deps > 0:
            per_dep = family_pool // total_deps
            rem_pool = family_pool - per_dep * total_deps
            # Assign indivisible remainder (< total_deps) to largest dependent group so every worker pays exact supp!
            largest_dep_id = max(dep_units, key=lambda x: (x.count, x.id)).id
            contrib_idx = 0
            contrib_rem = family_contributors[0][1] if family_contributors else 0
            for du in dep_units:
                need = du.count * per_dep + (rem_pool if du.id == largest_dep_id else 0)
                while need > 0 and contrib_idx < len(family_contributors):
                    cid, _orig = family_contributors[contrib_idx]
                    take = min(need, contrib_rem, self.ledger.balance(cid))
                    if take > 0:
                        self.ledger.transfer(cid, du.id, take, day=self.day, reason="family_support")
                        need -= take
                        contrib_rem -= take
                    if contrib_rem <= 0 or self.ledger.balance(cid) <= 0:
                        contrib_idx += 1
                        contrib_rem = family_contributors[contrib_idx][1] if contrib_idx < len(family_contributors) else 0

        # 2. Food & Rent & Health & Behavioral Response (IDENTICAL loop for groups and named people!)
        meal_price = max(1, vats.price)
        total_meals_wanted = total_pop * 2
        total_meals_delivered = 0
        vats.orders_received_today += total_meals_wanted

        # Sort deterministically by unit id so allocation order is reproducible
        for uid in sorted(self.residents.keys()):
            u = self.residents[uid]
            if u.count <= 0:
                continue

            # 2a. Prioritize FOOD within cash means (no credit for spot food; cash-poor starve if broke!)
            want_meals = u.count * 2
            cash = self.ledger.balance(u.id)
            can_afford = cash // meal_price
            stock_meals = vats.stocks.get("food", 0)
            buy_meals = min(want_meals, can_afford, stock_meals)

            if buy_meals > 0:
                posting = self.ledger.post_good_sale(
                    day=self.day,
                    seller_id="ceres-vats",
                    buyer_id=u.id,
                    good_id="food",
                    qty=buy_meals,
                    unit_price=meal_price,
                    seller_stocks=vats.stocks,
                    seller_inv_cost=vats.inv_cost,
                    buyer_stocks=None,   # eaten immediately
                    buyer_inv_cost=None,
                    allow_credit=False,
                    note="daily_meals",
                )
                if posting is not None:
                    vats.revenue_month += posting.total
                    vats.cogs_month += posting.cogs
                    vats.orders_delivered_today += buy_meals
                    resident_consumed["food"] += buy_meals
                    total_meals_delivered += buy_meals
                else:
                    buy_meals = 0

            missed_meals = want_meals - buy_meals
            if missed_meals > 0:
                vats.orders_refused_today += missed_meals
                u.missed_meals_total += missed_meals

            # 2b. Rent paid to ring-housing (unpaid rent becomes explicit open rent invoice on BOTH books!)
            rent_unit_price = cfg.rent_by_ring[u.ring]
            # Residents only owe rent proportional to actual heated habitation (or full rent when ring exists)
            rent_posting = self.ledger.post_service_sale(
                day=self.day,
                seller_id="ring-housing",
                buyer_id=u.id,
                service_id="rent",
                qty=u.count,
                unit_price=rent_unit_price,
                allow_credit=True,   # stays open rent arrears if broke (unless credit explicitly refused!)
                due_days=30,
                note=f"rent:{u.ring}",
            )
            if rent_posting is not None:
                housing.revenue_month += rent_posting.total

            # 2c. Physical harm from lack of food, air, or heat (Rule 7!)
            food_cov_bps = (buy_meals * 10_000) // max(1, want_meals)
            if food_cov_bps < 9_000:
                u.hunger_days += 1
                hunger_dmg = ((10_000 - food_cov_bps) * 20) // 10_000 + min(30, u.hunger_days * 2)
            else:
                u.hunger_days = max(0, u.hunger_days - 2)
                hunger_dmg = 0

            if self.atmosphere.air_quality < 900:
                air_dmg = ((900 - self.atmosphere.air_quality) * 60) // 900 + 5
                u.air_stress = min(1_000, u.air_stress + air_dmg * 3)
            else:
                air_dmg = 0
                u.air_stress = max(0, u.air_stress - 80)

            # Individual spare power bought mitigates cold stress!
            eff_heat_bps = self.atmosphere.heat_coverage_bps
            if u.bought_spare_power_mwh > 0 and eff_heat_bps < 10_000:
                # 1 MWh heats ~50 people for a day
                extra_bps = min(10_000 - eff_heat_bps, (u.bought_spare_power_mwh * 50 * 10_000) // max(1, u.count))
                eff_heat_bps += extra_bps
            u.bought_spare_power_mwh = 0

            if eff_heat_bps < 9_500:
                cold_dmg = ((10_000 - eff_heat_bps) * 25) // 10_000 + 3
                u.cold_stress = min(1_000, u.cold_stress + cold_dmg * 3)
            else:
                cold_dmg = 0
                u.cold_stress = max(0, u.cold_stress - 80)

            total_dmg = hunger_dmg + air_dmg + cold_dmg
            if total_dmg > 0:
                u.health = max(0, u.health - total_dmg)
            else:
                u.health = min(980, u.health + 15)

            # 2d. People notice harm and ACT within their means (Rule 7!)
            # Action 1: Workers in commercial/port/industrial sectors strike when air/cold/hunger hits!
            # (Per docs/history.md: life-support duty crews keep air/power/heat running and never self-sabotage
            # the scrubbers, though they still suffer full physical sickness absenteeism when harmed.)
            if u.role == "worker" and u.employer_id not in ("air-plant", "ring-housing", "ceres-power", "ceres-vats"):
                if not u.on_strike and (u.air_stress >= 250 or u.cold_stress >= 300 or u.hunger_days >= 5):
                    u.on_strike = True
                    u.strike_days = 1
                    self._emit_event("workers_strike", {"unit_id": u.id, "employer_id": u.employer_id, "air_stress": u.air_stress, "cold_stress": u.cold_stress, "hunger_days": u.hunger_days})
                elif u.on_strike:
                    if (u.air_stress < 80 and u.cold_stress < 80 and u.hunger_days == 0 and u.health >= 700) or u.strike_days >= 14:
                        u.on_strike = False
                        u.strike_days = 0
                    else:
                        u.strike_days += 1

            # Action 2: If cold and resident has spare cash above 14-day survival buffer, bid for spare power tomorrow!
            if eff_heat_bps < 8_000 and self.day >= u.power_bid_banned_until:
                survival_reserve = u.count * (meal_price * 2 + rent_unit_price) * 14
                spare_cash = self.ledger.balance(u.id) - survival_reserve
                if spare_cash >= 100:
                    want_mwh = max(1, (u.count * (10_000 - eff_heat_bps)) // (50 * 10_000))
                    max_p = min(50, max(cfg.power_base_tariff + 4, spare_cash // max(1, want_mwh)))
                    affordable_mwh = min(want_mwh, spare_cash // max(1, max_p))
                    if affordable_mwh > 0:
                        ok, _r, self.next_bid_seq = submit_power_bid(
                            self.pending_power_bids,
                            self.next_bid_seq,
                            day=self.day + 1,
                            bidder_id=u.id,
                            qty_mwh=affordable_mwh,
                            max_price=max_p,
                            on_credit=False,
                            firms=self.firms,
                            residents=self.residents,
                            ledger=self.ledger,
                            purpose="auxiliary_heat",
                        )
                        _ = ok

            # Extreme prolonged health failure causes real mortality (once per person!)
            if u.health <= 100 and u.count > 0:
                if u.is_named:
                    if u.health == 0:
                        u.count = 0
                        u.deaths_total += 1
                        self.total_deaths += 1
                        if u.employer_id is not None:
                            self.firms[u.employer_id].staff -= 1
                            u.employer_id = None
                        self._emit_event("resident_died", {"unit_id": u.id, "name": u.name, "hunger_days": u.hunger_days, "air_stress": u.air_stress, "cold_stress": u.cold_stress})
                else:
                    deaths = max(1, u.count // 200)
                    u.count -= deaths
                    u.deaths_total += deaths
                    self.total_deaths += deaths
                    if u.employer_id is not None:
                        self.firms[u.employer_id].staff -= deaths

        self.atmosphere.food_coverage_bps = (total_meals_delivered * 10_000) // max(1, total_meals_wanted)
        if self.atmosphere.food_coverage_bps < 9_500:
            self.service_failure_days["food"] += 1

    def _reorder_imports(self, cargo_dispatched: list[dict[str, Any]]) -> None:
        """Order reactor_fuel (Earth) and parts (Mars/Belt) with realistic voyage times & synodic windows."""
        cfg = self.config

        # 1. Reactor fuel from Earth (300-540d freight, 170-240d express if low, 467d synodic window)
        pwr = self.firms["ceres-power"]
        fuel_in_transit = sum(cm.qty for cm in self.cargo_manifests if cm.good_id == "reactor_fuel" and cm.status == "in_transit")
        daily_fuel_est = 70_000  # ~25.5 t/yr
        fuel_pipeline = pwr.stocks.get("reactor_fuel", 0) + fuel_in_transit
        if fuel_pipeline < daily_fuel_est * 750 and not self.ledger.partner_cutoff.get("earth-fuel-exporter", False):
            # Credit check BEFORE dispatch (Rule 3: refusing credit stops delivery!)
            order_qty = daily_fuel_est * 250  # ~17.5 t breeder fuel per shipment
            is_urgent = pwr.stocks.get("reactor_fuel", 0) < daily_fuel_est * 280
            unit_p = cfg.reactor_fuel_import_price + (4 if is_urgent else 0)
            if self.ledger.balance("ceres-power") >= order_qty * unit_p or self.ledger.credit_allowed("earth-fuel-exporter", "ceres-power"):
                # Earth synodic window every 467 days: faster near window, slower off-window
                phase = (self.day % cfg.earth_synodic_days) / cfg.earth_synodic_days
                window_penalty = int(round(abs(phase - 0.5) * 2.0 * 120))  # 0..120 days
                if is_urgent:
                    travel = self.rng.randint(cfg.earth_fast_min_days, cfg.earth_fast_max_days)
                    vkind = "fast"
                else:
                    lo = cfg.earth_freight_min_days + window_penalty // 2
                    hi = min(cfg.earth_freight_max_days, lo + 120)
                    travel = self.rng.randint(lo, max(lo, hi))
                    vkind = "freight"
                if cfg.enable_random_events and self.rng.random() < 0.06:
                    travel += self.rng.randint(15, 45)
                cm = self._add_in_transit("earth-fuel-exporter", "ceres-power", "reactor_fuel", order_qty, unit_p, self.day, self.day + travel, vkind)
                cargo_dispatched.append(cm.to_dict())

        # 2. Parts from Mars/Belt (Belt local 60-140d, Mars fast 130-210d, 1161d Mars window)
        # Dispatched on a steady cadence (>= 10 days apart) with 220-day pipeline cover so Mars delays never starve life support.
        yard = self.firms["port-yard"]
        parts_manifests = [cm for cm in self.cargo_manifests if cm.good_id == "parts" and cm.status == "in_transit"]
        parts_in_transit = sum(cm.qty for cm in parts_manifests)
        last_parts_dep = max((cm.depart_day for cm in parts_manifests), default=-999)
        daily_parts_est = max(10_000, yard.demand_ma)
        parts_pipeline = yard.stocks.get("parts", 0) + parts_in_transit
        if (
            self.day - last_parts_dep >= 10
            and parts_pipeline < daily_parts_est * 220
            and not self.ledger.partner_cutoff.get("mars-belt-parts", False)
        ):
            order_qty = daily_parts_est * 18
            unit_p = cfg.parts_import_price
            if self.ledger.balance("port-yard") >= order_qty * unit_p or self.ledger.credit_allowed("mars-belt-parts", "port-yard"):
                # Alternate Belt local supply (60-140d) and Mars supply near Mars 38-month synodic window (130-210d)
                mars_phase = (self.day % cfg.mars_synodic_days) / cfg.mars_synodic_days
                near_mars_window = mars_phase < 0.25 or mars_phase > 0.75
                if near_mars_window and self.day % 3 == 0:
                    travel = self.rng.randint(cfg.mars_fast_min_days, cfg.mars_fast_max_days)
                    vkind = "fast"
                else:
                    travel = self.rng.randint(cfg.belt_parts_min_days, cfg.belt_parts_max_days)
                    vkind = "belt_local"
                if cfg.enable_random_events and self.rng.random() < 0.06:
                    travel += self.rng.randint(15, 35)
                cm = self._add_in_transit("mars-belt-parts", "port-yard", "parts", order_qty, unit_p, self.day, self.day + travel, vkind)
                cargo_dispatched.append(cm.to_dict())

    def _update_demand_and_prices(self, power_price: int) -> None:
        """Update demand EMAs from orders_received (incl. refused) and replacement-cost prices."""
        # Update demand EMA for every goods firm from orders_received_today (Rule 5!)
        for fid in ("polar-ice", "propellant-plant", "ceres-vats", "port-yard"):
            f = self.firms[fid]
            if f.orders_received_today > 0:
                f.demand_ma = (f.demand_ma * 85 + f.orders_received_today * 15) // 100
            else:
                # Slow decay on true zero orders (never drops to 0 instantly)
                f.demand_ma = (f.demand_ma * 98) // 100

        # Update prices every 5 days from current replacement cost (kills Astra #3 frozen cost/glut bug!)
        if self.day % 5 != 0:
            return
        cfg = self.config
        parts_p = self.firms["port-yard"].price
        water_p = self.firms["polar-ice"].price

        # Polar ice water price
        ice_f = self.firms["polar-ice"]
        ice_repl = recipe_unit_replacement_cost(RECIPES["ice_melting"], {"ice": 0, "parts": parts_p}, power_price, ice_f.wage)
        ice_f.unit_cost = ice_repl
        ice_f.price = self._adaptive_price(ice_f, ice_repl, stock_qty=ice_f.stocks.get("water", 0), base_markup_bps=3200, min_price=10)

        # Propellant price
        prop_f = self.firms["propellant-plant"]
        prop_repl = recipe_unit_replacement_cost(
            RECIPES["propellant_electrolysis"], {"water": ice_f.price, "parts": parts_p}, power_price, prop_f.wage,
        )
        prop_f.unit_cost = prop_repl
        prop_f.price = self._adaptive_price(prop_f, prop_repl, stock_qty=prop_f.stocks.get("propellant", 0), base_markup_bps=1500, min_price=90)

        # Vat food price
        vats_f = self.firms["ceres-vats"]
        food_repl = recipe_unit_replacement_cost(
            RECIPES["vat_food"], {"water": ice_f.price, "parts": parts_p}, power_price, vats_f.wage,
        )
        vats_f.unit_cost = food_repl
        vats_f.price = self._adaptive_price(vats_f, food_repl, stock_qty=vats_f.stocks.get("food", 0), base_markup_bps=2500, min_price=cfg.food_base_price)

        # Parts local depot price
        yard_f = self.firms["port-yard"]
        yard_f.unit_cost = cfg.parts_import_price
        yard_f.price = self._adaptive_price(yard_f, cfg.parts_import_price + 10, stock_qty=yard_f.stocks.get("parts", 0), base_markup_bps=800, min_price=cfg.parts_import_price + 5)

    def _adaptive_price(
        self,
        firm: Firm,
        replacement_cost: int,
        *,
        stock_qty: int,
        base_markup_bps: int,
        min_price: int,
    ) -> int:
        """Honest cost-plus pricing: restarts competitively when empty, cuts margin on glut."""
        demand = max(1, firm.demand_ma)
        target_stock = max(1, demand * firm.target_days)
        if stock_qty == 0:
            # Restart quote: normal replacement cost + base markup (never spikes to lockout!)
            markup_bps = base_markup_bps
        elif stock_qty < (target_stock * 6) // 10:
            # Scarcity premium capped modestly at +2000 bps over base markup
            short_frac = (target_stock - stock_qty) / target_stock
            markup_bps = base_markup_bps + int(round(short_frac * 1800))
        elif stock_qty > (target_stock * 15) // 10:
            # Unsold inventory glut -> CUT margin down toward +300 bps!
            markup_bps = max(300, base_markup_bps // 3)
        else:
            markup_bps = base_markup_bps
        target_p = (replacement_cost * (10_000 + markup_bps) + 5_000) // 10_000
        # Smooth adjustment (+/- 15% max step per 5 days)
        lo = max(min_price, (firm.price * 85) // 100)
        hi = max(min_price, (firm.price * 115 + 99) // 100)
        return max(lo, min(hi, max(min_price, target_p)))

    def _run_monthly_close(self) -> None:
        """30-day close: settle invoices, service loans & collateral, corp tax, polar-ice dividend.

        Fixes Astra #5:
        1. Interest is accrued and included in firm expenses BEFORE profit & tax.
        2. `trailing_daily_cost` is computed BEFORE clearing monthly cost counters.
        3. Working-capital reserve (45 days trailing costs) is enforced before paying dividends.
        """
        cfg = self.config

        # 1. Settle open invoices (sorted deterministically by id!)
        for iid in sorted(self.ledger.invoices.keys()):
            inv = self.ledger.invoices[iid]
            if inv.status != "open":
                continue
            if self.ledger.is_domestic(inv.buyer_id):
                bal = self.ledger.balance(inv.buyer_id)
                if bal > 0:
                    self.ledger.pay_invoice(inv.id, bal, day=self.day)
            elif not self.ledger.partner_cutoff.get(inv.buyer_id, False):
                self.ledger.pay_invoice(inv.id, inv.remaining, day=self.day)

            # Still open and >60 days past due -> explicit default on BOTH books!
            if inv.status == "open" and self.day > inv.due_day + 60:
                unpaid = self.ledger.default_invoice(inv.id, day=self.day, note="overdue_default")
                if inv.seller_id in self.firms:
                    self.firms[inv.seller_id].bad_debt_month += unpaid
                if inv.seller_id == "ceres-power" and inv.good_id == "power":
                    pen = apply_power_nonpayment_penalty(
                        day=self.day,
                        bidder_id=inv.buyer_id,
                        unpaid_amount=unpaid,
                        cfg=cfg,
                        ledger=self.ledger,
                        firms=self.firms,
                        residents=self.residents,
                    )
                    self._emit_event("power_nonpayment_penalty", pen)

        # 2. Service all active bilateral loans (sorted deterministically by id!)
        for lid in sorted(self.ledger.loans.keys()):
            ln = self.ledger.loans[lid]
            if ln.status != "active":
                continue
            monthly_interest = (ln.remaining * ln.apr_bps) // (10_000 * 12)
            # Amortize ~0.5% principal/month on habitat/share loans (long-term 16-yr schedule)
            sched_principal = min(ln.remaining, max(1, ln.principal // 200))

            interest_payee = "ceres-credit:equity" if ln.lender_id == "ceres-credit" else ln.lender_id
            interest_paid = False
            if monthly_interest == 0:
                interest_paid = True
            elif self.ledger.balance(ln.borrower_id) >= monthly_interest:
                interest_paid = self.ledger.transfer(ln.borrower_id, interest_payee, monthly_interest, day=self.day, reason=f"loan_interest:{ln.id}")

            if interest_paid:
                if ln.borrower_id in self.firms:
                    self.firms[ln.borrower_id].interest_month += monthly_interest
                if sched_principal > 0 and self.ledger.balance(ln.borrower_id) >= sched_principal:
                    self.ledger.repay_loan_principal(ln.id, sched_principal, day=self.day)
                ln.missed_months = 0
                if ln.status == "repaid" and ln.collateral_shares > 0:
                    # Full payoff releases the share lien cleanly! (Fixes Astra #9)
                    self.shares.release_lien(ln.id)
                    ln.collateral_shares = 0
                    self._emit_event("loan_repaid_lien_released", {"loan_id": ln.id, "borrower": ln.borrower_id})
            else:
                ln.missed_months += 1
                # Foreclose collateral after 3 consecutive missed months (exact valuation, fixes Astra #9!)
                if ln.missed_months >= 3:
                    if ln.collateral_shares > 0 and ln.collateral_unit_value > 0:
                        need_shares = min(
                            ln.collateral_shares,
                            (ln.remaining + ln.collateral_unit_value - 1) // ln.collateral_unit_value,
                        )
                        seized = self.shares.foreclose_shares(ln.id, ln.lender_id, need_shares)
                        seized_val = min(ln.remaining, seized * ln.collateral_unit_value)
                        ln.remaining -= seized_val
                        ln.collateral_shares -= seized
                        self._emit_event(
                            "share_collateral_foreclosed",
                            {"loan_id": ln.id, "borrower": ln.borrower_id, "lender": ln.lender_id, "seized_shares": seized, "debt_reduced": seized_val, "residual_debt": ln.remaining},
                        )
                        if ln.remaining == 0:
                            ln.status = "repaid"
                            self.shares.release_lien(ln.id)
                            ln.collateral_shares = 0
                        elif ln.collateral_shares == 0:
                            # Residual unbacked debt written off explicitly on lender's books
                            loss = self.ledger.write_off_loan(ln.id, ln.remaining)
                            self._emit_event("loan_default_writeoff", {"loan_id": ln.id, "lender": ln.lender_id, "loss": loss})
                    else:
                        # Unsecured partial write-off (10%) + credit refusal
                        loss = self.ledger.write_off_loan(ln.id, max(1, ln.remaining // 10))
                        self.ledger.set_credit_refusal(ln.lender_id, ln.borrower_id, True)
                        self._emit_event("loan_default_writeoff", {"loan_id": ln.id, "lender": ln.lender_id, "loss": loss})

        # 3. Close every firm's monthly accrual P&L (sorted deterministically!)
        council = self.firms["ceres-council"]
        for fid in sorted(self.firms.keys()):
            firm = self.firms[fid]
            if fid == "ceres-council":
                continue
            total_monthly_cost = firm.cogs_month + firm.expense_month + firm.interest_month + firm.bad_debt_month
            # Update trailing_daily_cost BEFORE clearing monthly counters! (Fixes Astra #5)
            firm.trailing_daily_cost = max(1, total_monthly_cost // 30)
            ebt = firm.revenue_month - total_monthly_cost
            corp_tax = (max(0, ebt) * cfg.corp_tax_bps) // 10_000
            if corp_tax > 0:
                paid_tax = min(corp_tax, self.ledger.balance(fid))
                if paid_tax > 0:
                    self.ledger.transfer(fid, "ceres-council", paid_tax, day=self.day, reason="corp_tax")
                    council.revenue_month += paid_tax
                    firm.tax_paid_total += paid_tax
                unpaid_tax = corp_tax - paid_tax
                if unpaid_tax > 0:
                    self.ledger.create_invoice(
                        day=self.day, due_day=self.day + 30, seller_id="ceres-council", buyer_id=fid,
                        good_id="corp_tax_arrears", qty=1, unit_price=unpaid_tax, note="unpaid_corp_tax",
                    )
            net_profit = ebt - corp_tax
            firm.last_month_net_profit = net_profit

            # Monthly water dividend: polar-ice pays 50% of post-tax profit ABOVE 45-day cost reserve
            if fid == "polar-ice" and net_profit > 0:
                reserve_needed = firm.trailing_daily_cost * cfg.dividend_reserve_days
                distributable_cash = max(0, self.ledger.balance(fid) - reserve_needed)
                want_div = (net_profit * cfg.dividend_payout_bps) // 10_000
                div_pool = min(want_div, distributable_cash)
                per_share = div_pool // cfg.total_founding_shares
                if per_share > 0:
                    holders = self.shares.counts_by_holder()
                    paid_total = 0
                    for holder_id in sorted(holders.keys()):
                        cnt = holders[holder_id]
                        payout = cnt * per_share
                        if payout > 0 and self.ledger.transfer(fid, holder_id, payout, day=self.day, reason="water_dividend"):
                            paid_total += payout
                    firm.dividends_paid_total += paid_total
                    self.total_dividends_paid += paid_total
                    self._emit_event("water_dividend_paid", {"per_share": per_share, "total_paid": paid_total, "reserve_kept": reserve_needed})

            # Clear monthly P&L counters ONLY AFTER reserve & dividend calculation
            firm.revenue_month = 0
            firm.cogs_month = 0
            firm.expense_month = 0
            firm.interest_month = 0
            firm.bad_debt_month = 0

        # Clear council monthly counters
        council.revenue_month = 0
        council.expense_month = 0

        # 4. Normal monthly frictional job turnover (BLS JOLTS ~2.0%/month quit & rehire churn, checks/work.md).
        # Workers rotate through short unemployment spells rather than trapping one static group forever,
        # while total employer headcount stays strictly governed by firm target_staff (placeholder NEVER resizes!).
        self._run_monthly_labor_turnover()

        # Prune old settled invoices (never open invoices!) to keep saves lean
        self.ledger.prune_settled_invoices(keep_recent_day=self.day - 90)

        # Record monthly summary
        self.monthly_history.append(self._build_monthly_summary())

    def _run_monthly_labor_turnover(self) -> None:
        """Frictional 2.0%/month labor turnover (BLS JOLTS, checks/work.md & checks/money.md).

        Applied identically to aggregate groups AND named workers/unemployed so named people
        face the exact same hiring/quit dynamics as groups while keeping every firm's total
        headcount strictly equal to its target (placeholder NEVER resizes!).
        """
        for ring in ("company-decks", "inner", "middle", "outer"):
            ugid = f"group:unemployed:{ring}"
            ugrp = self.residents.get(ugid)
            if ugrp is None or ugrp.count <= 0:
                continue
            # Total monthly hires in this ring across all employers (2.0% of workers)
            total_ring_hires = 0
            ring_employers: list[tuple[str, int]] = []
            for fid in sorted(self.firms.keys()):
                firm = self.firms[fid]
                if firm.staff <= 0:
                    continue
                gid = f"group:worker:{fid}:{ring}"
                wgrp = self.residents.get(gid)
                if wgrp is None or wgrp.count <= 0:
                    continue
                churn = min((wgrp.count * 20) // 1000, ugrp.count)
                if churn <= 0:
                    continue
                total_ring_hires += churn
                ring_employers.append((fid, churn))
                # Both sides move their exact proportional bank balance!
                w_bal_move = (self.ledger.balance(gid) * churn) // wgrp.count
                u_bal_move = (self.ledger.balance(ugid) * churn) // ugrp.count
                net_w_to_u = w_bal_move - u_bal_move
                if net_w_to_u > 0:
                    self.ledger.transfer(gid, ugid, net_w_to_u, day=self.day, reason="frictional_turnover")
                elif net_w_to_u < 0:
                    self.ledger.transfer(ugid, gid, -net_w_to_u, day=self.day, reason="frictional_turnover")
                # Blend health/hunger proportionally on turnover
                ugrp.hunger_days = max(0, (ugrp.hunger_days * (ugrp.count - churn)) // max(1, ugrp.count))
                ugrp.health = min(980, (ugrp.health * (ugrp.count - churn) + wgrp.health * churn) // max(1, ugrp.count))

            # Identical monthly quit (2.0%) and hire (total_ring_hires / ring_unemployed) for named people!
            if not ring_employers:
                continue
            ring_unemp = sum(u.count for u in self.residents.values() if u.role == "unemployed" and u.ring == ring)
            hire_prob = min(0.50, total_ring_hires / max(1, ring_unemp))
            for uid in sorted(self.residents.keys()):
                u = self.residents[uid]
                if not u.is_named or u.count <= 0 or u.ring != ring:
                    continue
                if u.role == "unemployed" and self.rng.random() < hire_prob:
                    # Pick an employer in this ring weighted by churn and swap 1 slot cleanly with its group
                    fid = ring_employers[self.rng.randrange(len(ring_employers))][0]
                    wgrp = self.residents.get(f"group:worker:{fid}:{ring}")
                    if wgrp is not None and wgrp.count > 0:
                        bal_swap = self.ledger.balance(wgrp.id) // wgrp.count
                        wgrp.count -= 1
                        ugrp.count += 1
                        if bal_swap > 0:
                            self.ledger.transfer(wgrp.id, ugid, bal_swap, day=self.day, reason="named_hire_swap")
                        u.role = "worker"
                        u.employer_id = fid
                elif u.role == "worker" and u.employer_id is not None and self.rng.random() < 0.02:
                    fid = u.employer_id
                    wgrp = self.residents.get(f"group:worker:{fid}:{ring}")
                    if wgrp is not None and ugrp.count > 0:
                        bal_swap = self.ledger.balance(ugid) // ugrp.count
                        ugrp.count -= 1
                        wgrp.count += 1
                        if bal_swap > 0:
                            self.ledger.transfer(ugid, wgrp.id, bal_swap, day=self.day, reason="named_quit_swap")
                        u.role = "unemployed"
                        u.employer_id = None

    def _build_monthly_summary(self) -> dict[str, Any]:
        pop = sum(u.count for u in self.residents.values())
        emp = sum(u.count for u in self.residents.values() if u.role == "worker")
        unemp = sum(u.count for u in self.residents.values() if u.role == "unemployed")
        open_inv = [inv for inv in self.ledger.invoices.values() if inv.status == "open"]
        return {
            "day": self.day,
            "date": self.current_date_str(),
            "population": pop,
            "employed": emp,
            "employment_pct": round(100.0 * emp / max(1, pop), 2),
            "unemployed": unemp,
            "ext_reserves": self.ledger.ext_reserves,
            "bank_equity": self.ledger.bank_equity,
            "open_bills_count": len(open_inv),
            "open_bills_scrip": sum(inv.remaining for inv in open_inv),
            "propellant_price": self.firms["propellant-plant"].price,
            "water_price": self.firms["polar-ice"].price,
            "food_price": self.firms["ceres-vats"].price,
            "calls_completed_total": self.port.calls_completed_total,
            "calls_refused_total": self.port.calls_refused_total,
            "air_quality": self.atmosphere.air_quality,
            "outside_support_drawn": sum(sc.drawn_scrip for sc in self.ledger.support_contracts.values()),
        }

    # ------------------------------------------------------------------
    # Pure Read Queries (Rule 8: ZERO mutation, ZERO RNG calls!)
    # ------------------------------------------------------------------
    def current_date_str(self) -> str:
        y, m, d = (int(x) for x in self.config.start_date.split("-"))
        return (date(y, m, d) + timedelta(days=self.day)).isoformat()

    def person(self, person_id: str) -> dict[str, Any] | None:
        """Pure read of a named person. Never mutates state or draws randomness."""
        u = self.residents.get(person_id)
        if u is None or not u.is_named:
            return None
        return {
            "id": u.id,
            "name": u.name,
            "alive": u.count > 0,
            "role": u.role,
            "ring": u.ring,
            "employer_id": u.employer_id,
            "age": u.age,
            "balance": self.ledger.balance(u.id),
            "shares": self.shares.count_for_holder(u.id),
            "open_payables": self.ledger.open_payables_of(u.id),
            "open_receivables": self.ledger.open_receivables_of(u.id),
            "health": u.health,
            "hunger_days": u.hunger_days,
            "air_stress": u.air_stress,
            "cold_stress": u.cold_stress,
            "on_strike": u.on_strike,
            "missed_meals_total": u.missed_meals_total,
            "power_bid_banned_until": u.power_bid_banned_until,
        }

    def group(self, group_id: str) -> dict[str, Any] | None:
        """Pure read of an aggregate resident group."""
        u = self.residents.get(group_id)
        if u is None or u.is_named:
            return None
        bal = self.ledger.balance(u.id)
        return {
            "id": u.id,
            "name": u.name,
            "alive": u.count > 0,
            "role": u.role,
            "ring": u.ring,
            "employer_id": u.employer_id,
            "count": u.count,
            "total_balance": bal,
            "balance_per_person": bal // u.count if u.count > 0 else 0,
            "shares": self.shares.count_for_holder(u.id),
            "open_payables": self.ledger.open_payables_of(u.id),
            "health": u.health,
            "hunger_days": u.hunger_days,
            "air_stress": u.air_stress,
            "cold_stress": u.cold_stress,
            "on_strike": u.on_strike,
            "missed_meals_total": u.missed_meals_total,
        }

    def named_people_ids(self) -> list[str]:
        return sorted(uid for uid, u in self.residents.items() if u.is_named)

    def events_since(self, seq: int, limit: int = 200) -> list[dict[str, Any]]:
        out = [dict(ev) for ev in self.events if ev["seq"] > seq]
        return out[:limit]

    def report(self) -> dict[str, Any]:
        """Pure comprehensive station report (includes explicit workshop size & outside support)."""
        pop = sum(u.count for u in self.residents.values())
        emp = sum(u.count for u in self.residents.values() if u.role == "worker")
        unemp = sum(u.count for u in self.residents.values() if u.role == "unemployed")
        deps = sum(u.count for u in self.residents.values() if u.role == "dependent")

        # Savings by role and by ring
        savings_by_role: dict[str, dict[str, int]] = {}
        for role in ("worker", "unemployed", "dependent"):
            units = [u for u in self.residents.values() if u.role == role]
            cnt = sum(u.count for u in units)
            tot = sum(self.ledger.balance(u.id) for u in units)
            savings_by_role[role] = {
                "count": cnt,
                "total_scrip": tot,
                "per_person": tot // cnt if cnt > 0 else 0,
            }

        savings_by_ring: dict[str, dict[str, int]] = {}
        for ring in ("company-decks", "inner", "middle", "outer"):
            units = [u for u in self.residents.values() if u.ring == ring]
            cnt = sum(u.count for u in units)
            tot = sum(self.ledger.balance(u.id) for u in units)
            savings_by_ring[ring] = {
                "count": cnt,
                "total_scrip": tot,
                "per_person": tot // cnt if cnt > 0 else 0,
            }

        open_invs = [inv for inv in self.ledger.invoices.values() if inv.status == "open"]
        ws = self.firms["belt-workshop-placeholder"]
        outside_contracts = [sc.to_dict() for sc in self.ledger.support_contracts.values()]

        return {
            "day": self.day,
            "date": self.current_date_str(),
            "seed": self.seed,
            "rules_version": self.rules_version,
            "population": pop,
            "employed": emp,
            "employment_pct": round(100.0 * emp / max(1, pop), 2),
            "unemployed": unemp,
            "dependents": deps,
            "deaths_total": self.total_deaths,
            "placeholder_workshop": {
                "employer_id": ws.id,
                "scale": self.config.workshop_scale,
                "staff": ws.staff,
                "fixed_daily_units": int(round(self.config.workshop_base_batches_daily * self.config.workshop_scale)) * 10,
                "share_of_jobs_pct": round(100.0 * ws.staff / max(1, emp), 2),
            },
            "outside_support": {
                "total_drawn_scrip": sum(sc.drawn_scrip for sc in self.ledger.support_contracts.values()),
                "contracts": outside_contracts,
            },
            "reserves": {
                "ext_reserves": self.ledger.ext_reserves,
                "bank_equity": self.ledger.bank_equity,
                "domestic_loans": self.ledger.domestic_loans_total(),
                "external_loans": self.ledger.external_loans_total(),
                "total_deposits": sum(self.ledger.balances.values()),
            },
            "unpaid_bills": {
                "open_count": len(open_invs),
                "open_scrip": sum(inv.remaining for inv in open_invs),
                "defaulted_scrip_total": self.ledger.defaulted_scrip_total,
                "forgiven_scrip_total": self.ledger.forgiven_scrip_total,
            },
            "service_failure_days": dict(self.service_failure_days),
            "atmosphere": self.atmosphere.to_dict(),
            "power_policy": self.power_policy.to_dict(),
            "port": self.port.to_dict(),
            "prices": {
                "power_base": self.power_policy.base_tariff,
                "power_last_clearing": self.last_power_result.clearing_price if self.last_power_result else self.power_policy.base_tariff,
                "water": self.firms["polar-ice"].price,
                "propellant": self.firms["propellant-plant"].price,
                "food": self.firms["ceres-vats"].price,
                "parts": self.firms["port-yard"].price,
            },
            "stocks": {
                "reactor_fuel_g": self.firms["ceres-power"].stocks.get("reactor_fuel", 0),
                "water_t": self.firms["polar-ice"].stocks.get("water", 0),
                "propellant_t": self.firms["propellant-plant"].stocks.get("propellant", 0),
                "food_meals": self.firms["ceres-vats"].stocks.get("food", 0),
                "oxygen_t": self.firms["air-plant"].stocks.get("oxygen", 0),
                "parts_depot": self.firms["port-yard"].stocks.get("parts", 0),
            },
            "dividends_paid_total": self.total_dividends_paid,
            "savings_by_role": savings_by_role,
            "savings_by_ring": savings_by_ring,
            "firms": {
                fid: {
                    "staff": f.staff,
                    "balance": self.ledger.balance(fid),
                    "price": f.price,
                    "last_month_net_profit": f.last_month_net_profit,
                    "open_payables": self.ledger.open_payables_of(fid),
                    "open_receivables": self.ledger.open_receivables_of(fid),
                }
                for fid, f in self.firms.items()
            },
        }

    def snapshot(self) -> dict[str, Any]:
        """Pure snapshot of the station state (alias + named people summary)."""
        rep = self.report()
        rep["named_people"] = [self.person(pid) for pid in self.named_people_ids()]
        return rep

    # ------------------------------------------------------------------
    # Exact Atomic Save / Load (Rule 9)
    # ------------------------------------------------------------------
    def _rng_state_to_json(self) -> list[Any]:
        ver, internal, gauss_next = self.rng.getstate()
        return [ver, list(internal), gauss_next]

    @staticmethod
    def _rng_state_from_json(data: list[Any]) -> tuple[Any, ...]:
        return (int(data[0]), tuple(int(x) for x in data[1]), data[2])

    def to_state_dict(self) -> dict[str, Any]:
        """Complete canonical causal state (every setting, RNG state, counter, and version)."""
        return {
            "schema_version": self.schema_version,
            "rules_version": self.rules_version,
            "seed": self.seed,
            "day": self.day,
            "minute_remainder": self.minute_remainder,
            "rng_state": self._rng_state_to_json(),
            "config": self.config.to_dict(),
            "polar_ice_reserve_t": self.polar_ice_reserve_t,
            "hydrogen_vented_total_t": self.hydrogen_vented_total_t,
            "reactors": [self.reactors[k].to_dict() for k in sorted(self.reactors.keys())],
            "power_policy": self.power_policy.to_dict(),
            "firms": [self.firms[k].to_dict() for k in sorted(self.firms.keys())],
            "residents": [self.residents[k].to_dict() for k in sorted(self.residents.keys())],
            "ledger": self.ledger.to_dict(),
            "shares": self.shares.to_dict(),
            "port": self.port.to_dict(),
            "atmosphere": self.atmosphere.to_dict(),
            "next_cargo_id": self.next_cargo_id,
            "cargo_manifests": [cm.to_dict() for cm in self.cargo_manifests],
            "next_cmd_seq": self.next_cmd_seq,
            "command_queue": [[d, seq, command_to_dict(c)] for d, seq, c in self.command_queue],
            "pending_power_bids": [b.to_dict() for b in self.pending_power_bids],
            "next_bid_seq": self.next_bid_seq,
            "next_event_seq": self.next_event_seq,
            "events": list(self.events),
            "service_failure_days": dict(self.service_failure_days),
            "monthly_history": list(self.monthly_history),
            "total_deaths": self.total_deaths,
            "total_waste_heat_mwh": self.total_waste_heat_mwh,
            "total_power_generated_mwh": self.total_power_generated_mwh,
            "total_dividends_paid": self.total_dividends_paid,
        }

    def to_canonical_json(self) -> str:
        return json.dumps(self.to_state_dict(), sort_keys=True, separators=(",", ":"))

    def save(self, path: str | Path) -> None:
        """Atomically write exact versioned checkpoint (temp file + fsync + os.replace)."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        payload = self.to_canonical_json()
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)

    @classmethod
    def from_state_dict(cls, data: dict[str, Any]) -> "World":
        schema = data.get("schema_version")
        rules = data.get("rules_version")
        if schema != SAVE_SCHEMA_VERSION:
            raise ValueError(f"Unsupported save schema_version={schema!r} (expected {SAVE_SCHEMA_VERSION})")
        if rules != RULES_VERSION:
            raise ValueError(f"Incompatible rules_version={rules!r} (expected {RULES_VERSION!r})")

        cfg = StationConfig.from_dict(data["config"])
        w = cls(seed=int(data["seed"]), config=cfg)
        w.day = int(data["day"])
        w.minute_remainder = int(data["minute_remainder"])
        w.rng.setstate(cls._rng_state_from_json(data["rng_state"]))
        w.polar_ice_reserve_t = int(data["polar_ice_reserve_t"])
        w.hydrogen_vented_total_t = int(data["hydrogen_vented_total_t"])
        w.reactors = {d["id"]: ReactorPark.from_dict(d) for d in data["reactors"]}
        w.power_policy = PowerPolicy.from_dict(data["power_policy"])
        w.firms = {d["id"]: Firm.from_dict(d) for d in data["firms"]}
        w.residents = {d["id"]: ResidentUnit.from_dict(d) for d in data["residents"]}
        w.ledger = Ledger.from_dict(data["ledger"])
        w.shares = ShareRegistry.from_dict(data["shares"])
        w.port = PortTrafficState.from_dict(data["port"])
        w.atmosphere = AtmosphereState.from_dict(data["atmosphere"])
        w.next_cargo_id = int(data["next_cargo_id"])
        w.cargo_manifests = [CargoManifest.from_dict(d) for d in data["cargo_manifests"]]
        w.next_cmd_seq = int(data["next_cmd_seq"])
        w.command_queue = [(int(d), int(seq), command_from_dict(c)) for d, seq, c in data["command_queue"]]
        w.pending_power_bids = [PowerBid(**b) for b in data["pending_power_bids"]]
        w.next_bid_seq = int(data["next_bid_seq"])
        w.next_event_seq = int(data["next_event_seq"])
        w.events = list(data["events"])
        w.service_failure_days = {k: int(v) for k, v in data["service_failure_days"].items()}
        w.monthly_history = list(data["monthly_history"])
        w.total_deaths = int(data["total_deaths"])
        w.total_waste_heat_mwh = int(data["total_waste_heat_mwh"])
        w.total_power_generated_mwh = int(data["total_power_generated_mwh"])
        w.total_dividends_paid = int(data["total_dividends_paid"])
        return w

    @classmethod
    def load(cls, path: str | Path) -> "World":
        with open(Path(path), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return cls.from_state_dict(data)


class Station:
    """Thin public facade over World matching the Methuselah station boundary."""

    def __init__(self, world: World) -> None:
        self._world = world

    @classmethod
    def new(
        cls,
        seed: int = 413,
        config: StationConfig | None = None,
        *,
        warm_start_days: int = 0,
    ) -> "Station":
        return cls(World.new(seed=seed, config=config, warm_start_days=warm_start_days))

    @property
    def world(self) -> World:
        return self._world

    def submit(self, cmd: Command, *, day: int | None = None) -> int:
        return self._world.submit_command(cmd, day=day)

    def advance(self, minutes: int) -> None:
        self._world.advance(minutes)

    def advance_days(self, days: int) -> None:
        self._world.advance_days(days)

    def snapshot(self) -> dict[str, Any]:
        return self._world.snapshot()

    def report(self) -> dict[str, Any]:
        return self._world.report()

    def person(self, person_id: str) -> dict[str, Any] | None:
        return self._world.person(person_id)

    def group(self, group_id: str) -> dict[str, Any] | None:
        return self._world.group(group_id)

    def events_since(self, seq: int, limit: int = 200) -> list[dict[str, Any]]:
        return self._world.events_since(seq, limit=limit)

    def save(self, path: str | Path) -> None:
        self._world.save(path)

    @classmethod
    def load(cls, path: str | Path) -> "Station":
        return cls(World.load(path))
