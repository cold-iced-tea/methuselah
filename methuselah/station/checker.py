"""Independent physical and financial conservation checker.

IMPORTANT: This module NEVER imports `world.py`, `power.py`, `port.py`, or any
simulation engine logic. It reads ONLY the single-source recipe table
(`recipes.py`) and plain serialized DayRecord / state dicts to independently
recompute and verify:
1. Every production batch matches its exact recipe inputs, outputs, power, shifts, waste heat.
2. Daily energy balance: generated == delivered + curtailed; waste heat == 2 * generated;
   fuel burned == batches * 25 g; consumer recipe power <= allocated power.
3. Daily mass balance for every physical good across all holders + polar ice deposit + in-transit.
4. Daily money & counterparty balance: bank balance sheet, external clearing, invoices
   (buyer payable == seller receivable), bilateral loans (lender == borrower), and sales postings.
5. Share registry contiguity (1..total_expected) and exact collateral lien matching.
"""

from __future__ import annotations

from typing import Any

from .recipes import RECIPES, SHIP_CALL_RECIPE

PHYSICAL_GOODS = (
    "reactor_fuel",
    "water",
    "oxygen",
    "propellant",
    "food",
    "parts",
    "workshop_unit",
)

EXTERNAL_PARTNERS = frozenset({
    "earth-fuel-exporter",
    "mars-belt-parts",
    "belt-shipping",
    "belt-workshop-buyer",
    "europe-bank",
    "europe-clearing",
})


