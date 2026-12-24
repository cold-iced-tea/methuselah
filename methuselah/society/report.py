"""Plain-text monthly and resident-narrative report formatter."""

from __future__ import annotations

from .engine import Simulation


def format_report(sim: Simulation) -> str:
    lines: list[str] = []
    snap = sim.snapshot()
    tot = snap["totals"]
    lines.append(
        f"=== Ceres Living Station Report (seed={sim.seed}, pop={tot['population']}, "
        f"days={sim.day}, cpu={sim.cpu_seconds:.3f}s) ==="
    )
    balance_ok = (
        tot["money_on_station"] == sim.initial_money + sim.money_in - sim.money_out
    )
    neg_stocks = [gid for gid, g in sim.goods.items() if g.stock < 0]
    lines.append(
        f"Money check: initial={sim.initial_money:,} + in={sim.money_in:,} - out={sim.money_out:,} "
        f"= {sim.initial_money + sim.money_in - sim.money_out:,} vs actual={tot['money_on_station']:,} "
        f"[{'OK' if balance_ok else 'MISMATCH'}] | negative_stocks={neg_stocks}"
    )
    lines.append(
        f"Business dynamics: founded={sim.ventures_founded_total}, buyouts={sim.buyouts_total}, "
        f"layoffs_total={sim.layoffs_total}, active_employers={sum(1 for e in sim.employers.values() if e.status != 'failed')}/{len(sim.employers)}"
    )
    lines.append("")
    lines.append(
        f"{'Mo':>2} {'Emp%':>5} {'MedSav':>6} {'Top10%':>6} {'W/F/P/E':>13} "
        f"{'Short':>10} {'Fail':>4} {'Loan/Def':>8} {'In':>8} {'Out':>8} {'Sw':>3} {'Lay':>3} {'Air':>5} {'Biz':>5}"
    )
    lines.append("-" * 110)
    for m in sim.monthly_history:
        emp_pct = 100.0 * m["employed"] / max(1, m["population"])
        pr = m["prices"]
        price_str = f"{pr['water']}/{pr['food']}/{pr['parts']}/{pr['power']}"
        short_str = ",".join(f"{k[0]}:{v}" for k, v in sorted(m["shortages"].items())) or "-"
        ld_str = f"{m['loans_issued']}/{m['defaults']}"
        biz_str = f"{m.get('employers_open', 0)}/{m.get('employers_total', 0)}"
        lines.append(
            f"{m['month']:>2} {emp_pct:>4.1f}% {m['median_savings']:>6,} {100*m['top_tenth_share']:>5.1f}% "
            f"{price_str:>13} {short_str:>10} {m['failures']:>4} {ld_str:>8} "
            f"{m['money_in']:>8,} {m['money_out']:>8,} {m['job_switches']:>3} {m['layoffs']:>3} "
            f"{m['air_health']:>4.0f}% {biz_str:>5}"
        )

    lines.append("")
    lines.append("=== Final Goods ===")
    for gid, g in sim.goods.items():
        lines.append(
            f"  {gid:<6}: stock={g.stock:>8,} {g.unit:<4} price={g.price:>3} "
            f"made/d={g.made_per_day:>5,} used/d={g.used_per_day:>5,} shortage_days={g.shortage_days}"
        )

    lines.append("")
    lines.append("=== Employers ===")
    for e in sim.employers.values():
        tag = " [NEW]" if e.founded_day > 0 else ""
        lines.append(
            f"  {e.id:<22}: {e.status:<8} staff={e.staff:>3}/{e.target_staff:<3} "
            f"wage={e.wage:>3} cash={e.cash:>9,} eq={e.equipment_health:>3}%{tag}"
        )

    lines.append("")
    lines.append("=== Money Flows by Reason ===")
    for reason, amt in sorted(sim.ledger_by_reason.items(), key=lambda kv: -kv[1])[:18]:
        lines.append(f"  {reason:<20}: {amt:>12,}")

    lines.append("")
    lines.append("=== Five Lives Through the Year ===")
    for pid in sim.tracked_ids:
        p = sim.people[pid]
        home_name = sim.places[p.home].name if p.home in sim.places else p.home
        emp_name = sim.employers[p.employer].name if p.employer and p.employer in sim.employers else "unemployed"
        if p.doing == "away":
            emp_name = f"at sea ({p.ship_id})"
        total_sav = p.money + p.deposit
        lines.append(
            f"- {p.name} ({p.age}, {p.ambition}): lives in {home_name}, {emp_name}, "
            f"cash {p.money:,} + deposit {p.deposit:,} = {total_sav:,} scrip, health {p.health}, "
            f"credit {p.credit_score}."
        )
        notes = sim.tracked_logs.get(pid) or []
        if not notes:
            lines.append("    Quiet year: kept the same routine without major changes.")
        else:
            for note in notes[:8]:
                lines.append(f"    {note}")
    return "\n".join(lines) + "\n"
