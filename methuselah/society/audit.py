"""Pre-run one-year paper balance audit computed strictly from calibration.json.

Usage:
    python3 -m methuselah.society audit [--calibration PATH]

Checks every sector BEFORE a world starts (no simulation ticks):
1. Jobs vs workers
2. Each firm's ordinary-year income vs costs (and gap)
3. Each household group's income vs spending (and gap)
4. Council's budget (and gap)
5. Each bank's income vs expected losses (and gap + post-loss CAR)
6. Each trading partner's trade balance (and gap)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .calibration import load_calibration


def _v(cal: dict[str, Any], sec: str, key: str) -> Any:
    return cal[sec][key]["value"]


def _sv(cal: dict[str, Any], sec: str, name: str, key: str) -> Any:
    return cal[sec][name][key]["value"]


def run_paper_audit(calibration_path: str | Path | None = None) -> dict[str, Any]:
    """Compute one ordinary year on paper strictly from calibration data."""
    cal = load_calibration(calibration_path)
    pop = int(_v(cal, "macro", "total_population"))
    shares = int(_v(cal, "macro", "total_founding_shares"))
    sc = pop / 500.0
    pop_ratio = pop / 1_500_000.0
    work_days_yr = 365 * 6 / 7  # ~312.86 shifts/year
    dep_yrs = int(_v(cal, "macro", "depreciation_years"))
    tax_inc = int(_v(cal, "macro", "tax_rate_income_bps")) / 10000.0
    tax_prof = int(_v(cal, "macro", "tax_rate_profit_bps")) / 10000.0
    apr_loan = int(_v(cal, "banking", "apr_loan_bps")) / 10000.0
    apr_dep = int(_v(cal, "banking", "apr_deposit_bps")) / 10000.0
    eu_line_share = int(_v(cal, "banking", "europe_credit_line_share_bps")) / 1000.0
    eu_line_apr = int(_v(cal, "banking", "europe_credit_line_apr_bps")) / 10000.0
    exp_def_rate = float(_v(cal, "banking", "expected_annual_default_rate"))
    dock_exp_t = int(_v(cal, "macro", "dock_export_tariff"))

    gp = {k: int(v["base_price"]["value"]) for k, v in cal["goods"].items()}
    gi = {k: int(v["import_price"]["value"]) for k, v in cal["goods"].items()}
    gu = {k: int(v["used_daily_15m"]["value"]) * pop_ratio for k, v in cal["goods"].items()}
    gdock = {k: int(v["dock_import_tariff"]["value"]) for k, v in cal["goods"].items()}

    # 1. Jobs vs workers
    tw = {k: int(v["value"]) for k, v in cal["trade_weights"].items()}
    emp_cal = cal["employers"]
    jobs_by_firm = {k: int(v["target_per_500"]["value"] * sc) for k, v in emp_cal.items()}
    total_jobs = sum(jobs_by_firm.values())
    unemp_target = int(pop * tw["unemployed"] / 100)
    workforce = pop
    labor_gap = total_jobs - (workforce - unemp_target)

    # Opening cash & debt totals
    total_firm_debt = sum(int(v["debt_15m"]["value"] * pop_ratio) for v in emp_cal.values())
    # Weighted mean rent from ring weights
    rw = {k: int(v["value"]) for k, v in cal["ring_weights"].items()}
    rr = {k: int(v["value"]) for k, v in cal["rents_by_ring"].items()}
    avg_rent_day = sum(rw[r] * rr[r] for r in rw) / 100.0
    deck_pop = pop * rw["company-decks"] / 100.0
    non_deck_pop = pop - deck_pop

    # Trade & production volumes (ordinary year 1 with Water Agreement active)
    wc_quota = int(_v(cal, "macro", "water_contract_quota_yearly")) * pop_ratio
    wc_price = int(_v(cal, "macro", "water_contract_price"))
    am_spot_w = int(_sv(cal, "partners", "america", "demand_water_daily")) * pop_ratio * 365
    be_spot_w = int(_sv(cal, "partners", "belt", "demand_water_daily")) * pop_ratio * 365
    ma_spot_pr = int(_sv(cal, "partners", "mars", "demand_propellant_daily")) * pop_ratio * 365

    tot_w_exp_t = wc_quota + am_spot_w + be_spot_w
    tot_pr_exp_t = ma_spot_pr
    tot_w_exp_rev = wc_quota * wc_price + (am_spot_w + be_spot_w) * gp["water"]
    tot_pr_exp_rev = tot_pr_exp_t * gp["propellant"]

    hh_power_units = pop * float(_v(cal, "consumption", "power_units_per_person_day")) * 365
    hh_water_units = pop * float(_v(cal, "consumption", "water_units_per_person_day")) * 365
    hh_food_meals = pop * float(_v(cal, "consumption", "food_meals_per_person_day")) * 365
    hh_med_doses = pop * float(_v(cal, "consumption", "medicine_doses_per_person_month")) * 12
    # Approximate patients on long-life drug: 60k shareholders + ~10% wealthy/old non-shareholders
    drug_patients = shares + int(pop * 0.08)
    hh_drug_doses = drug_patients * float(_v(cal, "consumption", "drugs_doses_per_patient_month")) * 12

    air_parts_yr = int(_v(cal, "consumption", "air_parts_per_500_day")) * sc * 365
    air_power_yr = int(_v(cal, "consumption", "air_power_per_500_day")) * sc * 365
    upkeep_parts_occ = int(_v(cal, "consumption", "parts_upkeep_occator")) * pop_ratio * 365
    upkeep_parts_pw = int(_v(cal, "consumption", "parts_upkeep_power")) * pop_ratio * 365
    upkeep_parts_rh = int(_v(cal, "consumption", "parts_upkeep_ring_housing")) * pop_ratio * 365
    upkeep_parts_dh = int(_v(cal, "consumption", "parts_upkeep_deck_housing")) * pop_ratio * 365
    tot_parts_yr = air_parts_yr + upkeep_parts_occ + upkeep_parts_pw + upkeep_parts_rh + upkeep_parts_dh
    parts_local_sh = float(_v(cal, "productivity", "parts_local_share"))
    parts_made_yr = tot_parts_yr * parts_local_sh
    parts_imp_yr = tot_parts_yr * (1.0 - parts_local_sh)
    parts_imp_belt = parts_imp_yr * (0.40 / 0.70)
    parts_imp_eur = parts_imp_yr * (0.30 / 0.70)

    chips_yr = int(_v(cal, "consumption", "chips_daily_at_15m")) * pop_ratio * 365
    robots_yr = int(_v(cal, "consumption", "robots_daily_at_15m")) * pop_ratio * 365
    food_imp_yr = hh_food_meals * 0.35
    food_local_yr = hh_food_meals * 0.65
    plastics_imp_yr = gu["plastics"] * 365
    metals_imp_yr = parts_made_yr * float(_v(cal, "productivity", "parts_metal_per_part"))

    # Ind. power bill
    occ_pw_yr = (tot_w_exp_t + hh_water_units + tot_pr_exp_t) * 0.5 * gp["power"]
    # Dock handling revenue
    dock_rev_yr = (
        (tot_w_exp_t + tot_pr_exp_t) * dock_exp_t
        + food_imp_yr * gdock["food"]
        + (plastics_imp_yr + metals_imp_yr + parts_imp_yr) * gdock["parts"]
        + (chips_yr + robots_yr + hh_drug_doses) * gdock["chips"]
        + hh_med_doses * gdock["medicine"]
    )
    tot_oh_yr = sum(jobs_by_firm[k] * int(v["oh_per_staff_day"]["value"]) * 365 for k, v in emp_cal.items())
    port_oh_rev = tot_oh_yr - jobs_by_firm["port-office"] * int(emp_cal["port-office"]["oh_per_staff_day"]["value"]) * 365

    def _base_cost(fid: str) -> tuple[float, float, float, float]:
        cfg = emp_cal[fid]
        st = jobs_by_firm[fid]
        w = int(cfg["wage"]["value"])
        oh = st * int(cfg["oh_per_staff_day"]["value"]) * 365
        k = st * int(cfg["k_per_staff"]["value"])
        pay = st * w * work_days_yr
        dep = k / dep_yrs
        intr = int(cfg["debt_15m"]["value"]) * pop_ratio * apr_loan
        return pay, oh, dep, intr

    # 2. Firm P&L (ordinary year)
    firms: list[dict[str, Any]] = []
    # Income estimates strictly from prices × ordinary-year volumes
    firm_revs = {
        "occator-refinery": tot_w_exp_rev + tot_pr_exp_rev + hh_water_units * (gp["water"] // 4),
        "ceres-power": occ_pw_yr + air_power_yr * gp["power"] + hh_power_units * (gp["power"] // 2),
        "ceres-vats": hh_food_meals * gp["food"],
        "ishaan-air-plant": jobs_by_firm["ishaan-air-plant"] * int(emp_cal["ishaan-air-plant"]["wage"]["value"]) * work_days_yr
                            + jobs_by_firm["ishaan-air-plant"] * int(emp_cal["ishaan-air-plant"]["oh_per_staff_day"]["value"]) * 365,
        "repair-yard": tot_parts_yr * gp["parts"] + chips_yr * gp["chips"] + robots_yr * gp["robots"],
        "port-office": port_oh_rev,
        "hiring-hall": dock_rev_yr,
        "clinic-spinning-ward": hh_drug_doses * gp["drugs"] + hh_med_doses * gp["medicine"] + pop * 120,  # ~clinic fees/private visits
        "ring-housing": sum(rw[r] * rr[r] for r in ("inner", "middle", "outer")) / 100.0 * pop * 365,
        "ceres-council": 0.0,  # summarized separately in Council budget
    }
    firm_extra_costs = {
        "occator-refinery": occ_pw_yr + (tot_w_exp_t + tot_pr_exp_t) * dock_exp_t + upkeep_parts_occ * gp["parts"],
        "ceres-power": upkeep_parts_pw * gp["parts"],
        "ceres-vats": food_imp_yr * (gi["food"] + gdock["food"]) + plastics_imp_yr * (gi["plastics"] + gdock["plastics"]),
        "ishaan-air-plant": 0.0,  # Council pays parts & power directly
        "repair-yard": (
            parts_imp_belt * gi["parts"] + parts_imp_eur * 34 + parts_imp_yr * gdock["parts"]
            + metals_imp_yr * (gi["metals"] + gdock["metals"])
            + chips_yr * (gi["chips"] + gdock["chips"])
            + robots_yr * (gi["robots"] + gdock["robots"])
        ),
        "port-office": 0.0,
        "hiring-hall": 0.0,
        "clinic-spinning-ward": hh_drug_doses * (gi["drugs"] + gdock["drugs"]) + hh_med_doses * (gi["medicine"] + gdock["medicine"]),
        "ring-housing": upkeep_parts_rh * gp["parts"],
        "ceres-council": 0.0,
    }
    corp_tax_total = 0.0
    for fid in emp_cal:
        if fid == "ceres-council":
            continue
        pay, oh, dep, intr = _base_cost(fid)
        ext = firm_extra_costs[fid]
        tot_cost = pay + oh + dep + intr + ext
        rev = firm_revs[fid]
        gap = rev - tot_cost
        if gap > 0 and fid not in ("ishaan-air-plant",):
            corp_tax_total += gap * tax_prof
        firms.append({
            "id": fid,
            "staff": jobs_by_firm[fid],
            "income": round(rev),
            "payroll": round(pay),
            "other_cost": round(oh + dep + intr + ext),
            "total_cost": round(tot_cost),
            "gap": round(gap),
        })

    # Deck housing (rentier, ~0 staff)
    dh_rev = deck_pop * rr["company-decks"] * 365
    dh_cost = upkeep_parts_dh * gp["parts"] + 4 * 36 * work_days_yr
    firms.append({
        "id": "deck-housing",
        "staff": 4,
        "income": round(dh_rev),
        "payroll": round(4 * 36 * work_days_yr),
        "other_cost": round(upkeep_parts_dh * gp["parts"]),
        "total_cost": round(dh_cost),
        "gap": round(dh_rev - dh_cost),
    })

    # 3. Household groups (ordinary year per person)
    avg_emp_wage = sum(
        jobs_by_firm[fid] * int(emp_cal[fid]["wage"]["value"])
        for fid in emp_cal
    ) / max(1, total_jobs)
    total_payroll = sum(jobs_by_firm[fid] * int(emp_cal[fid]["wage"]["value"]) * work_days_yr for fid in emp_cal)
    income_tax_total = total_payroll * tax_inc
    # Average household debt ~600/ns, ~5000/sh
    ns_pop = pop - shares
    ns_work_inc = avg_emp_wage * work_days_yr
    ns_work_spend = (
        ns_work_inc * tax_inc
        + rr["company-decks"] * 365
        + 2 * gp["food"] * 365
        + (gp["power"] // 2 + gp["water"] // 4) / 3.0 * 365
        + gp["medicine"] / 3.0 * 12
        + 600 * apr_loan
    )
    ns_unemp_spend = rr["company-decks"] * 365 + 2 * gp["food"] * 365 + gp["medicine"] / 3.0 * 12
    # Approximate shareholder dividends from positive firm profits (~55% to families net of tax)
    pos_after_tax = sum(max(0, f["gap"]) * (1.0 - tax_prof) for f in firms if f["id"] != "ishaan-air-plant")
    fam_div_total = pos_after_tax * 0.56
    sh_inc_pc = avg_emp_wage * work_days_yr + fam_div_total / max(1, shares)
    sh_spend_pc = (
        avg_emp_wage * work_days_yr * tax_inc
        + rr["outer"] * 365
        + 2 * gp["food"] * 365
        + (gp["power"] // 2 + gp["water"] // 4) / 3.0 * 365
        + gp["medicine"] / 3.0 * 12
        + float(_v(cal, "consumption", "drugs_doses_per_patient_month")) * 12 * gp["drugs"]
        + 5000 * apr_loan
    )
    households = [
        {"group": "non-shareholder employed", "count": total_jobs - shares, "income_pc": round(ns_work_inc), "spend_pc": round(ns_work_spend), "gap_pc": round(ns_work_inc - ns_work_spend)},
        {"group": "non-shareholder unemployed", "count": unemp_target, "income_pc": 0, "spend_pc": round(ns_unemp_spend), "gap_pc": round(-ns_unemp_spend)},
        {"group": "founding shareholder", "count": shares, "income_pc": round(sh_inc_pc), "spend_pc": round(sh_spend_pc), "gap_pc": round(sh_inc_pc - sh_spend_pc)},
    ]

    # 4. Council budget
    c_pay, c_oh, _c_dep, c_intr = _base_cost("ceres-council")
    air_pay, air_oh, _a_dep, _a_intr = _base_cost("ishaan-air-plant")
    council_div = pos_after_tax * 0.14
    council_inc = income_tax_total + corp_tax_total + council_div
    council_exp = c_pay + c_oh + c_intr + air_pay + air_oh + air_parts_yr * gp["parts"] + air_power_yr * gp["power"]
    council = {
        "income": round(council_inc),
        "income_tax": round(income_tax_total),
        "corp_tax": round(corp_tax_total),
        "dividends": round(council_div),
        "expenses": round(council_exp),
        "council_ops": round(c_pay + c_oh + c_intr),
        "air_plant_total": round(air_pay + air_oh + air_parts_yr * gp["parts"] + air_power_yr * gp["power"]),
        "gap": round(council_inc - council_exp),
    }

    # 5. Banks (70/30 split of total domestic loans & deposits)
    tot_hh_debt = ns_pop * 600 + shares * 5000
    tot_loans = total_firm_debt + tot_hh_debt
    tot_hh_dep = ns_pop * 1100 + shares * 17000
    tot_firm_cash = sum(int(v["cash_15m"]["value"] * pop_ratio) for v in emp_cal.values())
    tot_deps = tot_hh_dep + tot_firm_cash
    banks = []
    for bid, share, eu_mult, k_bps, r_bps in (
        ("ceres-credit", 0.70, 0.0, int(_v(cal, "banking", "bank_k_ceres_credit_bps")), int(_v(cal, "banking", "rext_share_ceres_credit_bps"))),
        ("usna-finance", 0.30, eu_line_share, int(_v(cal, "banking", "bank_k_usna_bps")), int(_v(cal, "banking", "rext_share_usna_bps"))),
    ):
        loans_b = tot_loans * share
        deps_b = tot_deps * share
        eu_line = loans_b * eu_mult
        k_b = deps_b * k_bps / 1000.0
        rext_b = deps_b * r_bps / 1000.0 + eu_line
        eq_b = k_b + loans_b + rext_b - deps_b - eu_line
        inc_b = loans_b * apr_loan
        dep_cost = deps_b * apr_dep
        eu_cost = eu_line * eu_line_apr
        exp_loss = loans_b * exp_def_rate
        net_b = inc_b - dep_cost - eu_cost - exp_loss
        post_car = (eq_b + net_b) / max(1.0, loans_b)
        banks.append({
            "id": bid,
            "loans": round(loans_b),
            "deposits": round(deps_b),
            "equity": round(eq_b),
            "income": round(inc_b),
            "dep_and_eu_cost": round(dep_cost + eu_cost),
            "expected_loss": round(exp_loss),
            "gap": round(net_b),
            "post_loss_car": round(post_car, 4),
        })

    # 6. Trading partners (partner's net clearing balance change = Ceres pays partner - partner pays Ceres)
    tri_ma = int(_sv(cal, "partners", "mars", "earth_trade_daily")) * pop_ratio * 365
    tri_be = int(_sv(cal, "partners", "belt", "earth_trade_daily")) * pop_ratio * 365
    am_div = pos_after_tax * 0.257
    am_eu_line_int = (tot_loans * 0.30 * eu_line_share) * eu_line_apr
    partners = [
        {"id": "america", "from_ceres": round(chips_yr * gi["chips"] + hh_drug_doses * gi["drugs"] + am_div), "to_ceres": round(wc_quota * wc_price + am_spot_w * gp["water"]), "tri_net": round(-tri_ma), "gap": round(chips_yr * gi["chips"] + hh_drug_doses * gi["drugs"] + am_div - (wc_quota * wc_price + am_spot_w * gp["water"]) - tri_ma)},
        {"id": "europe", "from_ceres": round(hh_med_doses * gi["medicine"] + parts_imp_eur * 34 + am_eu_line_int), "to_ceres": 0, "tri_net": 0, "gap": round(hh_med_doses * gi["medicine"] + parts_imp_eur * 34 + am_eu_line_int)},
        {"id": "earth_rest", "from_ceres": round(robots_yr * gi["robots"]), "to_ceres": 0, "tri_net": round(-tri_be), "gap": round(robots_yr * gi["robots"] - tri_be)},
        {"id": "mars", "from_ceres": round(food_imp_yr * gi["food"] + plastics_imp_yr * gi["plastics"]), "to_ceres": round(tot_pr_exp_rev), "tri_net": round(tri_ma), "gap": round(food_imp_yr * gi["food"] + plastics_imp_yr * gi["plastics"] - tot_pr_exp_rev + tri_ma)},
        {"id": "belt", "from_ceres": round(metals_imp_yr * gi["metals"] + parts_imp_belt * gi["parts"]), "to_ceres": round(be_spot_w * gp["water"]), "tri_net": round(tri_be), "gap": round(metals_imp_yr * gi["metals"] + parts_imp_belt * gi["parts"] - be_spot_w * gp["water"] + tri_be)},
    ]

    return {
        "population": pop,
        "jobs": total_jobs,
        "unemployed_target": unemp_target,
        "labor_gap": labor_gap,
        "firms": firms,
        "households": households,
        "council": council,
        "banks": banks,
        "partners": partners,
    }


def format_audit(res: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"=== Ceres Ordinary-Year Paper Audit (pop={res['population']:,}) ===")
    lines.append(f"Jobs={res['jobs']:,}  UnempTarget={res['unemployed_target']:,}  LaborGap(jobs - target_employed)={res['labor_gap']:+,}")
    lines.append("\n-- Firms (M scrip/year) --")
    lines.append(f"{'Firm':22s} {'Staff':>8s} {'Income':>9s} {'Payroll':>9s} {'Other':>9s} {'TotCost':>9s} {'Gap':>9s}")
    for f in res["firms"]:
        lines.append(f"{f['id']:22s} {f['staff']:>8,} {f['income']/1e6:>9.1f} {f['payroll']/1e6:>9.1f} {f['other_cost']/1e6:>9.1f} {f['total_cost']/1e6:>9.1f} {f['gap']/1e6:>+9.1f}")
    lines.append("\n-- Households (scrip/person/year) --")
    lines.append(f"{'Group':28s} {'Count':>9s} {'Income':>8s} {'Spend':>8s} {'Gap':>8s}")
    for h in res["households"]:
        lines.append(f"{h['group']:28s} {h['count']:>9,} {h['income_pc']:>8,} {h['spend_pc']:>8,} {h['gap_pc']:>+8,}")
    c = res["council"]
    lines.append("\n-- Council Budget (M scrip/year) --")
    lines.append(f"Income={c['income']/1e6:.1f} (inc_tax={c['income_tax']/1e6:.1f}, corp_tax={c['corp_tax']/1e6:.1f}, div={c['dividends']/1e6:.1f})  "
                 f"Expenses={c['expenses']/1e6:.1f} (ops={c['council_ops']/1e6:.1f}, air_total={c['air_plant_total']/1e6:.1f})  Gap={c['gap']/1e6:+.1f}")
    lines.append("\n-- Banks (M scrip/year) --")
    lines.append(f"{'Bank':16s} {'Loans':>8s} {'Equity':>8s} {'Income':>8s} {'Dep+EU':>8s} {'ExpLoss':>8s} {'Gap':>8s} {'PostCAR':>8s}")
    for b in res["banks"]:
        lines.append(f"{b['id']:16s} {b['loans']/1e6:>8.1f} {b['equity']/1e6:>8.1f} {b['income']/1e6:>8.1f} {b['dep_and_eu_cost']/1e6:>8.1f} {b['expected_loss']/1e6:>8.1f} {b['gap']/1e6:>+8.1f} {b['post_loss_car']*100:>7.2f}%")
    lines.append("\n-- Partners (M scrip/year, + means partner gains clearing claims on Ceres) --")
    lines.append(f"{'Partner':12s} {'FromCeres':>10s} {'ToCeres':>10s} {'TriNet':>10s} {'Gap':>10s}")
    for p in res["partners"]:
        lines.append(f"{p['id']:12s} {p['from_ceres']/1e6:>10.1f} {p['to_ceres']/1e6:>10.1f} {p['tri_net']/1e6:>+10.1f} {p['gap']/1e6:>+10.1f}")
    return "\n".join(lines) + "\n"