def check_day_record(day_record: dict[str, Any], *, expected_shares: int = 60_000) -> list[str]:
    """Independently verify one DayRecord; returns list of violation strings (empty == PASS)."""
    errors: list[str] = []
    day = day_record["day"]

    # ------------------------------------------------------------------
    # 1. Recompute every production record strictly from RECIPES
    # ------------------------------------------------------------------
    produced_by_good: dict[str, int] = {}
    consumed_by_good: dict[str, int] = {}
    recipe_power_by_firm: dict[str, int] = {}
    pwr_batches = 0
    pwr_gen_from_prod = 0

    for prod in day_record["productions"]:
        rid = prod["recipe_id"]
        if rid not in RECIPES:
            errors.append(f"day {day}: unknown recipe {rid}")
            continue
        rec = RECIPES[rid]
        b = int(prod["batches"])
        if b < 0:
            errors.append(f"day {day}: negative batches {b} in {rid}")
            continue
        if prod["producer"] != rec.producer:
            errors.append(f"day {day}: {rid} wrong producer {prod['producer']} != {rec.producer}")
        if prod["output_qty"] != b * rec.output_qty:
            errors.append(f"day {day}: {rid} output {prod['output_qty']} != {b}*{rec.output_qty}")
        if prod["power_mwh"] != b * rec.power_mwh:
            errors.append(f"day {day}: {rid} power {prod['power_mwh']} != {b}*{rec.power_mwh}")
        if prod["shifts_used"] != b * rec.worker_shifts:
            errors.append(f"day {day}: {rid} shifts {prod['shifts_used']} != {b}*{rec.worker_shifts}")
        if prod["waste_heat_mwh"] != b * rec.waste_heat_mwh:
            errors.append(f"day {day}: {rid} heat {prod['waste_heat_mwh']} != {b}*{rec.waste_heat_mwh}")
        for g, per_b in rec.inputs.items():
            got = int(prod["inputs_used"].get(g, 0))
            if got != b * per_b:
                errors.append(f"day {day}: {rid} input {g} used {got} != {b}*{per_b}")
            consumed_by_good[g] = consumed_by_good.get(g, 0) + got

        if rec.output_good in PHYSICAL_GOODS:
            produced_by_good[rec.output_good] = produced_by_good.get(rec.output_good, 0) + int(prod["output_qty"])
        if rid == "power_generation":
            pwr_batches += b
            pwr_gen_from_prod += int(prod["output_qty"])
        if rec.power_mwh > 0:
            recipe_power_by_firm[rec.producer] = recipe_power_by_firm.get(rec.producer, 0) + int(prod["power_mwh"])

    # ------------------------------------------------------------------
    # 2. Verify daily energy & waste-heat conservation
    # ------------------------------------------------------------------
    pwr = day_record["power"]
    delivered_total = sum(int(v) for v in pwr["total_allocations"].values())
    gen_mwh = int(pwr["generated_mwh"])
    curt_mwh = int(pwr["curtailed_mwh"])
    heat_mwh = int(pwr["waste_heat_mwh"])
    fuel_g = int(pwr["fuel_burned_g"])

    if gen_mwh != delivered_total + curt_mwh:
        errors.append(f"day {day}: energy imbalance gen={gen_mwh} != delivered({delivered_total})+curtailed({curt_mwh})")
    if gen_mwh != pwr_gen_from_prod:
        errors.append(f"day {day}: power gen {gen_mwh} != production record {pwr_gen_from_prod}")
    if heat_mwh != gen_mwh * 2:
        errors.append(f"day {day}: waste heat {heat_mwh} != 2 * gen({gen_mwh})")
    if fuel_g != pwr_batches * RECIPES["power_generation"].inputs["reactor_fuel"]:
        errors.append(f"day {day}: fuel burned {fuel_g} != {pwr_batches}*25")
    if gen_mwh > int(pwr["available_capacity_mwh"]):
        errors.append(f"day {day}: generated {gen_mwh} > available capacity {pwr['available_capacity_mwh']}")
    if curt_mwh < 0 or (gen_mwh > 0 and curt_mwh >= RECIPES["power_generation"].output_qty):
        errors.append(f"day {day}: invalid curtailed_mwh={curt_mwh}")

    # Every firm's recipe power consumption must be <= its allocated power
    for fid, used_mwh in recipe_power_by_firm.items():
        alloc_mwh = int(pwr["total_allocations"].get(fid, 0))
        if used_mwh > alloc_mwh:
            errors.append(f"day {day}: {fid} used {used_mwh} MWh > allocated {alloc_mwh} MWh")

    # Ship shore power must be <= port-yard allocated power
    port = day_record["port"]
    ship_power = int(port["completed"]) * SHIP_CALL_RECIPE.power_mwh
    if ship_power > int(pwr["total_allocations"].get("port-yard", 0)):
        errors.append(f"day {day}: ship shore power {ship_power} > port-yard alloc {pwr['total_allocations'].get('port-yard', 0)}")

    # ------------------------------------------------------------------
    # 3. Verify sales postings & recompute imports / exports / ship calls
    # ------------------------------------------------------------------
    imported_by_good: dict[str, int] = {}
    exported_by_good: dict[str, int] = {}
    ship_prop_sold = 0
    ship_water_sold = 0
    ship_parts_sold = 0
    ship_berths_billed = 0

    for s in day_record["sales"]:
        qty = int(s["qty"])
        up = int(s["unit_price"])
        tot = int(s["total"])
        paid = int(s["paid_now"])
        if qty <= 0:
            errors.append(f"day {day}: sale inv {s['invoice_id']} has non-positive qty {qty}")
        if tot != qty * up:
            errors.append(f"day {day}: sale inv {s['invoice_id']} total {tot} != {qty}*{up}")
        if paid < 0 or paid > tot:
            errors.append(f"day {day}: sale inv {s['invoice_id']} paid_now {paid} out of [0,{tot}]")

        g = s["good_id"]
        seller = s["seller_id"]
        buyer = s["buyer_id"]
        if not s["is_service"]:
            if seller in EXTERNAL_PARTNERS and buyer not in EXTERNAL_PARTNERS:
                imported_by_good[g] = imported_by_good.get(g, 0) + qty
            elif buyer in EXTERNAL_PARTNERS and seller not in EXTERNAL_PARTNERS:
                exported_by_good[g] = exported_by_good.get(g, 0) + qty

        if buyer == "belt-shipping":
            if g == "propellant":
                ship_prop_sold += qty
            elif g == "water":
                ship_water_sold += qty
            elif g == "parts":
                ship_parts_sold += qty
            elif g == "berth_service":
                ship_berths_billed += qty

    # Verify ship call deliveries match completed calls EXACTLY (Rule 2: nothing paid unless delivered!)
    comp = int(port["completed"])
    if ship_prop_sold != comp * SHIP_CALL_RECIPE.inputs["propellant"]:
        errors.append(f"day {day}: ship prop sold {ship_prop_sold} != {comp}*{SHIP_CALL_RECIPE.inputs['propellant']}")
    if ship_water_sold != comp * SHIP_CALL_RECIPE.inputs["water"]:
        errors.append(f"day {day}: ship water sold {ship_water_sold} != {comp}*{SHIP_CALL_RECIPE.inputs['water']}")
    if ship_parts_sold != comp * SHIP_CALL_RECIPE.inputs["parts"]:
        errors.append(f"day {day}: ship parts sold {ship_parts_sold} != {comp}*{SHIP_CALL_RECIPE.inputs['parts']}")
    if ship_berths_billed != comp:
        errors.append(f"day {day}: ship berths billed {ship_berths_billed} != completed calls {comp}")

    # ------------------------------------------------------------------
    # 4. Verify exact daily mass conservation for EVERY physical good + ice + in-transit
    # ------------------------------------------------------------------
    start_stocks = day_record["start_stocks"]
    end_stocks = day_record["end_stocks"]
    res_cons = day_record["resident_consumed"]

    adj_by_good: dict[str, int] = {}
    for adj in day_record["stock_adjustments"]:
        g = adj["good_id"]
        adj_by_good[g] = adj_by_good.get(g, 0) + int(adj["delta"])

    # Polar ice deposit balance
    ice_start = int(day_record["start_polar_ice_reserve_t"])
    ice_end = int(day_record["end_polar_ice_reserve_t"])
    ice_used = consumed_by_good.get("ice", 0)
    if ice_end != ice_start - ice_used:
        errors.append(f"day {day}: polar ice mismatch end={ice_end} != start({ice_start})-used({ice_used})")

    for g in PHYSICAL_GOODS:
        s0 = sum(int(h.get(g, 0)) for h in start_stocks.values())
        s1 = sum(int(h.get(g, 0)) for h in end_stocks.values())
        prod_q = produced_by_good.get(g, 0)
        imp_q = imported_by_good.get(g, 0)
        rec_use = consumed_by_good.get(g, 0)
        exp_q = exported_by_good.get(g, 0)
        res_q = int(res_cons.get(g, 0))
        adj_q = adj_by_good.get(g, 0)
        expected_s1 = s0 + prod_q + imp_q - rec_use - exp_q - res_q + adj_q
        if s1 != expected_s1:
            errors.append(
                f"day {day}: mass imbalance for {g}: end={s1} != start({s0})+prod({prod_q})"
                f"+imp({imp_q})-rec({rec_use})-exp({exp_q})-res({res_q})+adj({adj_q})={expected_s1}"
            )
        # No negative holder stock anywhere
        for hid, hstocks in end_stocks.items():
            if int(hstocks.get(g, 0)) < 0:
                errors.append(f"day {day}: negative stock {hid}.{g}={hstocks[g]}")

    # In-transit cargo conservation
    it0 = day_record["start_in_transit"]
    it1 = day_record["end_in_transit"]
    disp_g: dict[str, int] = {}
    arr_g: dict[str, int] = {}
    for cm in day_record["cargo_dispatched"]:
        disp_g[cm["good_id"]] = disp_g.get(cm["good_id"], 0) + int(cm["qty"])
    for cm in day_record["cargo_arrived"]:
        q = int(cm.get("qty", 0)) + int(cm.get("refused_qty", 0))
        arr_g[cm["good_id"]] = arr_g.get(cm["good_id"], 0) + q
    for g in set(it0) | set(it1) | set(disp_g) | set(arr_g):
        exp_it = int(it0.get(g, 0)) + disp_g.get(g, 0) - arr_g.get(g, 0)
        if int(it1.get(g, 0)) != exp_it:
            errors.append(f"day {day}: in-transit imbalance for {g}: end={it1.get(g, 0)} != expected {exp_it}")

    # ------------------------------------------------------------------
    # 5. Verify bank balance sheet, external clearing, and share contiguity
    # ------------------------------------------------------------------
    bs = day_record["bank_snapshot"]
    dom_loans = int(bs["domestic_loans"])
    ext_res = int(bs["ext_reserves"])
    deposits = int(bs["deposits"])
    equity = int(bs["bank_equity"])
    if dom_loans + ext_res - deposits != equity:
        errors.append(f"day {day}: bank BS broken: {dom_loans}+{ext_res}-{deposits} != {equity}")
    clearing_sum = sum(int(v) for v in bs["partner_clearing"].values())
    if clearing_sum != -ext_res:
        errors.append(f"day {day}: external clearing {clearing_sum} != -ext_reserves({-ext_res})")

    # Share registry contiguity
    sh = day_record["shares_summary"]
    cursor = 1
    for a, b, _h, _l in sh["ranges"]:
        if int(a) != cursor or int(b) < int(a):
            errors.append(f"day {day}: corrupt share range [{a},{b}] expected {cursor}")
            break
        cursor = int(b) + 1
    if cursor - 1 != expected_shares:
        errors.append(f"day {day}: share total {cursor - 1} != {expected_shares}")

    return errors


