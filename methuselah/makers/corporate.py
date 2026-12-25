"""Corporate lifecycle: patents, licensing, copying, mergers, buyouts, debt, defaults and closure."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .books import ConstructionProject, FirmBooks, PatentRecord, PlantLine
from .catalog_specs import ALL_CATEGORIES
from .schema import CorporateAction, LicenceAction, LicenceTerms, PartSubmission


@dataclass(frozen=True)
class CorporateOutcome:
    event_type: str
    year: int
    firms_involved: tuple[str, ...]
    summary: str
    cause: str
    details: dict[str, Any]


def start_plant_expansion(
    firm: FirmBooks,
    *,
    year: int,
    category: str,
    added_units: int,
) -> CorporateOutcome | None:
    """Commit capex and queue capacity construction taking category lead time."""
    if not firm.alive or added_units <= 0 or category not in ALL_CATEGORIES:
        return None
    spec = ALL_CATEGORIES[category]
    capex = round(added_units * spec.capex_per_annual_unit, 2)
    # Allow financing capex from cash + available credit headroom
    available_funds = firm.cash + max(0.0, firm.credit_limit() - firm.debt)
    if capex > available_funds:
        return CorporateOutcome(
            event_type="capex_blocked",
            year=year,
            firms_involved=(firm.firm_id,),
            summary=f"{firm.firm_id} could not fund +{added_units} {category} capacity (needed {capex:,.0f}).",
            cause="insufficient_cash_and_credit_headroom",
            details={"category": category, "added_units": added_units, "capex": capex},
        )
    if firm.cash < capex:
        need_loan = round(capex - firm.cash, 2)
        firm.debt += need_loan
        firm.record_cash_in("loan_draws", need_loan)

    firm.record_cash_out("plant_capex", capex)
    line = firm.plant.get(category)
    if line is None:
        line = PlantLine(category=category, annual_units=0, book_value=0.0)
        firm.plant[category] = line
    proj = ConstructionProject(
        start_year=year,
        complete_year=year + spec.plant_lead_years,
        category=category,
        added_units=added_units,
        total_capex=capex,
    )
    line.under_construction.append(proj)
    return CorporateOutcome(
        event_type="capex_started",
        year=year,
        firms_involved=(firm.firm_id,),
        summary=(
            f"{firm.firm_id} started +{added_units}/yr {category} capacity "
            f"(capex {capex:,.0f}, ready {proj.complete_year})."
        ),
        cause="firm_capacity_investment",
        details=proj.to_dict(),
    )


def complete_due_construction(firm: FirmBooks, year: int) -> list[CorporateOutcome]:
    """Bring completed plant projects online and depreciate existing plant."""
    outcomes: list[CorporateOutcome] = []
    for line in firm.plant.values():
        if line.annual_units > 0:
            line.age_years += 1
            line.book_value = max(0.0, line.book_value * 0.94)
        remaining: list[ConstructionProject] = []
        for proj in line.under_construction:
            if proj.complete_year <= year:
                line.annual_units += proj.added_units
                line.book_value += proj.total_capex
                outcomes.append(
                    CorporateOutcome(
                        event_type="plant_online",
                        year=year,
                        firms_involved=(firm.firm_id,),
                        summary=f"{firm.firm_id} brought +{proj.added_units}/yr {line.category} plant online.",
                        cause="construction_lead_time_completed",
                        details={"category": line.category, "new_capacity": line.annual_units},
                    )
                )
            else:
                remaining.append(proj)
        line.under_construction = remaining
    return outcomes


def process_licence_action(
    firm: FirmBooks,
    action: LicenceAction,
    *,
    firms: dict[str, FirmBooks],
    catalog: dict[str, PartSubmission],
    patents: dict[str, PatentRecord],
    patent_term_years: int,
) -> tuple[PartSubmission | None, CorporateOutcome | None]:
    """Handle offering a licence, licensing in a patented part, or copying an expired/open part."""
    if not firm.alive:
        return None, None

    src = catalog.get(action.source_part_id)
    pat = patents.get(action.source_part_id)
    if src is None or pat is None:
        return None, None

    if action.action == "offer_licence":
        if pat.owner != firm.firm_id:
            return None, None
        pat.mode = "licensable"
        if action.royalty_rate is not None:
            pat.royalty_rate = max(0.0, min(0.35, action.royalty_rate))
        if action.upfront_fee is not None:
            pat.upfront_fee = max(0.0, action.upfront_fee)
        return None, CorporateOutcome(
            event_type="licence_offered",
            year=action.year,
            firms_involved=(firm.firm_id,),
            summary=f"{firm.firm_id} opened {pat.part_id} for licensing ({pat.royalty_rate*100:.1f}% royalty).",
            cause="patent_holder_licensing_strategy",
            details={"part_id": pat.part_id, "royalty_rate": pat.royalty_rate, "upfront_fee": pat.upfront_fee},
        )

    if action.action == "license_in":
        if pat.owner == firm.firm_id or pat.mode != "licensable" or pat.is_copyable(action.year):
            return None, None
        owner = firms.get(pat.owner)
        if owner is None or not owner.alive:
            return None, None
        fee = pat.upfront_fee
        if firm.cash < fee:
            return None, None
        firm.record_cash_out("licence_upfront_paid", fee)
        owner.record_cash_in("revenue_licence_upfront", fee)
        pat.licensees[firm.firm_id] = pat.royalty_rate

        new_part_id = action.new_part_id or f"{firm.firm_id}-lic-{src.part_id}"
        if new_part_id in catalog:
            return None, None
        new_price = action.new_price if action.new_price and action.new_price > 0 else round(src.price * 0.96, 2)
        derived = PartSubmission(
            schema_version=src.schema_version,
            submission_id=f"lic-{firm.firm_id}-{action.year}-{new_part_id}",
            part_id=new_part_id,
            kind=src.kind,
            category=src.category,
            maker=firm.firm_id,
            year=action.year,
            place_made=firm.home_place,
            mass_kg=src.mass_kg,
            bom_materials=dict(src.bom_materials),
            bom_components=src.bom_components,
            power_in_kw=src.power_in_kw,
            power_out_kw=src.power_out_kw,
            waste_heat_kw=src.waste_heat_kw,
            capability=dict(src.capability),
            build_hours_by_skill=dict(src.build_hours_by_skill),
            upkeep_hours_per_year=src.upkeep_hours_per_year,
            worn_components_per_year=dict(src.worn_components_per_year),
            working_life_years=src.working_life_years,
            failure_modes=src.failure_modes,
            fittings=dict(src.fittings),
            price=new_price,
            licence_terms=LicenceTerms(mode="proprietary", royalty_rate=0.0, upfront_fee=0.0, locked_fittings=src.licence_terms.locked_fittings),
            ancestor_design=src.part_id,
            description=f"Licensed production of {src.part_id} by {firm.firm_id}.",
        )
        # Licensee inherits 50% of licensor's cumulative learning volume
        inherited_vol = owner.cumulative_volume_by_part.get(src.part_id, 0) // 2
        firm.cumulative_volume_by_part[new_part_id] = inherited_vol
        return derived, CorporateOutcome(
            event_type="design_licensed",
            year=action.year,
            firms_involved=(firm.firm_id, owner.firm_id),
            summary=f"{firm.firm_id} licensed {src.part_id} from {owner.firm_id} as {new_part_id} ({pat.royalty_rate*100:.1f}% royalty).",
            cause="voluntary_patent_licence",
            details={"source_part_id": src.part_id, "new_part_id": new_part_id, "upfront_fee": fee, "royalty_rate": pat.royalty_rate},
        )

    if action.action == "copy_design":
        if not pat.is_copyable(action.year):
            return None, CorporateOutcome(
                event_type="copy_refused",
                year=action.year,
                firms_involved=(firm.firm_id, pat.owner),
                summary=f"{firm.firm_id} blocked from copying {src.part_id}: patent active until {pat.expires_year}.",
                cause="active_patent_protection",
                details={"source_part_id": src.part_id, "expires_year": pat.expires_year},
            )
        new_part_id = action.new_part_id or f"{firm.firm_id}-copy-{src.part_id}"
        if new_part_id in catalog:
            return None, None
        new_price = action.new_price if action.new_price and action.new_price > 0 else round(src.price * 0.85, 2)
        derived = PartSubmission(
            schema_version=src.schema_version,
            submission_id=f"copy-{firm.firm_id}-{action.year}-{new_part_id}",
            part_id=new_part_id,
            kind=src.kind,
            category=src.category,
            maker=firm.firm_id,
            year=action.year,
            place_made=firm.home_place,
            mass_kg=src.mass_kg,
            bom_materials=dict(src.bom_materials),
            bom_components=src.bom_components,
            power_in_kw=src.power_in_kw,
            power_out_kw=src.power_out_kw,
            waste_heat_kw=src.waste_heat_kw,
            capability=dict(src.capability),
            build_hours_by_skill={k: round(v * 1.05, 2) for k, v in src.build_hours_by_skill.items()},
            upkeep_hours_per_year=src.upkeep_hours_per_year,
            worn_components_per_year=dict(src.worn_components_per_year),
            working_life_years=src.working_life_years,
            failure_modes=src.failure_modes,
            fittings=dict(src.fittings),
            price=new_price,
            licence_terms=LicenceTerms(mode="open", royalty_rate=0.0, upfront_fee=0.0, locked_fittings=False),
            ancestor_design=src.part_id,
            description=f"Copy of expired/open design {src.part_id} built by {firm.firm_id}.",
        )
        owner = firms.get(pat.owner)
        inherited_vol = (owner.cumulative_volume_by_part.get(src.part_id, 0) // 5) if owner else 0
        firm.cumulative_volume_by_part[new_part_id] = inherited_vol
        return derived, CorporateOutcome(
            event_type="design_copied",
            year=action.year,
            firms_involved=(firm.firm_id, pat.owner),
            summary=f"{firm.firm_id} copied {src.part_id} (patent expired/open) as {new_part_id} at price {new_price:,.0f}.",
            cause="patent_expired_or_open_design",
            details={"source_part_id": src.part_id, "new_part_id": new_part_id, "new_price": new_price},
        )

    return None, None


def execute_acquisition(
    buyer: FirmBooks,
    target: FirmBooks,
    *,
    year: int,
    price: float,
    patents: dict[str, PatentRecord],
    reason: str,
) -> CorporateOutcome:
    """Transfer target's plant, inventory, workers, and patents to buyer with exact accounting."""
    actual_price = round(max(0.0, price), 2)
    if buyer.cash < actual_price:
        need = round(actual_price - buyer.cash, 2)
        buyer.debt += need
        buyer.record_cash_in("loan_draws", need)

    buyer.record_cash_out("acquisition_paid", actual_price)
    target.record_cash_in("asset_sale_proceeds", actual_price)

    # Settle target's debt from its cash + proceeds
    debt_pay = min(target.debt, max(0.0, target.cash))
    if debt_pay > 0:
        target.debt -= debt_pay
        target.record_cash_out("debt_principal_repaid", debt_pay)

    # Transfer plant lines
    for cat, tline in target.plant.items():
        bline = buyer.plant.get(cat)
        if bline is None:
            buyer.plant[cat] = PlantLine(
                category=cat,
                annual_units=tline.annual_units,
                book_value=tline.book_value,
                age_years=tline.age_years,
                under_construction=list(tline.under_construction),
            )
        else:
            bline.annual_units += tline.annual_units
            bline.book_value += tline.book_value
            bline.under_construction.extend(tline.under_construction)
    target.plant.clear()

    # Transfer materials (preserving conservation via explicit consumption/addition)
    for mat, kg in list(target.stock_materials.items()):
        if kg > 0:
            target.consume_material(mat, kg)
            buyer.add_material(mat, kg)

    # Transfer part inventory
    for pid, qty in list(target.stock_parts.items()):
        if qty > 0:
            target.remove_units(pid, qty, reason="sold_primary")
            buyer.add_units(pid, qty, bought=True)

    # Transfer workers & skills (blended)
    for sk, count in target.workers.items():
        if count > 0:
            old_w = buyer.workers.get(sk, 0)
            new_w = old_w + count
            buyer.skills[sk] = round(
                (buyer.skills.get(sk, 1.0) * old_w + target.skills.get(sk, 1.0) * count) / max(1, new_w),
                4,
            )
            buyer.workers[sk] = new_w
            target.workers[sk] = 0

    # Transfer patents
    moved_patents = 0
    for pat in patents.values():
        if pat.owner == target.firm_id:
            pat.owner = buyer.firm_id
            moved_patents += 1

    target.alive = False
    target.closed_year = year
    target.closed_reason = reason
    target.acquired_by = buyer.firm_id

    return CorporateOutcome(
        event_type="firm_acquired" if reason != "merger" else "firm_merged",
        year=year,
        firms_involved=(buyer.firm_id, target.firm_id),
        summary=f"{buyer.firm_id} {'merged with' if reason == 'merger' else 'acquired'} {target.firm_id} for {actual_price:,.0f} ({moved_patents} patents transferred).",
        cause=reason,
        details={"buyer": buyer.firm_id, "target": target.firm_id, "price": actual_price, "patents_transferred": moved_patents},
    )


