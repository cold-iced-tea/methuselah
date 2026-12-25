"""Unit tests for the Ceres living station simulation (2180, schema v6 SFC)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from methuselah.society import Station
from methuselah.society.content import load_content
from methuselah.society.engine import DEFAULT_START, MINUTES_PER_DAY, Simulation
from methuselah.society.shares import TOTAL_SHARES


EXPECTED_SNAPSHOT_KEYS = {
    "schema", "time", "seed", "places", "people",
    "employers", "ships", "goods", "totals", "cost",
}
EXPECTED_PLACE_KEYS = {"id", "name", "ring", "kind", "people", "open"}
EXPECTED_PERSON_ROW_KEYS = {"id", "name", "place", "to", "arrives", "doing", "employer"}
EXPECTED_EMPLOYER_KEYS = {"id", "name", "place", "staff", "openings", "wage", "cash", "status"}
EXPECTED_SHIP_KEYS = {"id", "name", "state", "place", "departs", "arrives", "crew"}
EXPECTED_GOOD_KEYS = {"id", "name", "stock", "unit", "price", "made_per_day", "used_per_day"}
EXPECTED_TOTAL_KEYS = {
    "population", "employed", "seeking", "median_savings", "top_tenth_share",
    "money_on_station", "money_in", "money_out", "loans", "defaults", "air_health",
}
EXPECTED_COST_KEYS = {"sim_minutes", "cpu_seconds", "events", "state_bytes", "model_calls"}
EXPECTED_EVENT_KEYS = {"seq", "time", "kind", "place", "people", "employers", "text"}


class TestSocietyBoundary(unittest.TestCase):
    def test_no_campaign_engine_imports(self) -> None:
        pkg_dir = Path(__file__).resolve().parents[2] / "methuselah" / "society"
        forbidden = (
            "methuselah.world", "methuselah.engine", "methuselah.saves",
            "methuselah.ledger", "methuselah.visibility", "methuselah.lives",
            "methuselah.skills", "methuselah.obligations", "methuselah.salvage",
        )
        for py in pkg_dir.glob("*.py"):
            src = py.read_text(encoding="utf-8")
            for mod in forbidden:
                self.assertNotIn(mod, src, f"{py.name} must not reference {mod}")

    def test_snapshot_and_event_schema_2180_scale(self) -> None:
        st = Station.new(seed=7, residents=60, start=DEFAULT_START)
        st.advance(3 * MINUTES_PER_DAY)
        snap = st.snapshot()

        self.assertEqual(set(snap.keys()), EXPECTED_SNAPSHOT_KEYS)
        self.assertEqual(snap["schema"], 1)
        self.assertTrue(snap["time"].startswith("2180-08-"))
        self.assertEqual(snap["cost"]["model_calls"], 0)
        self.assertEqual(set(snap["totals"].keys()), EXPECTED_TOTAL_KEYS)
        self.assertEqual(set(snap["cost"].keys()), EXPECTED_COST_KEYS)
        self.assertEqual(snap["totals"]["population"], 1_500_000)
        self.assertEqual(len(snap["people"]), 60)
        self.assertEqual(len(snap["ships"]), 6)
        self.assertEqual(len(snap["goods"]), 11)

        self.assertEqual(set(snap["places"][0].keys()), EXPECTED_PLACE_KEYS)
        self.assertEqual(set(snap["people"][0].keys()), EXPECTED_PERSON_ROW_KEYS)
        self.assertEqual(set(snap["employers"][0].keys()), EXPECTED_EMPLOYER_KEYS)
        self.assertEqual(set(snap["ships"][0].keys()), EXPECTED_SHIP_KEYS)
        self.assertEqual(set(snap["goods"][0].keys()), EXPECTED_GOOD_KEYS)

        for ev in st.events_since(0, limit=50):
            self.assertEqual(set(ev.keys()), EXPECTED_EVENT_KEYS)
            self.assertNotIn("\n", ev["text"])

        self.assertIsNone(st.person("does-not-exist"))
        tunde = st.person("tunde-bhatt")
        self.assertIsNotNone(tunde)
        assert tunde is not None
        self.assertEqual(tunde["name"], "Tunde Bhatt")

    def test_written_residents_and_no_private_fields_leaked(self) -> None:
        bundle = load_content()
        self.assertEqual(len(bundle.residents), 29)
        st = Station.new(seed=11, residents=100, start=DEFAULT_START)
        snap_ids = {p["id"] for p in st.snapshot()["people"]}
        for r in bundle.residents:
            self.assertIn(r.id, snap_ids)
            detail = st.person(r.id)
            assert detail is not None
            self.assertEqual(detail["name"], r.name)
            self.assertEqual(detail["home"], r.home)
            self.assertEqual(detail["money"] + detail["deposit"], r.money)
            for private_key in ("knows", "topics", "wants", "life", "requests", "reactions", "greeting"):
                self.assertNotIn(private_key, detail)

    def test_no_content_facts_text_in_content_loader(self) -> None:
        content_py = (Path(__file__).resolve().parents[2] / "methuselah" / "society" / "content.py").read_text(encoding="utf-8")
        self.assertNotIn('/ "facts"', content_py)
        self.assertNotIn("'facts'", content_py)


class TestSocietySFCAndScale(unittest.TestCase):
    @staticmethod
    def _strip_cpu(snap: dict) -> dict:
        out = json.loads(json.dumps(snap))
        out["cost"].pop("cpu_seconds", None)
        out["cost"].pop("state_bytes", None)
        return out

    def test_lazy_promotion_exact_and_idempotent(self) -> None:
        sim = Simulation.new(seed=5, residents=80)
        sim.check_invariants()
        sh_cid = next(cid for cid, c in sim.cohorts.items() if c.shares > 0 and c.count > 0)
        c_before = (sim.cohorts[sh_cid].count, sim.cohorts[sh_cid].money, sim.cohorts[sh_cid].deposit, sim.cohorts[sh_cid].shares)
        m_before = sim._total_internal_money()
        p = sim.person(f"grp:{sh_cid}:a1")
        assert p is not None
        c_after = (sim.cohorts[sh_cid].count, sim.cohorts[sh_cid].money, sim.cohorts[sh_cid].deposit, sim.cohorts[sh_cid].shares)
        self.assertEqual(c_after[0], c_before[0] - 1)
        self.assertEqual(c_after[1] + p["money"], c_before[1])
        self.assertEqual(c_after[2] + p["deposit"], c_before[2])
        self.assertEqual(c_after[3], c_before[3] - 1)
        self.assertEqual(sim._total_internal_money(), m_before)
        self.assertEqual(sim.person(f"grp:{sh_cid}:a1"), p)
        sim.check_invariants()

    def test_partners_banks_shares_and_water_agreement(self) -> None:
        sim = Simulation.new(seed=1, residents=120)
        self.assertEqual(set(sim.partners.keys()), {"america", "europe", "earth_rest", "mars", "belt"})
        self.assertAlmostEqual(sim.usna_finance_start_share, 0.30, delta=0.05)
        self.assertGreater(sim.banks["usna-finance"].europe_credit_line, 0)
        self.assertEqual(sim.shares.total_shares(), TOTAL_SHARES)
        self.assertIsNotNone(sim.water_contract)
        assert sim.water_contract is not None
        self.assertEqual(sim.water_contract.buyer, "america")
        self.assertTrue(sim.water_contract.active)

        sim.advance(366 * MINUTES_PER_DAY)
        sim.check_invariants()
        self.assertFalse(sim.water_contract.active)
        self.assertGreater(sim.water_contract.total_called, 0)
        tally = sim.shares.vote_tally()
        self.assertEqual(tally["total"], TOTAL_SHARES)
        self.assertGreater(tally["proxied_total"], 0)
        self.assertGreater(tally["duty_worked_total"], 0)
        self.assertGreater(tally["duty_hired_total"], 0)
        self.assertGreater(tally["inheritances"], 0)

    def test_one_step_equals_uneven_small_steps(self) -> None:
        total_minutes = 10 * MINUTES_PER_DAY + 37
        st_one = Station.new(seed=42, residents=120, start=DEFAULT_START)
        st_one.advance(total_minutes)

        st_many = Station.new(seed=42, residents=120, start=DEFAULT_START)
        steps = [7, 13, 29, 45, 61, 119, 180, 317, 600, 1440]
        remaining, i = total_minutes, 0
        while remaining > 0:
            s = min(steps[i % len(steps)], remaining)
            st_many.advance(s)
            remaining -= s
            i += 1

        self.assertEqual(self._strip_cpu(st_one.snapshot()), self._strip_cpu(st_many.snapshot()))
        self.assertEqual(st_one.events_since(0, limit=500), st_many.events_since(0, limit=500))
        self.assertEqual(st_one.person("tunde-bhatt"), st_many.person("tunde-bhatt"))

    def test_save_and_load_continue_identically(self) -> None:
        st_a = Station.new(seed=99, residents=120, start=DEFAULT_START)
        st_a.advance(35 * MINUTES_PER_DAY + 19)
        st_a.person(f"grp:{next(iter(st_a._sim.cohorts))}:s1")

        with tempfile.TemporaryDirectory() as td:
            save_path = Path(td) / "station.json"
            st_a.save(save_path)
            st_b = Station.load(save_path)

        self.assertEqual(self._strip_cpu(st_a.snapshot()), self._strip_cpu(st_b.snapshot()))
        for delta in (11, 49, 360, 7 * MINUTES_PER_DAY, 1440 * 10):
            st_a.advance(delta)
            st_b.advance(delta)
        self.assertEqual(self._strip_cpu(st_a.snapshot()), self._strip_cpu(st_b.snapshot()))
        self.assertEqual(st_a.events_since(0, limit=500), st_b.events_since(0, limit=500))
        st_a._sim.check_invariants()
        st_b._sim.check_invariants()

    def test_exact_sfc_and_mass_balance_three_seeds_year(self) -> None:
        for seed in (1, 2, 3):
            sim = Simulation.new(seed=seed, residents=150)
            sim.advance(365 * MINUTES_PER_DAY)
            sim.check_invariants()
            tot = sim.snapshot()["totals"]
            self.assertEqual(tot["population"], sim.expected_population)
            self.assertGreater(sim.banks["ceres-credit"].loans, 0)
            self.assertGreater(sim.banks["usna-finance"].loans, 0)

    def test_america_and_europe_cutoffs_behave_differently(self) -> None:
        sa = Simulation.new(seed=1, residents=100, cut_off_america_day=1)
        sa.advance(180 * MINUTES_PER_DAY)
        sa.check_invariants()
        self.assertTrue(sa.partners["america"].cut_off)
        self.assertFalse(sa.partners["europe"].cut_off)

        se = Simulation.new(seed=1, residents=100, cut_off_europe_day=1)
        se.advance(270 * MINUTES_PER_DAY)
        se.check_invariants()
        self.assertTrue(se.partners["europe"].cut_off)
        # Europe cutoff freezes new clearing so Mars/Belt imports starve once opening buffers drain!
        self.assertGreater(se.goods["plastics"].shortage_days + se.goods["metals"].shortage_days + se.goods["parts"].shortage_days, 0)

    def test_half_power_shock_creates_real_shortage(self) -> None:
        sim = Simulation.new(seed=1, residents=150, half_power_range=(10, 50))
        sim.advance(60 * MINUTES_PER_DAY)
        sim.check_invariants()
        self.assertGreater(sim.goods["power"].shortage_days, 0)

    # ------------------------------------------------------------------
    # Direct setup tests for every rare path
    # ------------------------------------------------------------------
    def test_rare_path_ruined_shareholder_sale(self) -> None:
        sim = Simulation.new(seed=1, residents=60)
        sh = next(c for c in sim.cohorts.values() if c.shareholder and c.shares >= 10)
        # Put shareholder cohort into ruin: drain cash & savings to near zero, add heavy debt
        drain = sh.money
        sim._transfer(sh.account_id, "ceres-council", drain, "test-drain")
        sh.deposit = 0
        sim.banks[sh.bank_id].deposits -= 0  # use clean exact transfer via checking
        # Reload fresh clean setup using exact _issue_loan + cash drain
        sim = Simulation.new(seed=1, residents=60)
        sh = next(c for c in sim.cohorts.values() if c.shareholder and c.shares >= 10)
        sim._issue_loan(sh.bank_id, sh.account_id, sh.count * 2000)
        tot_dep = sh.money + sh.deposit
        sh.money += sh.deposit
        sh.deposit = 0
        sim._transfer(sh.account_id, "ceres-council", tot_dep, "test-ruin")
        sim.check_invariants()
        sim._run_monthly_shares_and_proxies()
        sim.check_invariants()
        self.assertGreater(sim.shares.sales_from_ruin, 0)

    def test_rare_path_europe_share_collateral_foreclosure(self) -> None:
        sim = Simulation.new(seed=1, residents=60)
        sh = next(c for c in sim.cohorts.values() if c.shareholder and c.shares >= 10)
        # Issue European share-collateral loan, then drain borrower cash so 3 missed months foreclose!
        lent = sim._issue_europe_share_loan(sh, 150_000, 5)
        self.assertEqual(lent, 150_000)
        self.assertEqual(sh.collateral_shares, 5)
        tot_dep = sh.money + sh.deposit
        sh.money += sh.deposit
        sh.deposit = 0
        sim._transfer(sh.account_id, "ceres-council", tot_dep, "test-ruin")
        sim.check_invariants()
        for _ in range(4):
            sim._run_monthly_credit_and_banks()
            # Keep cash zeroed to simulate sustained default
            if sh.money > 0:
                sim._transfer(sh.account_id, "ceres-council", sh.money, "test-ruin")
        sim.check_invariants()
        self.assertGreater(sim.foreclosures_to_europe, 0)
        self.assertGreater(sim.shares.vote_tally()["total"], 0)

    def test_rare_path_bank_receivership_and_recap(self) -> None:
        sim = Simulation.new(seed=1, residents=60)
        ref = sim.employers["occator-refinery"]
        bc = sim.banks["ceres-credit"]
        # Trigger huge write-off pushing CAR below 2%
        sim._issue_loan(bc.id, ref.id, bc.equity + 50_000_000)
        sim._write_off_loan(ref.id, bc.id, bc.equity + 10_000_000)
        self.assertLess(bc.car(), 0.02)
        sim.check_invariants()
        sim._run_monthly_credit_and_banks()
        sim.check_invariants()
        self.assertGreaterEqual(bc.failures_total, 1)
        self.assertGreaterEqual(bc.recaps_total, 1)

    def test_rare_path_council_debt_default(self) -> None:
        sim = Simulation.new(seed=1, residents=60)
        council = sim.employers["ceres-council"]
        sim._transfer(council.id, "ceres-vats", council.cash, "test-empty-council")
        sim.check_invariants()
        sim._run_monthly_credit_and_banks()
        sim.check_invariants()
        self.assertGreaterEqual(sim.council_defaults_total, 1)

    def test_rare_path_partner_trade_credit_default(self) -> None:
        sim = Simulation.new(seed=1, residents=60)
        mars = sim.partners["mars"]
        # Push Mars past credit limit symmetrically (exact double-entry) so arriving invoice defaults partially
        delta = mars.credit_limit + 100_000_000
        mars.clearing_balance -= delta
        sim.banks["ceres-credit"].ext_reserves += delta
        sim.banks["ceres-credit"].equity += delta
        sim.initial_rext += delta
        sim.check_invariants()
        sim._dispatch_export("mars", "propellant", 50_000, 34, "occator-refinery")
        cg = sim.cargo_in_transit[-1]
        cg.arrive_day = sim.day
        sim._settle_arriving_cargo()
        sim.check_invariants()
        self.assertGreaterEqual(mars.defaults_total, 1)
        self.assertGreater(mars.defaulted_scrip_total, 0)

    def test_venture_with_no_customers_fails(self) -> None:
        from methuselah.society.models import Employer

        sim = Simulation.new(seed=1, residents=60)
        owner = next(p for p in sim.people.values() if p.written)
        vid = "venture-test-empty"
        sim.employers[vid] = Employer(
            vid, "Empty Stall", "outer-rings-terrace", "atelier", "vacuum-operations",
            owner.id, 0, 40, 40, 1, 1, 1, "open",
            equipment_health=95, founded_day=1, bank_id=owner.bank_id, overhead_per_day=30, fixed_capital=10_000,
        )
        sim.owners[vid] = {f"person:{owner.id}": 100}
        sim._transfer("ceres-council", vid, 100, "business-investment")
        sim.check_invariants()
        # No buyers spend on this venture -> burns cash on real daily overhead/payroll and fails!
        sim.advance(32 * MINUTES_PER_DAY)
        self.assertEqual(sim.employers[vid].status, "failed")
        self.assertGreaterEqual(sim.ventures_failed_total, 1)

    def test_venture_with_customers_can_profit(self) -> None:
        from methuselah.society.models import Employer

        sim = Simulation.new(seed=1, residents=60)
        owner = next(p for p in sim.people.values() if p.written)
        owner.skills["galley-craft"] = 600
        vid = "venture-test-busy"
        sim.employers[vid] = Employer(
            vid, "Busy Broth", "inner-rings-commons", "food", "galley-craft",
            owner.id, 0, 35, 35, 1, 1, 1, "open",
            equipment_health=100, founded_day=1, bank_id=owner.bank_id, overhead_per_day=20, fixed_capital=10_000,
        )
        sim.owners[vid] = {f"person:{owner.id}": 100}
        sim._transfer("ceres-council", vid, 1000, "business-investment")
        # Route real household discretionary spending in inner ring; venture earns real revenue & profit!
        buyer = next(c for c in sim.cohorts.values() if c.ring == "inner" and c.money >= 50_000)
        paid = sim._route_local_spending(buyer.account_id, "inner", 20_000, "food", "local-stall")
        self.assertGreater(paid, 0)
        emp = sim.employers[vid]
        self.assertGreater(emp.revenue_month, emp.cost_month + emp.wage + emp.overhead_per_day)
        sim.check_invariants()

    def test_hiring_hall_income_follows_cargo(self) -> None:
        # Compare hiring-hall dock-handling income across port traffic scales (plus ice pause)
        sim_open = Simulation.new(seed=1, residents=80)
        sim_paused = Simulation.new(seed=1, residents=80, ice_pause_range=(1, 30))
        sim_half = Simulation.new(seed=1, residents=80, port_traffic_scale=0.5)
        sim_open.advance(29 * MINUTES_PER_DAY)
        sim_paused.advance(29 * MINUTES_PER_DAY)
        sim_half.advance(29 * MINUTES_PER_DAY)
        sim_open.check_invariants()
        sim_paused.check_invariants()
        sim_half.check_invariants()
        # Half port traffic sharply drops cargo handled and hiring-hall dock revenue
        self.assertGreater(sim_open.hh_cargo_revenue_month, 0)
        self.assertGreater(sim_open.hh_cargo_ewma, sim_paused.hh_cargo_ewma)
        self.assertGreater(sim_open.hh_cargo_revenue_month, sim_paused.hh_cargo_revenue_month)
        self.assertGreater(sim_open.port_state.port_rev_total, sim_half.port_state.port_rev_total * 1.5)
        self.assertNotIn("stevedoring", sim_open.ledger_by_reason)
        self.assertNotIn("venture-sales", sim_open.ledger_by_reason)

    def test_vital_firm_excess_staff_no_cash_restructures_in_months(self) -> None:
        sim = Simulation.new(seed=1, residents=80)
        yard = sim.employers["repair-yard"]
        # Drain yard cash to 0 while it holds excess staff ABOVE min_staff
        self.assertGreater(yard.staff, yard.min_staff)
        start_staff = yard.staff
        sim._transfer("repair-yard", "ceres-council", yard.cash, "test-drain-yard")
        self.assertEqual(yard.cash, 0)
        sim.check_invariants()
        # Run 30 days through _run_labor_market: proportional layoffs AND restructuring must BOTH fire!
        for _ in range(30):
            sim.day += 1
            sim._run_labor_market()
            if yard.restructures >= 1:
                break
        self.assertGreaterEqual(yard.restructures, 1)
        self.assertLess(yard.staff, start_staff)
        sim.check_invariants()

    def test_calibration_valid_and_paper_audit_runs(self) -> None:
        from methuselah.society.audit import format_audit, run_paper_audit
        from methuselah.society.calibration import load_calibration, validate_calibration

        cal = load_calibration()
        validate_calibration(cal)
        res = run_paper_audit()
        self.assertEqual(res["population"], 1_500_000)
        self.assertEqual(res["labor_gap"], 0)
        self.assertIn("council", res)
        self.assertIn("banks", res)
        self.assertIn("partners", res)
        txt = format_audit(res)
        self.assertIn("ishaan-air-plant", txt)
        self.assertIn("clinic-spinning-ward", txt)
        self.assertIn("Council Budget", txt)

    def test_calibration_v2_closed_circle_and_no_cost_based_air(self) -> None:
        from methuselah.society.audit import format_audit, run_paper_audit
        from methuselah.society.calibration import load_calibration, validate_calibration

        v2_path = Path(__file__).resolve().parents[2] / "data" / "society" / "calibration_v2.json"
        cal = load_calibration(v2_path)
        validate_calibration(cal)
        self.assertEqual(cal["schema"], 2)
        self.assertAlmostEqual(sum(float(v["value"]) for v in cal["trade_weights"].values()), 100.0, places=6)
        self.assertEqual(float(cal["macro"]["employment_rate_of_pop"]["value"]), 0.58)
        self.assertEqual(float(cal["trade_weights"]["dependent"]["value"]), 36.0)

        res = run_paper_audit(v2_path)
        self.assertEqual(res["schema"], 2)
        self.assertEqual(res["population"], 1_500_000)
        self.assertEqual(res["jobs"], 870_000)
        self.assertEqual(res["labor_gap"], 0)
        self.assertEqual(res["matrix_paid_total"], res["matrix_recv_total"])
        for f in res["firms"]:
            self.assertGreaterEqual(f["gap"], 0, f"v2 firm {f['id']} negative on paper: {f['gap']}")
        self.assertGreaterEqual(res["council"]["gap"], 0)
        for b in res["banks"]:
            self.assertGreaterEqual(b["gap"], 0)
        txt = format_audit(res)
        self.assertIn("Sector-by-Sector Payment Summary", txt)

    def test_v2_simulation_balance_dependents_and_saveload(self) -> None:
        v2_path = Path(__file__).resolve().parents[2] / "data" / "society" / "calibration_v2.json"
        sim = Simulation.new(seed=1, residents=100, calibration=v2_path)
        self.assertTrue(sim.is_v2)
        self.assertIn("retail-guild", sim.employers)
        self.assertIn("belt-crews", sim.employers)
        self.assertGreater(sum(c.count for c in sim.cohorts.values() if c.trade == "dependent"), 500_000)

        sim.advance(45 * MINUTES_PER_DAY + 19)
        sim.check_invariants()
        self.assertNotIn("council-air-budget", sim.ledger_by_reason)
        self.assertGreater(sim.ledger_by_reason.get("council-air-tariff", 0), 0)
        self.assertGreater(sim.ledger_by_reason.get("household-support", 0), 0)
        self.assertGreater(sim.ledger_by_reason.get("crew-charter", 0), 0)
        self.assertGreater(sim.ledger_by_reason.get("port-service", 0), 0)
        self.assertGreater(sim.ledger_by_reason.get("port-refit", 0), 0)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "v2.json"
            sim.save(p)
            sim2 = Simulation.load(p)
        self.assertTrue(sim2.is_v2)
        sim.advance(10 * MINUTES_PER_DAY)
        sim2.advance(10 * MINUTES_PER_DAY)
        self.assertEqual(self._strip_cpu(sim.snapshot()), self._strip_cpu(sim2.snapshot()))
        sim2.check_invariants()

        # Uneven steps == single step on v2
        s_one = Simulation.new(seed=7, residents=80, calibration=v2_path)
        s_one.advance(8 * MINUTES_PER_DAY + 41)
        s_many = Simulation.new(seed=7, residents=80, calibration=v2_path)
        rem, idx = 8 * MINUTES_PER_DAY + 41, 0
        steps = [13, 37, 90, 240, 1440]
        while rem > 0:
            step = min(steps[idx % len(steps)], rem)
            s_many.advance(step)
            rem -= step
            idx += 1
        self.assertEqual(self._strip_cpu(s_one.snapshot()), self._strip_cpu(s_many.snapshot()))

    def test_default_v2_and_v1_still_selectable(self) -> None:
        from methuselah.society.calibration import CALIBRATION_V1_PATH

        s_def = Simulation.new(seed=1, residents=80)
        self.assertTrue(s_def.is_v2)
        self.assertEqual(len(s_def.employers), 29)
        s_v1 = Simulation.new(seed=1, residents=80, calibration=CALIBRATION_V1_PATH)
        self.assertFalse(s_v1.is_v2)
        self.assertEqual(len(s_v1.employers), 20)
        s_def.advance(7 * MINUTES_PER_DAY)
        s_v1.advance(7 * MINUTES_PER_DAY)
        s_def.check_invariants()
        s_v1.check_invariants()

    def test_v2_partner_scaling_matches_pop_ratio(self) -> None:
        sim = Simulation.new(seed=71, residents=100)
        # Ship-derived port economy: Mars makes its own propellant; Belt/ship water comes from port.py
        self.assertEqual(sim.partners["mars"].demand_daily["propellant"], 0)
        self.assertEqual(sim.partners["belt"].demand_daily["water"], 0)
        self.assertEqual(sim.partners["america"].demand_daily["water"], 2740)
        self.assertEqual(sim.water_contract.yearly_quota, 12_000_000)
        # Traffic and population are separate settings + slow rival-stop response
        sim_half = Simulation.new(seed=71, residents=100, port_traffic_scale=0.5)
        self.assertEqual(sim_half.total_population, sim.total_population)
        self.assertAlmostEqual(sim_half.port_state.traffic_scale, 0.5)
        sh_before = sim_half.port_state.avg_traffic_share()
        sim_half.port_state.update_monthly_attractiveness(
            prop_price=72, prop_base_price=49,
            dock_staff=10, dock_target=100,
            yard_staff=10, yard_target=100,
            yard_health=50, unemp_rate=0.25, air_health=70.0,
            prop_type="h2o2", power_price_mwh=5,
        )
        self.assertLess(sim_half.port_state.avg_traffic_share(), sh_before)
        # Water tankers loading Ceres ice have no alternative fuel stop in range
        self.assertEqual(sim_half.port_state.traffic_share["water-tanker"], 1.0)
        # Rival cannot steal more than its slowly built capacity share
        self.assertGreaterEqual(sim_half.port_state.avg_traffic_share(), 1.0 - sim_half.port_state.rival_capacity_share - 0.01)
        # Round-trip save/load preserves port_state
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "port.json"
            sim_half.save(p)
            reloaded = Simulation.load(p)
        self.assertAlmostEqual(reloaded.port_state.traffic_scale, 0.5)
        self.assertAlmostEqual(reloaded.port_state.avg_traffic_share(), sim_half.port_state.avg_traffic_share())

    def test_watch_default_start_is_2180(self) -> None:
        from tools.watch import fake_station, fishbowl

        self.assertTrue(fishbowl.DEFAULT_START.startswith("2180-"))
        self.assertTrue(fake_station.DEFAULT_START.startswith("2180-"))

    def test_learning_alongside_work_keeps_pay_and_slow_skill(self) -> None:
        sim = Simulation.new(seed=71, residents=120)
        p = sim.people["tunde-bhatt"]
        self.assertIsNotNone(p.employer)
        emp = sim.employers[p.employer]
        emp.cash = max(emp.cash, 100_000)
        sid = emp.skill_id
        start_skill = p.skills.get(sid, 0)
        p.training_skill = sid
        p.training_days_left = 40
        p.sick_days = 0
        start_money = p.money
        # One workday during apprenticeship MUST still pay wages!
        sim.day = 1
        sim._run_residents_day(0)
        self.assertGreater(p.money, start_money)
        self.assertEqual(p.training_days_left, 39)
        # Finishing apprenticeship grants modest skill (< +60, never +180) and a separate certificate
        p.training_days_left = 1
        sim.day = 2
        sim._run_residents_day(1)
        self.assertLess(p.skills[sid] - start_skill, 60)
        self.assertIn(f"{sid}:apprentice", p.certs)
        self.assertTrue(any("certificate" in str(ch[1]).lower() for ch in p.choices))

    def test_individual_life_turns_and_certs_roundtrip(self) -> None:
        import tempfile

        sim = Simulation.new(seed=71, residents=120)
        p = sim.people["tunde-bhatt"]
        p.certs.append("cargo-handling:apprentice")
        p.dependents = 1
        p.missed_debt_months = 1
        # Trigger real hire & payoff notes
        sim._lay_off_proportional(sim.employers["hiring-hall"], sim.employers["hiring-hall"].staff)
        # Trigger real individual borrow & repay via named bank
        bank = sim.banks[p.bank_id]
        sim._issue_loan(bank.id, p.id, 100)
        sim._note_choice(p, f"Borrowed 100 scrip from {bank.name}.")
        prev_total = p.choices_total
        self.assertGreaterEqual(prev_total, 1)
        # Save/load round-trip preserves new fields cleanly
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "sim.json"
            sim.save(sp)
            loaded = Simulation.load(sp)
        lp = loaded.people["tunde-bhatt"]
        self.assertEqual(lp.certs, ["cargo-handling:apprentice"])
        self.assertEqual(lp.dependents, 1)
        self.assertEqual(lp.missed_debt_months, 1)
        self.assertEqual(lp.choices_total, prev_total)
        # Verify on-the-job skill gain uses diminishing returns (much slower at 700 than 100)
        p_low = Person_like = loaded.people["res-0040"]
        p_low.skills["cargo-handling"] = 100
        g_low = loaded._gain_skill(p_low, "cargo-handling", 10, source="work")
        p_low.skills["cargo-handling"] = 750
        g_high = loaded._gain_skill(p_low, "cargo-handling", 10, source="work")
        self.assertGreater(g_low, g_high)

    def test_household_cuts_discretionary_spending_when_poor(self) -> None:
        sim = Simulation.new(seed=71, residents=100)
        ns = [c for c in sim.cohorts.values() if not c.shareholder and c.trade not in ("unemployed", "dependent") and c.count >= 100]
        self.assertTrue(ns)
        c_rich, c_poor = ns[0], ns[1]
        c_rich.money, c_rich.deposit = c_rich.count * 1500, 0
        c_poor.money, c_poor.deposit = c_poor.count * 200, 0
        # Run 7 days so staggered slot hits both cohorts once
        sim.advance(7 * MINUTES_PER_DAY)
        # Re-check via per-cohort spend ratio on direct call
        base_r = sim.ledger_by_reason.get("hh-service", 0)
        sim2 = Simulation.new(seed=71, residents=100)
        for c in sim2.cohorts.values():
            if not c.shareholder and c.trade not in ("unemployed", "dependent"):
                c.money, c.deposit = c.count * 150, 0
        sim2.advance(7 * MINUTES_PER_DAY)
        poor_r = sim2.ledger_by_reason.get("hh-service", 0)
        self.assertLess(poor_r, base_r)

    def test_council_deficit_choices_by_bloc(self) -> None:
        sim = Simulation.new(seed=71, residents=100)
        council = sim.employers["ceres-council"]
        if council.cash > 10_000_000:
            sim._transfer("ceres-council", "america", council.cash - 10_000_000, "test-drain-council")
        start_inc = sim.tax_rate_income_bps
        start_mult = sim.council_contract_mult
        sim._run_monthly_council_budget()
        # With founding families dominant at opening, council cuts non-air contracts instead of blindly hiking income tax
        self.assertLess(sim.council_contract_mult, start_mult)
        self.assertEqual(sim.tax_rate_income_bps, start_inc)
        sim.check_invariants()

    def test_named_residents_layoffs_berth_goal_and_individual_death(self) -> None:
        sim = Simulation.new(seed=71, residents=120)
        # Named resident can be laid off just like anyone else
        tunde = sim.people["tunde-bhatt"]
        if tunde.money + tunde.deposit < 2600:
            sim._transfer("america", tunde.id, 2600 - (tunde.money + tunde.deposit), "test-seed-tunde")
        tunde.ambition = "save-for-berth"
        prev_ch = tunde.choices_total
        sim._run_person_life_turns(tunde, set(), [])
        self.assertGreater(tunde.choices_total, prev_ch)
        self.assertNotEqual(tunde.ambition, "save-for-berth")

        # Individual death increments deaths_total, transfers estate to kin, and notifies tied people
        meera = sim.people["meera-bhatt"]
        meera_name = meera.name
        d0 = sim.deaths_total
        tunde_before = tunde.money + tunde.deposit
        meera_before = meera.money + meera.deposit
        sim._apply_individual_death(meera)
        self.assertEqual(sim.deaths_total, d0 + 1)
        self.assertEqual(tunde.money + tunde.deposit, tunde_before + meera_before)
        self.assertTrue(any(f"Lost {meera_name}" in str(ch[1]) for ch in tunde.choices))
        self.assertTrue(all(str(t[0]) != "meera-bhatt" for t in tunde.ties))
        sim.check_invariants()

    def test_leading_houses_conservation_saveload_and_pressures(self) -> None:
        import tempfile
        from methuselah.society.houses import ALL_HOUSE_PRESSURES

        sim = Simulation.new(seed=71, residents=120)
        self.assertEqual(len(sim.houses), 60)
        self.assertEqual(sum(h.shares for h in sim.houses.values()), 12_000)
        self.assertEqual(sim.shares.total_shares(), 60_000)
        sim.check_invariants()
        sim.advance(60 * MINUTES_PER_DAY)
        sim.check_invariants()
        # Save/load preserves houses, pressures, and sponsored events cleanly
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "houses.json"
            sim.save(sp)
            loaded = Simulation.load(sp)
        self.assertEqual(len(loaded.houses), 60)
        self.assertEqual(loaded.house_pressures, {k: True for k in ALL_HOUSE_PRESSURES})
        loaded.check_invariants()
        # Sponsored events carry real dates spread across the upcoming month (not clustered on day % 30 == 0)
        sim.advance(120 * MINUTES_PER_DAY)
        if sim.sponsored_events:
            ev_days = [int(ev["day"]) for ev in sim.sponsored_events]
            self.assertTrue(any(d % 30 != 0 for d in ev_days), f"all events clustered on day%30==0: {ev_days}")
            self.assertTrue(all("announced_day" in ev and ev["day"] > ev["announced_day"] for ev in sim.sponsored_events))
        # Ensure houses.py code never reads evaluation metrics or _compute_totals
        import ast
        src = (Path(__file__).resolve().parents[2] / "methuselah" / "society" / "houses.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        code_names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        self.assertNotIn("median_savings", code_names)
        self.assertNotIn("top_tenth_share", code_names)
        self.assertNotIn("_compute_totals", code_names)

    def test_firm_idle_cash_returns_to_owners_and_air_plant_funds_council(self) -> None:
        sim = Simulation.new(seed=71, residents=120)
        air = sim.employers["ishaan-air-plant"]
        council = sim.employers["ceres-council"]
        # Give air plant huge idle cash far above 3 months payroll with zero net profit
        sim._transfer("america", air.id, 400_000_000, "test-air-excess")
        if air.debt > 0:
            sim._repay_loan_principal(air.id, air.bank_id, air.debt)
        c_before = council.cash
        air.revenue_month = air.depreciation_per_day * 30
        air.cost_month = 0
        sim._run_monthly_accounting_and_dividends()
        # Council (100% owner of air plant) receives returned idle cash instead of leaving it trapped
        self.assertGreater(council.cash, c_before)
        sim.check_invariants()


if __name__ == "__main__":
    unittest.main()
