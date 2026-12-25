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
    if int(cal.get("schema", 1)) >= 2:
        return _run_paper_audit_v2(cal)
    return _run_paper_audit_v1(cal)


def _run_paper_audit_v1(cal: dict[str, Any]) -> dict[str, Any]:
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


def _run_paper_audit_v2(cal: dict[str, Any]) -> dict[str, Any]:
    """Closed whole-circle ordinary-year paper audit + sector payment matrix (schema 2)."""
    pop = int(_v(cal, "macro", "total_population"))
    shares = int(_v(cal, "macro", "total_founding_shares"))
    sc = pop / 500.0
    pop_ratio = pop / 1_500_000.0
    work_days_yr = 365 * 6 / 7
    dep_yrs = int(_v(cal, "macro", "depreciation_years"))
    tax_inc = int(_v(cal, "macro", "tax_rate_income_bps")) / 10000.0
    tax_prof = int(_v(cal, "macro", "tax_rate_profit_bps")) / 10000.0
    apr_loan = int(_v(cal, "banking", "apr_loan_bps")) / 10000.0
    apr_dep = int(_v(cal, "banking", "apr_deposit_bps")) / 10000.0
    eu_line_share = int(_v(cal, "banking", "europe_credit_line_share_bps")) / 1000.0
    eu_line_apr = int(_v(cal, "banking", "europe_credit_line_apr_bps")) / 10000.0
    exp_def_rate = float(_v(cal, "banking", "expected_annual_default_rate"))
    dock_exp_t = int(_v(cal, "macro", "dock_export_tariff"))
    air_tariff = float(_v(cal, "macro", "air_tariff_per_resident_day"))

    gp = {k: int(v["base_price"]["value"]) for k, v in cal["goods"].items()}
    gi = {k: int(v["import_price"]["value"]) for k, v in cal["goods"].items()}
    gu = {k: int(v["used_daily_15m"]["value"]) * pop_ratio for k, v in cal["goods"].items()}
    gdock = {k: int(v["dock_import_tariff"]["value"]) for k, v in cal["goods"].items()}

    # 1. Jobs vs workers (float trade_weights allowed in v2; dependents supported by households)
    tw = {k: float(v["value"]) for k, v in cal["trade_weights"].items()}
    emp_cal = cal["employers"]
    jobs_by_firm = {k: int(round(float(v["target_per_500"]["value"]) * sc)) for k, v in emp_cal.items()}
    total_jobs = sum(jobs_by_firm.values())
    unemp_target = int(round(pop * tw["unemployed"] / 100.0))
    dep_target = int(round(pop * tw.get("dependent", 0.0) / 100.0))
    labor_gap = total_jobs - (pop - unemp_target - dep_target)

    # Opening balance sheet & ring splits
    rw = {k: float(v["value"]) for k, v in cal["ring_weights"].items()}
    rr = {k: int(v["value"]) for k, v in cal["rents_by_ring"].items()}
    deck_pop = pop * rw["company-decks"] / 100.0
    non_deck_pop = pop - deck_pop
    ns_pop = pop - shares
    ns_emp_pop = max(1, total_jobs - shares)

    # Payment ledger: exact directed flows (payer -> payee, annual scrip)
    matrix_sectors = (
        "hh-ns-emp", "hh-ns-unemp", "hh-ns-dep", "hh-sh",
        "firms-util", "firms-ord", "council", "banks",
        "america", "europe", "earth_rest", "mars", "belt",
    )
    flows: dict[tuple[str, str], float] = {}
    firm_rev: dict[str, float] = {k: 0.0 for k in emp_cal}
    firm_rev["deck-housing"] = 0.0
    firm_cost: dict[str, float] = {k: 0.0 for k in emp_cal}
    firm_cost["deck-housing"] = 0.0
    firm_pay: dict[str, float] = {k: 0.0 for k in emp_cal}
    firm_pay["deck-housing"] = 0.0
    firm_dep: dict[str, float] = {k: 0.0 for k in emp_cal}
    firm_dep["deck-housing"] = 0.0
    firm_intr: dict[str, float] = {k: 0.0 for k in emp_cal}
    firm_intr["deck-housing"] = 0.0

    util_firms = {
        "occator-refinery", "ceres-power", "ceres-vats", "ishaan-air-plant",
        "repair-yard", "port-office", "hiring-hall", "clinic-spinning-ward",
        "ring-housing", "deck-housing",
    }

    def _mnode(fid: str) -> str:
        if fid == "ceres-council":
            return "council"
        if fid in util_firms:
            return "firms-util"
        if fid in emp_cal:
            return "firms-ord"
        return fid

    def _pay(payer: str, payee: str, amt: float) -> None:
        if amt <= 0:
            return
        mp, my = _mnode(payer), _mnode(payee)
        flows[(mp, my)] = flows.get((mp, my), 0.0) + amt
        if payer in firm_cost:
            firm_cost[payer] += amt
        if payee in firm_rev:
            firm_rev[payee] += amt

    # Base payroll, depreciation, debt interest, overhead
    total_payroll = 0.0
    tot_hh_pay_sh = 0.0
    tot_hh_pay_ns = 0.0
    avg_emp_wage = sum(jobs_by_firm[fid] * int(emp_cal[fid]["wage"]["value"]) for fid in emp_cal) / max(1, total_jobs)
    for fid, cfg in emp_cal.items():
        st = jobs_by_firm[fid]
        w = int(cfg["wage"]["value"])
        pay = st * w * work_days_yr
        oh = st * int(cfg["oh_per_staff_day"]["value"]) * 365
        k = st * int(cfg["k_per_staff"]["value"])
        dep = k / dep_yrs
        intr = int(cfg["debt_15m"]["value"]) * pop_ratio * apr_loan
        firm_pay[fid] = pay
        firm_dep[fid] = dep
        firm_intr[fid] = intr
        total_payroll += pay
        # Split payroll across shareholders (employed share) vs non-shareholders
        sh_f = (shares * (total_jobs / pop)) / max(1, total_jobs)
        pay_sh = pay * sh_f
        pay_ns = pay - pay_sh
        tot_hh_pay_sh += pay_sh
        tot_hh_pay_ns += pay_ns
        _pay(fid, "hh-sh", pay_sh)
        _pay(fid, "hh-ns-emp", pay_ns)
        # Income tax withheld to council
        _pay("hh-sh", "council", pay_sh * tax_inc)
        _pay("hh-ns-emp", "council", pay_ns * tax_inc)
        # Overhead to port-office (port-office pays council)
        dst_oh = "port-office" if fid != "port-office" else "ceres-council"
        _pay(fid, dst_oh, oh)
        # Loan interest to banks
        _pay(fid, "banks", intr)

    # Trade & goods volumes (ordinary year 1 with ship-derived port economy + Water Agreement)
    from .port import DEFAULT_NON_CALL_EXPORTS_DAILY, DEFAULT_SHIP_CLASSES, PROPELLANT_MWH_PER_TONNE, WATER_MELT_MWH_PER_TONNE
    prop_type = str(cal["macro"].get("propellant_type", {}).get("value", "h2o2"))
    prop_mwh = PROPELLANT_MWH_PER_TONNE.get(prop_type, 6.16)
    pt_scale = float(cal["macro"].get("port_traffic_scale", {}).get("value", 1.0)) * pop_ratio
    wc_quota = int(_v(cal, "macro", "water_contract_quota_yearly")) * pop_ratio
    wc_price = int(_v(cal, "macro", "water_contract_price"))
    am_spot_w = int(_sv(cal, "partners", "america", "demand_water_daily")) * pop_ratio * 365
    be_spot_w = int(_sv(cal, "partners", "belt", "demand_water_daily")) * pop_ratio * 365
    ma_spot_pr = int(_sv(cal, "partners", "mars", "demand_propellant_daily")) * pop_ratio * 365
    er_metals = int(_sv(cal, "partners", "earth_rest", "demand_metals_daily")) * pop_ratio * 365

    tot_w_exp_t = am_spot_w + be_spot_w
    tot_pr_exp_t = ma_spot_pr
    wc_rem = wc_quota
    # Ship-calling fleet fuel, water & bottom-up port services
    for sc_cls in DEFAULT_SHIP_CLASSES:
        n_yr = sc_cls.calls_per_year * pt_scale
        # Propellant
        pr_t = n_yr * sc_cls.prop_t
        tot_pr_exp_t += pr_t
        _pay(sc_cls.owner_partner, "occator-refinery", pr_t * gp["propellant"])
        # Water (American ships draw down treaty quota first, matching engine.py)
        w_t = n_yr * sc_cls.water_t
        tot_w_exp_t += w_t
        if sc_cls.owner_partner == "america" and wc_rem > 0:
            tr_t = min(w_t, wc_rem)
            wc_rem -= tr_t
            _pay("america", "occator-refinery", tr_t * wc_price + (w_t - tr_t) * gp["water"])
        else:
            _pay(sc_cls.owner_partner, "occator-refinery", w_t * gp["water"])
        # Bottom-up service fees
        fees = sc_cls.call_fees(part_price=gp["parts"])
        _pay(sc_cls.owner_partner, "repair-yard", fees["repair"] * n_yr)
        _pay(sc_cls.owner_partner, "hiring-hall", fees["cargo"] * n_yr)
        _pay(sc_cls.owner_partner, "belt-crews", fees["crew"] * n_yr * 0.40)
        _pay(sc_cls.owner_partner, "retail-guild", fees["crew"] * n_yr * 0.35)
        _pay(sc_cls.owner_partner, "commons-guild", fees["crew"] * n_yr * 0.25)
        _pay(sc_cls.owner_partner, "claims-houses", fees["broker"] * n_yr)
        _pay(sc_cls.owner_partner, "port-office", fees["berth"] * n_yr * 0.70)
        _pay(sc_cls.owner_partner, "clinic-spinning-ward", fees["berth"] * n_yr * 0.30)

    # Remaining Water Agreement treaty quota + spot potable water / exports
    if wc_rem > 0:
        tot_w_exp_t += wc_rem
        _pay("america", "occator-refinery", wc_rem * wc_price)
    _pay("america", "occator-refinery", am_spot_w * gp["water"])
    _pay("belt", "occator-refinery", be_spot_w * gp["water"])
    _pay("mars", "occator-refinery", ma_spot_pr * gp["propellant"])
    # Non-call port exports (major drydock refits, Belt crew charters, clearing brokerage)
    for _nid, (payer_id, payee_id, base_d) in DEFAULT_NON_CALL_EXPORTS_DAILY.items():
        _pay(payer_id, payee_id, base_d * pt_scale * 365)

    # Partner-to-partner multilateral clearing (signed: negative reverses payer/payee)
    tri_ma = int(_sv(cal, "partners", "mars", "earth_trade_daily")) * pop_ratio * 365
    tri_be = int(_sv(cal, "partners", "belt", "earth_trade_daily")) * pop_ratio * 365
    if tri_ma >= 0:
        _pay("america", "mars", tri_ma)
    else:
        _pay("mars", "america", -tri_ma * 0.40)
        _pay("mars", "belt", -tri_ma * 0.60)
    if tri_be >= 0:
        _pay("earth_rest", "belt", tri_be)
    else:
        _pay("belt", "earth_rest", -tri_be)

    # Household core consumption split cleanly across (ns-emp, ns-unemp, ns-dep, sh)
    def _hh_split(total: float) -> tuple[float, float, float, float]:
        return (
            total * (ns_emp_pop / pop),
            total * (unemp_target / pop),
            total * (dep_target / pop),
            total * (shares / pop),
        )

    food_pp_yr = float(_v(cal, "consumption", "food_meals_per_person_day")) * 365
    pw_pp_yr = float(_v(cal, "consumption", "power_units_per_person_day")) * 365
    wt_pp_yr = float(_v(cal, "consumption", "water_units_per_person_day")) * 365
    med_pp_yr = float(_v(cal, "consumption", "medicine_doses_per_person_month")) * 12

    hh_food_meals = pop * food_pp_yr
    hh_power_units = pop * pw_pp_yr
    hh_water_units = pop * wt_pp_yr
    hh_med_doses = pop * med_pp_yr
    drug_patients = shares + int(pop * 0.08)
    hh_drug_doses = drug_patients * float(_v(cal, "consumption", "drugs_doses_per_patient_month")) * 12

    for hnode, cnt in (("hh-ns-emp", ns_emp_pop), ("hh-ns-unemp", unemp_target), ("hh-ns-dep", dep_target), ("hh-sh", shares)):
        _pay(hnode, "ceres-vats", cnt * food_pp_yr * gp["food"])
        _pay(hnode, "ceres-power", cnt * pw_pp_yr * gp["power"])
        _pay(hnode, "occator-refinery", cnt * wt_pp_yr * max(1, gp["water"] // 4))
        _pay(hnode, "clinic-spinning-ward", cnt * med_pp_yr * gp["medicine"])
    # Long-life drug paid mostly by shareholders + wealthy/old non-shareholders
    sh_drug_doses = shares * float(_v(cal, "consumption", "drugs_doses_per_patient_month")) * 12
    ns_drug_doses = max(0.0, hh_drug_doses - sh_drug_doses)
    _pay("hh-sh", "clinic-spinning-ward", sh_drug_doses * gp["drugs"])
    _pay("hh-ns-emp", "clinic-spinning-ward", ns_drug_doses * gp["drugs"])

    # Rents (per-resident share of family flats; dependents share housing with working households)
    sh_rent_yr = shares * rr["outer"] * 365
    unemp_rent_yr = unemp_target * rr["company-decks"] * 365
    tot_deck_rent = deck_pop * rr["company-decks"] * 365
    tot_ring_rent = sum(rw[r] * rr[r] for r in ("inner", "middle", "outer")) / 100.0 * pop * 365
    dep_deck_rent = dep_target * (rw["company-decks"] / 100.0) * rr["company-decks"] * 365
    dep_ring_rent = dep_target * sum(rw[r] * rr[r] for r in ("inner", "middle", "outer")) / 100.0 * 365
    _pay("hh-ns-unemp", "deck-housing", unemp_rent_yr)
    _pay("hh-ns-dep", "deck-housing", dep_deck_rent)
    _pay("hh-ns-emp", "deck-housing", max(0.0, tot_deck_rent - unemp_rent_yr - dep_deck_rent))
    _pay("hh-sh", "ring-housing", sh_rent_yr)
    _pay("hh-ns-dep", "ring-housing", dep_ring_rent)
    _pay("hh-ns-emp", "ring-housing", max(0.0, tot_ring_rent - sh_rent_yr - dep_ring_rent))

    # Air & parts & power consumption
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

    # Council pays published per-resident air tariff (NOT air plant payroll!) + parts + power
    _pay("ceres-council", "ishaan-air-plant", pop * air_tariff * 365)
    _pay("ceres-council", "repair-yard", air_parts_yr * gp["parts"])
    _pay("ceres-council", "ceres-power", air_power_yr * gp["power"])

    # Industrial power (1 power unit = 1 MWh: water melt + propellant electrolysis + port/habitats)
    occ_pw_bill = ((tot_w_exp_t + hh_water_units * 0.10) * WATER_MELT_MWH_PER_TONNE + tot_pr_exp_t * prop_mwh) * gp["power"]
    _pay("occator-refinery", "ceres-power", occ_pw_bill)
    # Real port shore power, drydock welding/CNC, dock cranes & common habitat lifts/HVAC (36,000 MWh/d = 1.5 GW)
    for pfid, units_d in (("repair-yard", 13_000), ("port-office", 9_000), ("hiring-hall", 5_000), ("ring-housing", 6_000), ("deck-housing", 3_000)):
        _pay(pfid, "ceres-power", units_d * pop_ratio * 365 * gp["power"])
    _pay("occator-refinery", "repair-yard", upkeep_parts_occ * gp["parts"])
    _pay("ceres-power", "repair-yard", upkeep_parts_pw * gp["parts"])
    _pay("ring-housing", "repair-yard", upkeep_parts_rh * gp["parts"])
    _pay("deck-housing", "repair-yard", upkeep_parts_dh * gp["parts"])

    # Chips & robots distributed via repair-yard (actual capital-intensive port/utility users)
    chips_yr = int(_v(cal, "consumption", "chips_daily_at_15m")) * pop_ratio * 365
    robots_yr = int(_v(cal, "consumption", "robots_daily_at_15m")) * pop_ratio * 365
    cr_rev = chips_yr * gp["chips"] + robots_yr * gp["robots"]
    for fid, frac in (
        ("occator-refinery", 0.22), ("ceres-power", 0.05), ("ceres-vats", 0.22),
        ("port-office", 0.17), ("hiring-hall", 0.06), ("claims-houses", 0.12),
        ("clinic-spinning-ward", 0.06), ("ring-housing", 0.10),
    ):
        _pay(fid, "repair-yard", cr_rev * frac)

    # Imports (goods + dock handling to hiring-hall)
    food_imp_yr = hh_food_meals * 0.35
    plastics_imp_yr = gu["plastics"] * 365
    metals_imp_yr = parts_made_yr * float(_v(cal, "productivity", "parts_metal_per_part"))
    _pay("ceres-vats", "mars", food_imp_yr * gi["food"] + plastics_imp_yr * gi["plastics"])
    _pay("ceres-vats", "hiring-hall", food_imp_yr * gdock["food"] + plastics_imp_yr * gdock["plastics"])
    _pay("repair-yard", "belt", metals_imp_yr * gi["metals"] + parts_imp_belt * gi["parts"])
    _pay("repair-yard", "europe", parts_imp_eur * 34)
    _pay("repair-yard", "america", chips_yr * gi["chips"])
    _pay("repair-yard", "earth_rest", robots_yr * gi["robots"])
    _pay("repair-yard", "hiring-hall", (metals_imp_yr + parts_imp_yr) * gdock["parts"] + (chips_yr + robots_yr) * gdock["chips"])
    _pay("clinic-spinning-ward", "america", hh_drug_doses * gi["drugs"])
    _pay("clinic-spinning-ward", "europe", hh_med_doses * gi["medicine"])
    _pay("clinic-spinning-ward", "hiring-hall", hh_drug_doses * gdock["drugs"] + hh_med_doses * gdock["medicine"])
    _pay("occator-refinery", "hiring-hall", (tot_w_exp_t + tot_pr_exp_t) * dock_exp_t)

    # Sector contracts: named buyers paying the 9 ordinary urban/Belt-hub trades
    sc_cfg = cal["sector_contracts"]
    def _sc(key: str) -> float:
        return float(sc_cfg[key]["value"])

    # Households pay ordinary trades (unemployed spend minimally from savings, rest by employed & shareholders)
    hh_sector_map = (
        ("retail_hh_daily_per_res", "retail-guild"),
        ("manufacturing_hh_daily_per_res", "belt-works"),
        ("transit_hh_daily_per_res", "ring-transit"),
        ("comms_hh_daily_per_res", "ceres-comms"),
        ("culture_hh_daily_per_res", "commons-guild"),
        ("education_hh_daily_per_res", "ceres-academy"),
        ("finance_hh_daily_per_res", "claims-houses"),
        ("clinic_visit_hh_daily_per_res", "clinic-spinning-ward"),
    )
    for key, payee in hh_sector_map:
        tot = pop * _sc(key) * 365
        # Employed & shareholders buy services; dependents consume through household budgets
        if payee in ("retail-guild", "belt-works", "commons-guild", "claims-houses"):
            sh_wt = shares * 3.0
            ne_wt = ns_emp_pop * 1.0
            dp_wt = dep_target * 0.55
            tot_wt = sh_wt + ne_wt + dp_wt
            _pay("hh-sh", payee, tot * (sh_wt / tot_wt))
            _pay("hh-ns-emp", payee, tot * (ne_wt / tot_wt))
            _pay("hh-ns-dep", payee, tot * (dp_wt / tot_wt))
        else:
            s_emp, s_un, s_dp, s_sh = _hh_split(tot)
            _pay("hh-ns-emp", payee, s_emp)
            _pay("hh-ns-unemp", payee, s_un)
            _pay("hh-ns-dep", payee, s_dp)
            _pay("hh-sh", payee, s_sh)

    # Council buys public education, culture, comms, infrastructure
    _pay("ceres-council", "ceres-academy", pop * _sc("education_council_daily_per_res") * 365)
    _pay("ceres-council", "commons-guild", pop * _sc("culture_council_daily_per_res") * 365)
    _pay("ceres-council", "ceres-comms", pop * _sc("comms_council_daily_per_res") * 365)
    _pay("ceres-council", "ring-builders", pop * _sc("construction_council_daily_per_res") * 365)

    # Housing trusts buy habitat construction/refit from ring-builders
    h_con = pop * _sc("construction_housing_daily_per_res") * 365
    _pay("ring-housing", "ring-builders", h_con * 0.65)
    _pay("deck-housing", "ring-builders", h_con * 0.35)

    # Operating firms buy B2B construction, manufacturing, transit, comms, finance (port-economy weights)
    b2b_payers = (
        ("occator-refinery", 0.08), ("ceres-power", 0.02), ("ceres-vats", 0.14),
        ("repair-yard", 0.18), ("port-office", 0.06), ("hiring-hall", 0.04),
        ("claims-houses", 0.10), ("clinic-spinning-ward", 0.03), ("ring-housing", 0.10),
        ("deck-housing", 0.09), ("retail-guild", 0.08), ("commons-guild", 0.04),
        ("ring-builders", 0.02), ("ceres-comms", 0.01), ("ceres-academy", 0.01),
    )
    for key, payee in (
        ("construction_firms_daily", "ring-builders"),
        ("manufacturing_firms_daily", "belt-works"),
        ("transit_firms_daily", "ring-transit"),
        ("comms_firms_daily", "ceres-comms"),
        ("finance_firms_daily", "claims-houses"),
    ):
        tot = _sc(key) * pop_ratio * 365
        for pfid, frac in b2b_payers:
            _pay(pfid, payee, tot * frac)

    # Firm P&L and corporate tax + dividend payouts (cash basis excluding depreciation, plus full GAAP gap)
    firms: list[dict[str, Any]] = []
    corp_tax_total = 0.0
    pos_after_tax = 0.0
    for fid in list(emp_cal.keys()) + ["deck-housing"]:
        if fid == "ceres-council":
            continue
        rev = firm_rev[fid]
        cash_cost = firm_cost[fid]
        dep = firm_dep[fid]
        tot_cost = cash_cost + dep
        gap = rev - tot_cost
        cash_net = rev - cash_cost
        if cash_net > 0 and fid != "ishaan-air-plant":
            tax = cash_net * tax_prof
            _pay(fid, "council", tax)
            corp_tax_total += tax
            pos_after_tax += (cash_net - tax)
        firms.append({
            "id": fid,
            "staff": jobs_by_firm.get(fid, 0),
            "income": round(rev),
            "payroll": round(firm_pay[fid]),
            "other_cost": round(tot_cost - firm_pay[fid]),
            "total_cost": round(tot_cost),
            "gap": round(gap),
        })

    # Distribute ~70% of post-tax positive profits as dividends to families / council / america
    div_pool = pos_after_tax * 0.70
    fam_div = div_pool * 0.56
    council_div = div_pool * 0.14
    am_div = div_pool * 0.257
    _pay("firms-util", "hh-sh", fam_div * 0.65)
    _pay("firms-ord", "hh-sh", fam_div * 0.35)
    _pay("firms-util", "council", council_div * 0.65)
    _pay("firms-ord", "council", council_div * 0.35)
    _pay("firms-util", "america", am_div * 0.65)
    _pay("firms-ord", "america", am_div * 0.35)

    # Banks (70/30 split of domestic loans & deposits computed from ACTUAL means_bands & non-dependent debt!)
    total_firm_debt = sum(int(v["debt_15m"]["value"]) * pop_ratio for v in emp_cal.values())
    active_ns = pop - shares - dep_target
    mb = cal["means_bands"]
    avg_ns_cash = (float(mb["poor_cash"]["value"]) + float(mb["modest_cash"]["value"]) + float(mb["comfortable_cash"]["value"])) / 3.0
    avg_ns_dep = (float(mb["poor_dep"]["value"]) + float(mb["modest_dep"]["value"]) + float(mb["comfortable_dep"]["value"])) / 3.0
    tot_hh_debt = active_ns * 580 + shares * 5000
    tot_loans = total_firm_debt + tot_hh_debt
    tot_hh_dep = ns_pop * (avg_ns_cash + avg_ns_dep) + shares * 17000
    tot_firm_cash = sum(int(v["cash_15m"]["value"]) * pop_ratio for v in emp_cal.values())
    tot_deps = tot_hh_dep + tot_firm_cash

    _pay("hh-ns-emp", "banks", active_ns * 580 * apr_loan)
    _pay("hh-sh", "banks", shares * 5000 * apr_loan)
    _pay("banks", "hh-ns-emp", ns_pop * avg_ns_dep * apr_dep)
    _pay("banks", "hh-sh", shares * 13000 * apr_dep)
    eu_line_tot = tot_loans * 0.30 * eu_line_share
    eu_line_int = eu_line_tot * eu_line_apr
    _pay("banks", "europe", eu_line_int)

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
            "loans": round(loans_b), "deposits": round(deps_b), "equity": round(eq_b),
            "income": round(inc_b), "dep_and_eu_cost": round(dep_cost + eu_cost),
            "expected_loss": round(exp_loss), "gap": round(net_b),
            "post_loss_car": round(post_car, 4),
        })

    # Working households support dependents & unemployed family members within the household circle
    if dep_target > 0:
        dep_need = sum(v for (s, _t), v in flows.items() if s == "hh-ns-dep")
        _pay("hh-ns-emp", "hh-ns-dep", dep_need)

    # Compute exact sector matrix row sums (paid), column sums (received), and net change
    matrix: dict[str, dict[str, int]] = {}
    paid_by: dict[str, float] = {s: 0.0 for s in matrix_sectors}
    recv_by: dict[str, float] = {s: 0.0 for s in matrix_sectors}
    for s in matrix_sectors:
        row: dict[str, int] = {}
        for t in matrix_sectors:
            val = flows.get((s, t), 0.0)
            if val > 0:
                row[t] = round(val)
                paid_by[s] += val
                recv_by[t] += val
        matrix[s] = row
    matrix_summary = [
        {"sector": s, "paid": round(paid_by[s]), "received": round(recv_by[s]), "net": round(recv_by[s] - paid_by[s])}
        for s in matrix_sectors
    ]

    # Households per-capita summary from exact matrix
    households = [
        {
            "group": "non-shareholder employed", "count": ns_emp_pop,
            "income_pc": round(recv_by["hh-ns-emp"] / ns_emp_pop),
            "spend_pc": round(paid_by["hh-ns-emp"] / ns_emp_pop),
            "gap_pc": round((recv_by["hh-ns-emp"] - paid_by["hh-ns-emp"]) / ns_emp_pop),
        },
        {
            "group": "non-shareholder unemployed", "count": unemp_target,
            "income_pc": round(recv_by["hh-ns-unemp"] / max(1, unemp_target)),
            "spend_pc": round(paid_by["hh-ns-unemp"] / max(1, unemp_target)),
            "gap_pc": round((recv_by["hh-ns-unemp"] - paid_by["hh-ns-unemp"]) / max(1, unemp_target)),
        },
        {
            "group": "dependents (hh-supported)", "count": dep_target,
            "income_pc": round(recv_by["hh-ns-dep"] / max(1, dep_target)),
            "spend_pc": round(paid_by["hh-ns-dep"] / max(1, dep_target)),
            "gap_pc": round((recv_by["hh-ns-dep"] - paid_by["hh-ns-dep"]) / max(1, dep_target)),
        },
        {
            "group": "founding shareholder", "count": shares,
            "income_pc": round(recv_by["hh-sh"] / max(1, shares)),
            "spend_pc": round(paid_by["hh-sh"] / max(1, shares)),
            "gap_pc": round((recv_by["hh-sh"] - paid_by["hh-sh"]) / max(1, shares)),
        },
    ]

    # Council exact summary from matrix
    c_inc = recv_by["council"]
    c_exp = paid_by["council"]
    council = {
        "income": round(c_inc),
        "income_tax": round(total_payroll * tax_inc),
        "corp_tax": round(corp_tax_total),
        "dividends": round(council_div),
        "expenses": round(c_exp),
        "council_ops": round(firm_pay["ceres-council"] + jobs_by_firm["ceres-council"] * int(emp_cal["ceres-council"]["oh_per_staff_day"]["value"]) * 365 + firm_intr["ceres-council"]),
        "air_plant_total": round(pop * air_tariff * 365 + air_parts_yr * gp["parts"] + air_power_yr * gp["power"]),
        "gap": round(c_inc - c_exp),
    }

    # Partners exact summary from matrix
    partners = []
    for pid in ("america", "europe", "earth_rest", "mars", "belt"):
        to_ceres = sum(flows.get((pid, s), 0.0) for s in matrix_sectors if s not in ("america", "europe", "earth_rest", "mars", "belt"))
        from_ceres = sum(flows.get((s, pid), 0.0) for s in matrix_sectors if s not in ("america", "europe", "earth_rest", "mars", "belt"))
        tri_in = sum(flows.get((p2, pid), 0.0) for p2 in ("america", "europe", "earth_rest", "mars", "belt"))
        tri_out = sum(flows.get((pid, p2), 0.0) for p2 in ("america", "europe", "earth_rest", "mars", "belt"))
        partners.append({
            "id": pid,
            "from_ceres": round(from_ceres),
            "to_ceres": round(to_ceres),
            "tri_net": round(tri_in - tri_out),
            "gap": round(from_ceres - to_ceres + tri_in - tri_out),
        })

    return {
        "schema": 2,
        "population": pop,
        "jobs": total_jobs,
        "unemployed_target": unemp_target,
        "labor_gap": labor_gap,
        "firms": firms,
        "households": households,
        "council": council,
        "banks": banks,
        "partners": partners,
        "matrix_sectors": list(matrix_sectors),
        "matrix": matrix,
        "matrix_summary": matrix_summary,
        "matrix_paid_total": round(sum(paid_by.values())),
        "matrix_recv_total": round(sum(recv_by.values())),
    }


def format_audit(res: dict[str, Any]) -> str:
    lines: list[str] = []
    schema_tag = f" v{res['schema']}" if res.get("schema", 1) >= 2 else ""
    lines.append(f"=== Ceres Ordinary-Year Paper Audit{schema_tag} (pop={res['population']:,}) ===")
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
    if res.get("matrix_summary"):
        lines.append("\n-- Sector-by-Sector Payment Summary (M scrip/year; Paid == Received Exact Circle) --")
        lines.append(f"{'Sector':14s} {'Paid':>10s} {'Received':>10s} {'Net':>10s}")
        for row in res["matrix_summary"]:
            lines.append(f"{row['sector']:14s} {row['paid']/1e6:>10.1f} {row['received']/1e6:>10.1f} {row['net']/1e6:>+10.1f}")
        lines.append(f"{'TOTAL':14s} {res['matrix_paid_total']/1e6:>10.1f} {res['matrix_recv_total']/1e6:>10.1f} {(res['matrix_recv_total']-res['matrix_paid_total'])/1e6:>+10.1f}")
    return "\n".join(lines) + "\n"