def handle_debt_and_solvency(
    firm: FirmBooks,
    *,
    year: int,
    firms: dict[str, FirmBooks],
    patents: dict[str, PatentRecord],
) -> list[CorporateOutcome]:
    """Pay annual interest & principal, trigger credit draws, default/restructuring, or closure."""
    if not firm.alive:
        return []

    outcomes: list[CorporateOutcome] = []

    # Pay interest and scheduled 10% principal amortization if debt > 0
    if firm.debt > 0:
        interest = round(firm.debt * firm.interest_rate, 2)
        firm.record_cash_out("interest_paid", interest)
        sched_principal = round(min(firm.debt, firm.debt * 0.10), 2)
        if firm.cash >= sched_principal:
            firm.debt = round(firm.debt - sched_principal, 2)
            firm.record_cash_out("debt_principal_repaid", sched_principal)

    if firm.cash >= 0:
        return outcomes

    # Cash shortfall: attempt emergency credit line draw
    shortfall = round(-firm.cash, 2)
    headroom = round(max(0.0, firm.credit_limit() - firm.debt), 2)
    if headroom >= shortfall:
        firm.debt = round(firm.debt + shortfall, 2)
        firm.record_cash_in("loan_draws", shortfall)
        outcomes.append(
            CorporateOutcome(
                event_type="emergency_credit_draw",
                year=year,
                firms_involved=(firm.firm_id,),
                summary=f"{firm.firm_id} drew {shortfall:,.0f} on its credit line to cover cash shortfall.",
                cause="operating_cash_shortfall",
                details={"drawn": shortfall, "total_debt": firm.debt},
            )
        )
        return outcomes

    # Cannot cover shortfall -> DEFAULT
    firm.default_count += 1
    if firm.default_count == 1 and firm.plant_book_value() > shortfall * 1.2:
        # First default with positive asset backing: restructure debt (haircut + higher interest + capex freeze)
        haircut = round(min(firm.debt, shortfall * 1.15), 2)
        firm.debt = round(max(0.0, firm.debt - haircut), 2)
        # Bridge facility restores cash to zero, added to restructured debt
        bridge = round(-firm.cash, 2)
        firm.debt = round(firm.debt + bridge, 2)
        firm.record_cash_in("loan_draws", bridge)
        firm.interest_rate = min(0.16, round(firm.interest_rate + 0.03, 4))
        outcomes.append(
            CorporateOutcome(
                event_type="firm_default_restructured",
                year=year,
                firms_involved=(firm.firm_id,),
                summary=f"{firm.firm_id} defaulted on debt and restructured (haircut {haircut:,.0f}, new rate {firm.interest_rate*100:.1f}%).",
                cause="insolvency_credit_limit_exhausted",
                details={"shortfall": shortfall, "haircut": haircut, "new_debt": firm.debt},
            )
        )
        return outcomes

    # Second default or deep insolvency -> look for distressed acquirer, otherwise liquidate & close
    distressed_price = round(max(100_000.0, firm.plant_book_value() * 0.45), 2)
    candidates = [
        other
        for other in sorted(firms.values(), key=lambda f: (-f.cash, f.firm_id))
        if other.alive and other.firm_id != firm.firm_id and other.home_place == firm.home_place
        and other.cash > distressed_price * 1.8
    ]
    if candidates:
        acquirer = candidates[0]
        outcomes.append(
            execute_acquisition(
                acquirer,
                firm,
                year=year,
                price=distressed_price,
                patents=patents,
                reason="distressed_buyout_after_default",
            )
        )
        return outcomes

    # Liquidate & close; installed base becomes orphan parts
    # Scrap any unsold stock to preserve unit reconciliation cleanly
    for pid, qty in list(firm.stock_parts.items()):
        if qty > 0:
            firm.remove_units(pid, qty, reason="scrapped")
    firm.plant.clear()
    for sk in list(firm.workers):
        firm.workers[sk] = 0
    firm.alive = False
    firm.closed_year = year
    firm.closed_reason = "bankruptcy_liquidation"
    outcomes.append(
        CorporateOutcome(
            event_type="firm_closed",
            year=year,
            firms_involved=(firm.firm_id,),
            summary=f"{firm.firm_id} defaulted and liquidated in {year}; its installed hardware is now orphaned.",
            cause="bankruptcy_insolvency",
            details={"shortfall": shortfall, "unpaid_debt": firm.debt},
        )
    )
    return outcomes
