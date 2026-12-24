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
    lines.append("")
    lines.append(
        f"{'Mo':>2} {'Emp%':>5} {'MedSav':>6} {'Top10%':>6} {'W/F/P/E':>15} "
        f"{'Short':>12} {'Fail':>4} {'Loan/Def':>8} {'In':>9} {'Out':>9} {'Sw':>3} {'Air':>5} {'CPU':>6}"
    )
    lines.append("-" * 108)
    for m in sim.monthly_history:
        emp_pct = 100.0 * m["employed"] / max(1, m["population"])
        pr = m["prices"]
        price_str = f"{pr['water']}/{pr['food']}/{pr['parts']}/{pr['power']}"
        short_str = ",".join(f"{k[0]}:{v}" for k, v in sorted(m["shortages"].items())) or "-"
        ld_str = f"{m['loans_issued']}/{m['defaults']}"
        lines.append(
            f"{m['month']:>2} {emp_pct:>4.1f}% {m['median_savings']:>6,} {100*m['top_tenth_share']:>5.1f}% "
            f"{price_str:>15} {short_str:>12} {m['failures']:>4} {ld_str:>8} "
            f"{m['money_in']:>9,} {m['money_out']:>9,} {m['job_switches']:>3} "
            f"{m['air_health']:>4.0f}% {m['cpu_seconds']:>5.2f}s"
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
        lines.append(
            f"  {e.id:<22}: {e.status:<8} staff={e.staff:>3}/{e.target_staff:<3} "
            f"wage={e.wage:>3} cash={e.cash:>9,}"
        )

    lines.append("")
    lines.append("=== Money Flows by Reason ===")
    for reason, amt in sorted(sim.ledger_by_reason.items(), key=lambda kv: -kv[1])[:16]:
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
            for note in notes[:6]:
                lines.append(f"    {note}")
    return "\n".join(lines) + "\n"
