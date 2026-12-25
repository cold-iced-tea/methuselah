"""Automated Stage 1 tests for methuselah/station/.

Tests real physical and economic behavior (not just bookkeeping identities):
- Independent checker module (no engine imports) reconciles mass, energy, waste heat,
  recipes, invoices, bilateral loans, bank BS, clearing, and numbered shares daily.
- Removing power stops food, worsens air and heat, and harms people (who notice and act).
- Removing propellant, parts, or yard staff turns ships away and pays the port nothing.
- Draining propellant tanks for 60 days then restoring inputs resumes production & calls
  without any bailout.
- Breaking reactors for 90 days then repairing shows who suffered, who recovered, and why.
- Explicit power priority policy changes by named authority are logged and take effect.
- Save, load, and continue 400 days across month/year ends is byte-identical.
- Reading every person, group, and report daily for a year changes nothing.
- A person outbids a company for spare power and faces the exact same non-payment penalty.
- Credit refusal stops delivery; open bills survive partner cutoffs; second-lender
  secured loans foreclose at agreed valuation and release liens on payoff.
- Named people live under the exact same rules and budgets as aggregate groups.
- Ten-year runs across 5 seeds after warm start + halved workshop placeholder.
"""

from __future__ import annotations

import ast
import json
import tempfile
import unittest
from pathlib import Path

from methuselah.station import (
    RECIPES,
    RULES_VERSION,
    SAVE_SCHEMA_VERSION,
    AdjustStock,
    BreakReactor,
    ForgiveInvoice,
    IssueLoan,
    RepairReactor,
    SetCreditRefusal,
    SetPartnerCutoff,
    SetPowerPolicy,
    SetStaff,
    Station,
    StationConfig,
    SubmitPowerBid,
    World,
    check_day_record,
    check_state_dict,
    feasible_batches,
)