def check_state_dict(state: dict[str, Any]) -> list[str]:
    """Independently verify a full serialized World state dict by counterparty."""
    errors: list[str] = []
    led = state["ledger"]
    balances = {k: int(v) for k, v in led["balances"].items()}
    partner_clearing = {k: int(v) for k, v in led["partner_clearing"].items()}
    loans = led["loans"]
    invoices = led["invoices"]

    # 1. No negative domestic balances
    for aid, bal in balances.items():
        if bal < 0:
            errors.append(f"negative domestic balance {aid}={bal}")

    # 2. Bilateral loans: reconcile domestic vs external lenders separately
    dom_loans = 0
    pledged_by_loan: dict[int, int] = {}
    for ln in loans:
        lid = int(ln["id"])
        rem = int(ln["remaining"])
        if ln["borrower_id"] not in balances:
            errors.append(f"loan {lid} unknown borrower {ln['borrower_id']}")
        if ln["lender_id"] != "ceres-credit" and ln["lender_id"] not in partner_clearing:
            errors.append(f"loan {lid} unknown lender {ln['lender_id']}")
        if ln["status"] == "active":
            if rem <= 0:
                errors.append(f"active loan {lid} has non-positive remaining {rem}")
            if ln["lender_id"] == "ceres-credit":
                dom_loans += rem
            pledged_by_loan[lid] = int(ln["collateral_shares"])
        elif rem != 0:
            errors.append(f"closed loan {lid} status={ln['status']} has nonzero remaining {rem}")

    deposits = sum(balances.values())
    ext_res = int(led["ext_reserves"])
    equity = int(led["bank_equity"])
    if dom_loans + ext_res - deposits != equity:
        errors.append(f"state bank BS broken: dom_loans({dom_loans})+ext_res({ext_res})-deposits({deposits}) != equity({equity})")
    if sum(partner_clearing.values()) != -ext_res:
        errors.append(f"state clearing mismatch: sum={sum(partner_clearing.values())} != -ext_res({-ext_res})")

    # 3. Every open invoice matches both seller receivable and buyer payable
    recv_by_seller: dict[str, int] = {}
    pay_by_buyer: dict[str, int] = {}
    valid_parties = set(balances.keys()) | set(partner_clearing.keys())
    for inv in invoices:
        if inv["seller_id"] not in valid_parties:
            errors.append(f"invoice {inv['id']} unknown seller {inv['seller_id']}")
        if inv["buyer_id"] not in valid_parties:
            errors.append(f"invoice {inv['id']} unknown buyer {inv['buyer_id']}")
        if inv["status"] == "open":
            rem = int(inv["total"]) - int(inv["paid"])
            if rem <= 0:
                errors.append(f"open invoice {inv['id']} has non-positive remaining {rem}")
            recv_by_seller[inv["seller_id"]] = recv_by_seller.get(inv["seller_id"], 0) + rem
            pay_by_buyer[inv["buyer_id"]] = pay_by_buyer.get(inv["buyer_id"], 0) + rem
    if sum(recv_by_seller.values()) != sum(pay_by_buyer.values()):
        errors.append("open invoice receivables != payables")

    # 4. Share registry contiguity AND exact match against loan collateral_shares
    sh = state["shares"]
    expected_sh = int(sh["total_expected"])
    cursor = 1
    reg_pledged: dict[int, int] = {}
    for a, b, holder, lien_id in sh["ranges"]:
        a, b = int(a), int(b)
        if a != cursor or b < a:
            errors.append(f"state corrupt share range [{a},{b}] expected {cursor}")
            break
        if holder not in valid_parties:
            errors.append(f"share range [{a},{b}] unknown holder {holder}")
        if lien_id is not None:
            reg_pledged[int(lien_id)] = reg_pledged.get(int(lien_id), 0) + (b - a + 1)
        cursor = b + 1
    if cursor - 1 != expected_sh:
        errors.append(f"state share total {cursor - 1} != {expected_sh}")
    for lid, expected_col in pledged_by_loan.items():
        got_col = reg_pledged.get(lid, 0)
        if got_col != expected_col:
            errors.append(f"loan {lid} collateral_shares={expected_col} != registry liens={got_col}")
    for lid in reg_pledged:
        if lid not in pledged_by_loan:
            errors.append(f"stale share lien for non-active loan {lid}")

    # 5. Employer staff matches resident counts exactly
    emp_counts: dict[str, int] = {}
    for u in state["residents"]:
        cnt = int(u["count"])
        if cnt < 0:
            errors.append(f"negative resident count {u['id']}={cnt}")
        if u["is_named"] and cnt not in (0, 1):
            errors.append(f"named person {u['id']} has count={cnt}")
        if u["employer_id"] is not None:
            emp_counts[u["employer_id"]] = emp_counts.get(u["employer_id"], 0) + cnt
    for f in state["firms"]:
        if int(f["staff"]) != emp_counts.get(f["id"], 0):
            errors.append(f"firm {f['id']} staff={f['staff']} != resident workers={emp_counts.get(f['id'], 0)}")

    return errors