class TestStationStage1(unittest.TestCase):
    def test_checker_does_not_import_engine_code(self) -> None:
        """Checker must recompute from recipes & plain data without importing engine code."""
        checker_path = Path(__file__).resolve().parents[2] / "methuselah" / "station" / "checker.py"
        tree = ast.parse(checker_path.read_text(encoding="utf-8"))
        forbidden = {"world", "power", "port", "ledger", "models", "shares", "commands"}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for mod in forbidden:
                    self.assertNotIn(mod, node.module.split("."))
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for mod in forbidden:
                        self.assertNotIn(mod, alias.name.split("."))

    def test_daily_reconciliation_full_year_by_independent_checker(self) -> None:
        """Mass, energy, waste heat, money, invoices, loans, and shares reconcile every day."""
        w = World.new(seed=413)
        self.assertEqual(check_state_dict(w.to_state_dict()), [])
        for _ in range(365):
            rec = w.step_day()
            errs = check_day_record(rec)
            self.assertEqual(errs, [], f"Day {rec['day']} violations: {errs[:5]}")
        self.assertEqual(check_state_dict(w.to_state_dict()), [])

    def test_zero_floors_scarcest_input_limits_production(self) -> None:
        """Rule 1: zero inputs/power/shifts always yield strictly zero output."""
        for rid, rec in RECIPES.items():
            if rec.power_mwh > 0:
                b, bn = feasible_batches(rec, 100, {g: 10_000_000 for g in rec.inputs}, 0, 100_000)
                self.assertEqual(b, 0, f"{rid} produced without power")
                self.assertEqual(bn, "power")
            for g in rec.inputs:
                stocks = {k: (0 if k == g else 10_000_000) for k in rec.inputs}
                b, bn = feasible_batches(rec, 100, stocks, 10_000_000, 100_000)
                self.assertEqual(b, 0, f"{rid} produced without {g}")
                self.assertEqual(bn, g)
            b, bn = feasible_batches(rec, 100, {g: 10_000_000 for g in rec.inputs}, 10_000_000, 0)
            self.assertEqual(b, 0, f"{rid} produced without shifts")
            self.assertEqual(bn, "worker_shifts")

    def test_remove_power_stops_food_worsens_air_and_harms_people(self) -> None:
        """Remove all power: food production stops, air worsens, heat stops, people are harmed."""
        cfg = StationConfig(enable_random_events=False)
        w = World.new(seed=101, config=cfg)
        # Drain food warehouse to 2 days so hunger hits quickly alongside air/heat failure,
        # and break all 7 reactor parks for 10 days.
        w.submit_command(AdjustStock("ceres-vats", "food", -36_000_000, "test_low_food"))
        for pid in sorted(w.reactors.keys()):
            w.submit_command(BreakReactor(pid, duration_days=10, reason="total_blackout_test"))

        start_health_named = w.person("person:p-08")["health"]
        start_health_group = w.group("group:worker:port-yard:inner")["health"]

        food_made = []
        for _ in range(5):
            rec = w.step_day()
            self.assertEqual(check_day_record(rec), [])
            self.assertEqual(rec["power"]["generated_mwh"], 0)
            food_prods = [p for p in rec["productions"] if p["recipe_id"] == "vat_food"]
            food_made.append(food_prods[0]["output_qty"] if food_prods else 0)

        # Food production strictly 0 on every blackout day
        self.assertEqual(food_made, [0, 0, 0, 0, 0])
        # Air worsened severely (CO2 well above 5,200 ppm ceiling, air quality dropped)
        self.assertGreater(w.atmosphere.co2_ppm, 20_000)
        self.assertLess(w.atmosphere.air_quality, 600)
        self.assertEqual(w.atmosphere.heat_coverage_bps, 0)
        # People (both named and groups) are genuinely harmed AND noticed (strikes triggered!)
        end_named = w.person("person:p-08")
        end_group = w.group("group:worker:port-yard:inner")
        self.assertLess(end_named["health"], start_health_named - 100)
        self.assertLess(end_group["health"], start_health_group - 100)
        self.assertGreater(end_named["air_stress"], 200)
        self.assertGreater(end_named["cold_stress"], 100)
        self.assertTrue(end_named["on_strike"] or end_group["on_strike"])
        self.assertTrue(any(ev["kind"] == "workers_strike" for ev in w.events))

    def test_remove_fuel_parts_or_yard_staff_turns_ships_away_unpaid(self) -> None:
        """Remove propellant, parts, or yard staff: ships turned away, port paid zero."""
        for missing in ("propellant", "parts", "yard_staff"):
            with self.subTest(missing=missing):
                cfg = StationConfig(enable_random_events=False)
                w = World.new(seed=202, config=cfg)
                if missing == "propellant":
                    # Drain propellant and block propellant-plant water feed for today so 0 propellant exists
                    w.submit_command(AdjustStock("propellant-plant", "propellant", -10_000_000, "empty_prop"))
                    w.submit_command(AdjustStock("propellant-plant", "water", -10_000_000, "no_prop_water"))
                    w.submit_command(SetCreditRefusal("polar-ice", "propellant-plant", True, "test_block"))
                    w.ledger.balances["propellant-plant"] = 0  # also no cash to buy water today
                    # Keep BS balanced cleanly via equity adjustment? Better: use SetStaff on propellant-plant!
                    w = World.new(seed=202, config=cfg)
                    w.submit_command(AdjustStock("propellant-plant", "propellant", -10_000_000, "empty_prop"))
                    w.submit_command(SetStaff("propellant-plant", 0, "stop_electrolysis"))
                elif missing == "parts":
                    w.submit_command(AdjustStock("port-yard", "parts", -100_000_000, "empty_parts"))
                elif missing == "yard_staff":
                    w.submit_command(SetStaff("port-yard", 0, "no_yard_crew"))

                rec = w.step_day()
                self.assertEqual(check_day_record(rec), [])
                self.assertEqual(rec["port"]["completed"], 0)
                turned_away = rec["port"]["refused"] + rec["port"]["diverted_rival"] + rec["port"]["cancelled"]
                self.assertEqual(turned_away, rec["port"]["potential_calls"])
                self.assertGreater(turned_away, 0)
                # Zero payment from belt-shipping to port-yard, propellant-plant, or polar-ice!
                ship_sales = [s for s in rec["sales"] if s["buyer_id"] == "belt-shipping"]
                self.assertEqual(ship_sales, [])
                self.assertEqual(check_state_dict(w.to_state_dict()), [])

    def test_drain_propellant_60_days_then_restore_recovers_without_bailout(self) -> None:
        """Drain propellant tanks & halt inputs for 60 days, then restore: production & calls resume with 0 bailout."""
        cfg = StationConfig(enable_random_events=False)
        w = World.new(seed=303, config=cfg)

        # Drain propellant tanks & take propellant-plant staff offline for 60 days (total 60-day shutdown)
        w.submit_command(AdjustStock("propellant-plant", "propellant", -10_000_000, "drain_tanks"))
        w.submit_command(SetStaff("propellant-plant", 0, "shutdown_60d"))

        for _ in range(60):
            rec = w.step_day()
            self.assertEqual(check_day_record(rec), [])
            self.assertEqual(rec["port"]["completed"], 0)

        self.assertEqual(w.firms["propellant-plant"].stocks.get("propellant", 0), 0)
        self.assertGreater(w.port.missed_fill_ema, 0.70)
        self.assertGreater(w.port.calls_refused_total, 200)
        self.assertEqual(w.report()["outside_support"]["total_drawn_scrip"], 0)

        # Restore propellant-plant staff (inputs restored, NO bailout!)
        w.submit_command(SetStaff("propellant-plant", 5_000, "restore_inputs"))

        # Run 90 days of recovery
        recent_completed = []
        for d in range(90):
            rec = w.step_day()
            self.assertEqual(check_day_record(rec), [])
            if d >= 60:
                recent_completed.append(rec["port"]["completed"])

        # Production restarted, tanks refilled, ship calls resumed, ZERO outside support!
        self.assertGreater(w.firms["propellant-plant"].stocks.get("propellant", 0), 100_000)
        avg_calls_recovered = sum(recent_completed) / len(recent_completed)
        self.assertGreater(avg_calls_recovered, 40.0, f"Expected recovered calls > 40/d, got {avg_calls_recovered:.1f}")
        self.assertEqual(w.report()["outside_support"]["total_drawn_scrip"], 0)
        self.assertEqual(check_state_dict(w.to_state_dict()), [])

    def test_break_reactor_90_days_then_repair_traces_suffering_and_recovery(self) -> None:
        """Break 2 reactor parks (8 GW) for 90 days then repair: life support holds, marginal industry curtailed, then recovers."""
        cfg = StationConfig(enable_random_events=False)
        w = World.new(seed=404, config=cfg, warm_start_days=30)

        # Break 2 parks (8 GW offline -> 20 GW = 480,000 MWh/d against ~602,000 MWh/d demand!)
        w.submit_command(BreakReactor("reactor-park-1", duration_days=90, reason="turbine_failure"))
        w.submit_command(BreakReactor("reactor-park-2", duration_days=90, reason="radiator_rupture"))

        outage_clearing_prices = []
        outage_prop_produced = []
        outage_air_qualities = []
        outage_calls = []

        for _ in range(90):
            rec = w.step_day()
            self.assertEqual(check_day_record(rec), [])
            outage_clearing_prices.append(rec["power"]["clearing_price"])
            outage_air_qualities.append(rec["atmosphere"]["air_quality"])
            outage_calls.append(rec["port"]["completed"])
            p_prod = [p for p in rec["productions"] if p["recipe_id"] == "propellant_electrolysis"]
            outage_prop_produced.append(p_prod[0]["output_qty"] if p_prod else 0)

        # During outage:
        # 1. Life support stayed protected under default priority policy ("air", "heat")!
        self.assertEqual(min(outage_air_qualities), 1_000)
        # 2. Auction power clearing price rose above regulated base tariff (11)
        self.assertGreater(max(outage_clearing_prices), cfg.power_base_tariff)
        # 3. Marginal high-power bidder (propellant-plant) suffered curtailment -> calls fell!
        self.assertLess(sum(outage_prop_produced) / 90.0, 45_000)
        self.assertLess(min(outage_calls), 50)

        # Repair happens automatically at day +90 (also verify explicit RepairReactor works)
        w.submit_command(RepairReactor("reactor-park-1", reason="repaired"))
        w.submit_command(RepairReactor("reactor-park-2", reason="repaired"))

        recovery_calls = []
        recovery_prices = []
        for d in range(90):
            rec = w.step_day()
            self.assertEqual(check_day_record(rec), [])
            if d >= 45:
                recovery_calls.append(rec["port"]["completed"])
                recovery_prices.append(rec["power"]["clearing_price"])

        # After repair: clearing price returns to base 11, ship calls recover cleanly!
        self.assertEqual(min(recovery_prices), cfg.power_base_tariff)
        self.assertGreater(sum(recovery_calls) / len(recovery_calls), 50.0)
        self.assertEqual(check_state_dict(w.to_state_dict()), [])

    def test_named_authority_can_change_power_priority_order_and_it_is_recorded(self) -> None:
        """Rule 4: ceres-council can change power priority order, recorded in history; unauthorized rejected."""
        cfg = StationConfig(enable_random_events=False)
        w = World.new(seed=505, config=cfg)

        # Unauthorized actor cannot change policy
        w.submit_command(SetPowerPolicy("propellant-plant", ("propellant", "air", "heat"), "self_serving"))
        w.step_day()
        self.assertEqual(w.power_policy.priority_order, ("air", "heat"))
        self.assertEqual(len(w.power_policy.history), 0)

        # Named authority ceres-council puts propellant first during an extreme 5-park outage (8 GW left)
        w.submit_command(SetPowerPolicy("ceres-council", ("propellant", "air", "heat"), "emergency_export_order"))
        for i in range(1, 6):
            w.submit_command(BreakReactor(f"reactor-park-{i}", duration_days=5, reason="test_scarcity"))

        rec = w.step_day()
        self.assertEqual(check_day_record(rec), [])
        self.assertEqual(w.power_policy.priority_order, ("propellant", "air", "heat"))
        self.assertEqual(len(w.power_policy.history), 1)
        self.assertEqual(w.power_policy.history[0]["authority"], "ceres-council")
        # Propellant took all 8 GW (192,000 MWh) first, leaving air starved!
        self.assertGreater(rec["power"]["priority_allocations"].get("propellant-plant", 0), 150_000)
        self.assertEqual(rec["power"]["priority_allocations"].get("air-plant", 0), 0)
        self.assertLess(rec["atmosphere"]["air_quality"], 1_000)

    def test_save_load_continue_400_days_identical_across_month_and_year_ends(self) -> None:
        """Rule 9: Atomic save/load with version check produces byte-identical future over 400 days."""
        w_orig = World.new(seed=606)
        w_orig.advance_days(45)

        with tempfile.TemporaryDirectory() as tmpdir:
            save_path = Path(tmpdir) / "ceres_day45.json"
            w_orig.save(save_path)

            # Verify version check rejects mismatched rules/schema version
            bad_path = Path(tmpdir) / "bad_ver.json"
            raw = json.loads(save_path.read_text(encoding="utf-8"))
            self.assertEqual(raw["schema_version"], SAVE_SCHEMA_VERSION)
            self.assertEqual(raw["rules_version"], RULES_VERSION)
            raw["rules_version"] = "station-core-999.0"
            bad_path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                World.load(bad_path)

            w_loaded = World.load(save_path)
            self.assertEqual(w_orig.to_canonical_json(), w_loaded.to_canonical_json())

        # Advance both 400 days across 13+ month closes and the 365-day year boundary!
        w_orig.advance_days(400)
        w_loaded.advance_days(400)

        self.assertEqual(w_orig.day, 445)
        self.assertEqual(w_orig.to_canonical_json(), w_loaded.to_canonical_json())
        self.assertEqual(check_state_dict(w_loaded.to_state_dict()), [])

    def test_reading_every_person_and_report_daily_for_year_changes_nothing(self) -> None:
        """Rule 8: Pure queries never mutate state or consume RNG draws."""
        w_watched = World.new(seed=707)
        w_unwatched = World.new(seed=707)

        named_ids = w_watched.named_people_ids()
        group_ids = [uid for uid, u in w_watched.residents.items() if not u.is_named]
        self.assertEqual(len(named_ids), 20)

        for _ in range(365):
            # Read EVERY named person, EVERY group, report, snapshot, and events before stepping
            for pid in named_ids:
                p = w_watched.person(pid)
                self.assertIsNotNone(p)
            for gid in group_ids:
                g = w_watched.group(gid)
                self.assertIsNotNone(g)
            _ = w_watched.report()
            _ = w_watched.snapshot()
            _ = w_watched.events_since(0)

            w_watched.step_day()
            w_unwatched.step_day()

        self.assertEqual(w_watched.to_canonical_json(), w_unwatched.to_canonical_json())

    def test_person_outbids_company_for_spare_power_and_faces_same_nonpayment_penalty(self) -> None:
        """Rule 4: A person and a company bid via the same function and face identical nonpayment penalties."""
        # Part A: Person outbids company when spare power is scarce
        cfg = StationConfig(enable_random_events=False)
        w = World.new(seed=808, config=cfg)
        # Break 4 reactor parks (16 GW offline -> 12 GW = 288,000 MWh/d; spare power is tightly contested!)
        for i in range(1, 5):
            w.submit_command(BreakReactor(f"reactor-park-{i}", duration_days=5, reason="scarce_test"))
        # person:sh-01 bids 500 MWh at 55 scrip/MWh (outbids propellant-plant at 20 and workshop at 30!)
        bal_before = w.ledger.balance("person:sh-01")
        w.submit_command(SubmitPowerBid("person:sh-01", qty_mwh=500, max_price=55, on_credit=False))

        rec = w.step_day()
        self.assertEqual(check_day_record(rec), [])
        self.assertEqual(rec["power"]["auction_allocations"].get("person:sh-01"), 500)
        # Propellant plant was curtailed heavily (far below 356k MWh requested) while person:sh-01 got 100%!
        self.assertLess(rec["power"]["auction_allocations"].get("propellant-plant", 0), 60_000)
        # Verify exact clearing-price debit occurred (within balance change including wage/food/rent)
        pwr_sales = [s for s in rec["sales"] if s["buyer_id"] == "person:sh-01" and s["good_id"] == "power"]
        self.assertEqual(len(pwr_sales), 1)
        self.assertEqual(pwr_sales[0]["qty"], 500)
        self.assertEqual(pwr_sales[0]["unit_price"], rec["power"]["clearing_price"])
        self.assertEqual(pwr_sales[0]["paid_now"], 500 * rec["power"]["clearing_price"])
        self.assertNotEqual(bal_before, w.ledger.balance("person:sh-01"))

        # Part B: Person AND company fail to pay identical winning spot bids -> EXACT SAME penalty!
        w2 = World.new(seed=808, config=cfg)
        # Transfer both person:p-05 and polar-ice balances down to 100 scrip cleanly via ceres-council
        w2.ledger.transfer("person:p-05", "ceres-council", w2.ledger.balance("person:p-05") - 100, day=0, reason="test_drain")
        w2.ledger.transfer("polar-ice", "ceres-council", w2.ledger.balance("polar-ice") - 100, day=0, reason="test_drain")

        # Both submit identical 500 MWh spot bids at 50 scrip/MWh (bill = 500 * clearing >= 5,500 > 100 cash!)
        w2.submit_command(SubmitPowerBid("person:p-05", qty_mwh=500, max_price=50, on_credit=False))
        w2.submit_command(SubmitPowerBid("polar-ice", qty_mwh=500, max_price=50, on_credit=False))
        rec2 = w2.step_day()
        self.assertEqual(check_day_record(rec2), [])

        pens = {p["bidder_id"]: p for p in rec2["power"]["penalties"]}
        self.assertIn("person:p-05", pens)
        self.assertIn("polar-ice", pens)
        # Identical unpaid amount, identical fine, identical ban duration, identical credit refusal!
        self.assertEqual(pens["person:p-05"]["unpaid_amount"], pens["polar-ice"]["unpaid_amount"])
        self.assertEqual(pens["person:p-05"]["fine"], pens["polar-ice"]["fine"])
        self.assertEqual(pens["person:p-05"]["banned_until_day"], pens["polar-ice"]["banned_until_day"])
        self.assertEqual(w2.residents["person:p-05"].power_bid_banned_until, w2.firms["polar-ice"].power_bid_banned_until)
        self.assertFalse(w2.ledger.credit_allowed("ceres-power", "person:p-05"))
        self.assertFalse(w2.ledger.credit_allowed("ceres-power", "polar-ice"))

        # Next day, BOTH are rejected identically if they try to bid again during the 30-day ban
        w2.submit_command(SubmitPowerBid("person:p-05", qty_mwh=10, max_price=50, on_credit=False))
        w2.submit_command(SubmitPowerBid("polar-ice", qty_mwh=10, max_price=50, on_credit=False))
        w2.step_day()
        bid_evs = [ev for ev in w2.events if ev["kind"] == "power_bid_submitted" and ev["day"] == 1]
        by_b = {ev["bidder_id"]: ev for ev in bid_evs}
        self.assertFalse(by_b["person:p-05"]["ok"])
        self.assertFalse(by_b["polar-ice"]["ok"])
        self.assertEqual(by_b["person:p-05"]["reason"], "bidder_suspended")
        self.assertEqual(by_b["polar-ice"]["reason"], "bidder_suspended")

    def test_credit_refusal_stops_delivery_and_open_bills_survive_cutoff(self) -> None:
        """Rule 3: Refusing credit stops a delivery; open bills stay open under partner cutoff; second-lender foreclosure works."""
        cfg = StationConfig(enable_random_events=False)
        w = World.new(seed=909, config=cfg)

        # 1. Refusing credit stops a cash-short good sale cleanly
        w.submit_command(SetCreditRefusal("polar-ice", "ceres-vats", True, "credit_refused_test"))
        w.step_day()
        # Drain ceres-vats cash right before the credit-required sale so it truly needs credit
        w.ledger.transfer("ceres-vats", "ceres-council", w.ledger.balance("ceres-vats"), day=w.day, reason="test_zero")
        water_before = w.firms["ceres-vats"].stocks.get("water", 0)
        res = w.ledger.post_good_sale(
            day=w.day, seller_id="polar-ice", buyer_id="ceres-vats", good_id="water",
            qty=100, unit_price=16,
            seller_stocks=w.firms["polar-ice"].stocks, seller_inv_cost=w.firms["polar-ice"].inv_cost,
            buyer_stocks=w.firms["ceres-vats"].stocks, buyer_inv_cost=w.firms["ceres-vats"].inv_cost,
            allow_credit=True,
        )
        self.assertIsNone(res)
        self.assertEqual(w.firms["ceres-vats"].stocks.get("water", 0), water_before)

        # 2. Cutting off an external partner NEVER erases an open invoice
        inv = w.ledger.create_invoice(
            day=w.day, due_day=w.day + 10, seller_id="earth-fuel-exporter", buyer_id="ceres-power",
            good_id="reactor_fuel", qty=100, unit_price=30, note="test_cutoff_invoice",
        )
        w.submit_command(SetPartnerCutoff("earth-fuel-exporter", True, "sanctions_test"))
        w.advance_days(35)
        self.assertEqual(w.ledger.invoices[inv.id].status, "open")
        self.assertEqual(w.ledger.invoices[inv.id].remaining, 3_000)

        # Explicit forgiveness closes it on both books
        w.submit_command(ForgiveInvoice(inv.id, authority="earth-fuel-exporter", reason="settlement"))
        w.step_day()
        self.assertEqual(w.ledger.invoices[inv.id].status, "forgiven")
        self.assertEqual(w.ledger.invoices[inv.id].remaining, 0)

        # 3. Second-lender (europe-bank) share-secured loan foreclosure settles against exact collateral valuation!
        w3 = World.new(seed=910, config=cfg)
        # First pay off opening loan #2 so person:sh-01's 50 shares are unencumbered, then issue a high-rate
        # 480,000 europe-bank loan (8,000/mo interest > ~5,950/mo water dividend) secured by 50 shares @ 12,000/sh.
        w3.ledger.transfer("ceres-council", "person:sh-01", 300_000, day=0, reason="test_payoff_open")
        w3.ledger.repay_loan_principal(2, 300_000, day=0)
        w3.shares.release_lien(2)
        w3.ledger.loans[2].collateral_shares = 0

        w3.submit_command(IssueLoan(
            lender_id="europe-bank", borrower_id="person:sh-01",
            principal=480_000, apr_bps=2000, collateral_shares=50, collateral_unit_value=12_000,
        ))
        w3.step_day()
        ln_new = max(w3.ledger.loans.values(), key=lambda x: x.id)
        # Drain person:sh-01 cash and make them a dependent/unemployed with 0 wages so dividend alone can't cover 8,000/mo
        w3.ledger.transfer("person:sh-01", "ceres-council", w3.ledger.balance("person:sh-01"), day=w3.day, reason="test_ruin")
        w3.residents["person:sh-01"].role = "unemployed"
        w3.residents["person:sh-01"].employer_id = None
        w3.firms["ceres-council"].staff -= 1
        for _ in range(95):  # crosses 3 monthly closes (days 30, 60, 90)
            # Keep person:sh-01 unemployed if frictional hiring tried to hire them
            if w3.residents["person:sh-01"].role == "worker":
                emp_id = w3.residents["person:sh-01"].employer_id
                w3.residents["person:sh-01"].role = "unemployed"
                w3.residents["person:sh-01"].employer_id = None
                if emp_id:
                    w3.firms[emp_id].staff -= 1
            w3.step_day()
        # Loan owed 480,000 -> at 12,000/share, ONLY 40 shares seized (not all 50!), 10 remain unencumbered!
        self.assertEqual(ln_new.status, "repaid")
        self.assertEqual(ln_new.remaining, 0)
        self.assertEqual(w3.shares.count_for_holder("europe-bank"), 40)
        self.assertEqual(w3.shares.count_for_holder("person:sh-01", unencumbered_only=True), 10)
        self.assertEqual(check_state_dict(w3.to_state_dict()), [])

    def test_named_person_matches_identical_group_budget_and_rules(self) -> None:
        """Named people live under the exact same rules and budgets as aggregate groups."""
        cfg = StationConfig(enable_random_events=False)
        w = World.new(seed=111, config=cfg)

        # Align opening per-person balance of person:p-08 (port-yard, inner) and group:worker:port-yard:inner
        pid = "person:p-08"
        gid = "group:worker:port-yard:inner"
        grp = w.residents[gid]
        per_cap = w.ledger.balance(gid) // grp.count
        diff = w.ledger.balance(pid) - per_cap
        if diff > 0:
            w.ledger.transfer(pid, "ceres-council", diff, day=0, reason="align_test")
        elif diff < 0:
            w.ledger.transfer("ceres-council", pid, -diff, day=0, reason="align_test")

        # Run 25 days (before monthly turnover blends group savings with unemployed)
        w.advance_days(25)
        p_view = w.person(pid)
        g_view = w.group(gid)
        # Exact same wage, tax, family support, food, rent -> balance per person matches within <= 2 scrip rounding!
        self.assertLessEqual(abs(p_view["balance"] - g_view["balance_per_person"]), 2)
        self.assertEqual(p_view["health"], g_view["health"])
        self.assertEqual(p_view["hunger_days"], g_view["hunger_days"])

    def test_ten_year_runs_five_seeds_and_halved_workshop(self) -> None:
        """Ten-year runs on 5 seeds after warm start + one run with placeholder workshop halved."""
        # Full workshop on 5 seeds (180-day warm start + 3,650 days = 10 years)
        for seed in (101, 202, 303, 404, 505):
            st = Station.new(seed=seed, warm_start_days=180)
            st.advance_days(3_650)
            rep = st.report()
            self.assertEqual(check_state_dict(st.world.to_state_dict()), [])
            self.assertEqual(check_day_record(st.world.last_day_record), [])
            self.assertEqual(rep["outside_support"]["total_drawn_scrip"], 0)
            # Placeholder workshop NEVER grew or shrank
            self.assertEqual(rep["placeholder_workshop"]["staff"], 630_000)
            # Station stayed alive and healthy over 10 years
            self.assertGreater(rep["population"], 1_450_000)
            self.assertGreater(rep["port"]["calls_completed_total"], 200_000)
            self.assertGreater(rep["dividends_paid_total"], 0)

        # Halved workshop placeholder (workshop_scale=0.5): must NOT resize to hide trouble!
        cfg_half = StationConfig(workshop_scale=0.5)
        st_half = Station.new(seed=101, config=cfg_half, warm_start_days=180)
        st_half.advance_days(3_650)
        rep_half = st_half.report()
        self.assertEqual(check_state_dict(st_half.world.to_state_dict()), [])
        self.assertEqual(rep_half["outside_support"]["total_drawn_scrip"], 0)
        self.assertEqual(rep_half["placeholder_workshop"]["staff"], 315_000)
        # Employment is dramatically lower (~31% vs ~52%) and unpaid bills/hardship are visibly higher!
        self.assertLess(rep_half["employment_pct"], 40.0)
        self.assertGreater(rep_half["unpaid_bills"]["defaulted_scrip_total"], 0)


if __name__ == "__main__":
    unittest.main()
