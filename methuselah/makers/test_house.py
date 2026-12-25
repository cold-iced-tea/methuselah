"""Test house: refuses the physically/historically impossible and assigns hidden true reliability."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import random
from typing import Any

from .catalog_specs import ALL_CATEGORIES
from .limits import DecadeLimit, get_limit
from .schema import PartSubmission, ValidationErrorItem, validate_submission_form

G0 = 9.80665
STEFAN_BOLTZMANN = 5.670374419e-8  # W / (m^2 * K^4)
MASS_TOLERANCE = 0.02
ENERGY_TOLERANCE = 0.02
JET_POWER_TOLERANCE = 0.05


@dataclass(frozen=True)
class HiddenReliability:
    """True field reliability kept secret from firms and buyers until revealed by use."""

    part_id: str
    risk_score: float  # 0.0 (conservative) .. 1.0+ (bleeding edge / overpromised)
    failure_rate_multiplier: float  # multiplied against brochure failure probs
    true_annual_failure_prob: float
    true_working_life_years: float
    true_wear_multiplier: float
    risk_factors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.part_id,
            "risk_score": self.risk_score,
            "failure_rate_multiplier": self.failure_rate_multiplier,
            "true_annual_failure_prob": self.true_annual_failure_prob,
            "true_working_life_years": self.true_working_life_years,
            "true_wear_multiplier": self.true_wear_multiplier,
            "risk_factors": list(self.risk_factors),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HiddenReliability":
        return cls(
            part_id=str(data["part_id"]),
            risk_score=float(data["risk_score"]),
            failure_rate_multiplier=float(data["failure_rate_multiplier"]),
            true_annual_failure_prob=float(data["true_annual_failure_prob"]),
            true_working_life_years=float(data["true_working_life_years"]),
            true_wear_multiplier=float(data["true_wear_multiplier"]),
            risk_factors=tuple(data.get("risk_factors", ())),
        )


@dataclass(frozen=True)
class TestHouseVerdict:
    accepted: bool
    submission_id: str
    part_id: str
    errors: tuple[ValidationErrorItem, ...] = ()
    warnings: tuple[str, ...] = ()
    hidden_reliability: HiddenReliability | None = None

    def to_public_feedback(self) -> dict[str, Any]:
        """Feedback returned to the submitting firm — never leaks hidden_reliability."""
        return {
            "accepted": self.accepted,
            "submission_id": self.submission_id,
            "part_id": self.part_id,
            "errors": [e.to_dict() for e in self.errors],
            "warnings": list(self.warnings),
        }


class TestHouse:
    """Validates designs against conservation laws and decade limits."""

    def __init__(self, seed: int = 1) -> None:
        self.seed = seed

    def inspect(
        self,
        sub: PartSubmission,
        *,
        firm_skill_level: float = 1.0,
        ancestor_exists: bool = False,
        known_places: set[str] | None = None,
    ) -> TestHouseVerdict:
        errors: list[ValidationErrorItem] = []
        warnings: list[str] = []
        risk_contributions: list[tuple[str, float]] = []

        # 1. Structural schema checks
        errors.extend(validate_submission_form(sub))
        if known_places is not None and sub.place_made not in known_places:
            errors.append(
                ValidationErrorItem(
                    field="place_made",
                    code="unknown_place",
                    message=f"Place '{sub.place_made}' is not registered.",
                    hint=f"Use a valid place: {', '.join(sorted(known_places))}.",
                    submitted_value=sub.place_made,
                )
            )
        if errors:
            return TestHouseVerdict(False, sub.submission_id, sub.part_id, tuple(errors))

        spec = ALL_CATEGORIES[sub.category]

        # 2. Mass balance
        mat_mass = sum(sub.bom_materials.values())
        comp_mass = sum(c.qty * c.unit_mass_kg for c in sub.bom_components)
        bom_total = mat_mass + comp_mass
        if bom_total <= 0:
            errors.append(
                ValidationErrorItem(
                    field="bom_materials",
                    code="empty_bom",
                    message="Total BOM mass (materials + components) must be > 0.",
                    hint="List constituent materials and/or components summing to mass_kg.",
                    limit_value=sub.mass_kg,
                    submitted_value=bom_total,
                )
            )
        else:
            rel_diff = abs(bom_total - sub.mass_kg) / sub.mass_kg
            if rel_diff > MASS_TOLERANCE:
                errors.append(
                    ValidationErrorItem(
                        field="mass_kg",
                        code="mass_imbalance",
                        message=(
                            f"BOM mass ({bom_total:.2f} kg = {mat_mass:.2f} kg materials + "
                            f"{comp_mass:.2f} kg components) does not match declared mass_kg "
                            f"({sub.mass_kg:.2f} kg; diff {rel_diff * 100:.1f}% > 2%)."
                        ),
                        hint=f"Adjust mass_kg to {bom_total:.2f} kg or adjust BOM entries so they reconcile within ±2%.",
                        limit_value=round(sub.mass_kg, 4),
                        submitted_value=round(bom_total, 4),
                    )
                )

        # Required component families for modules
        if spec.kind == "module":
            present_cats = {c.category for c in sub.bom_components}
            missing = [rc for rc in spec.required_components if rc not in present_cats]
            if missing:
                errors.append(
                    ValidationErrorItem(
                        field="bom_components",
                        code="missing_required_components",
                        message=f"Module '{sub.category}' is missing required component categories: {', '.join(missing)}.",
                        hint=f"Include BOM component entries for: {', '.join(missing)}.",
                        limit_value=list(spec.required_components),
                        submitted_value=sorted(present_cats),
                    )
                )

        # Minimum build hours check
        total_build_hours = sum(sub.build_hours_by_skill.values())
        if total_build_hours < spec.min_build_hours:
            errors.append(
                ValidationErrorItem(
                    field="build_hours_by_skill",
                    code="impossible_build_hours",
                    message=f"Total build hours ({total_build_hours:.2f} h) below minimum ({spec.min_build_hours:.2f} h) for '{sub.category}'.",
                    hint=f"Increase build hours to at least {spec.min_build_hours:.2f} h.",
                    limit_value=spec.min_build_hours,
                    submitted_value=total_build_hours,
                )
            )

        # 3. Energy balance & efficiency
        self._check_energy_and_thermal(sub, errors, risk_contributions)

        # 4. Category-specific physics & decade limits
        self._check_category_limits(sub, errors, risk_contributions)

        # 5. Working life limit
        life_lim = get_limit(sub.category, "working_life_years", sub.year)
        if life_lim is not None:
            if life_lim.check_violation(sub.working_life_years):
                errors.append(
                    ValidationErrorItem(
                        field="working_life_years",
                        code="exceeds_decade_limit",
                        message=(
                            f"working_life_years ({sub.working_life_years}) exceeds {sub.year} limit "
                            f"({life_lim.hard_limit} yr; {life_lim.provenance}: {life_lim.source})."
                        ),
                        hint=f"Lower working_life_years to <= {life_lim.hard_limit}.",
                        limit_value=life_lim.hard_limit,
                        submitted_value=sub.working_life_years,
                    )
                )
            else:
                r = life_lim.risk_ratio(sub.working_life_years)
                if r > 0:
                    risk_contributions.append((f"aggressive_working_life({sub.working_life_years}y)", r * 0.35))

        if errors:
            return TestHouseVerdict(False, sub.submission_id, sub.part_id, tuple(errors), tuple(warnings))

        # 6. Compute hidden true reliability for accepted designs
        hidden = self._compute_hidden_reliability(
            sub=sub,
            risk_contributions=risk_contributions,
            firm_skill_level=firm_skill_level,
            ancestor_exists=ancestor_exists,
        )
        if hidden.risk_score >= 0.35:
            warnings.append(
                "Design operates close to decade engineering limits; field performance will be monitored."
            )

        return TestHouseVerdict(
            accepted=True,
            submission_id=sub.submission_id,
            part_id=sub.part_id,
            errors=(),
            warnings=tuple(warnings),
            hidden_reliability=hidden,
        )

    def _check_limit(
        self,
        sub: PartSubmission,
        metric: str,
        value: float,
        field_name: str,
        errors: list[ValidationErrorItem],
        risks: list[tuple[str, float]],
        *,
        limit_category: str | None = None,
        risk_weight: float = 0.50,
    ) -> DecadeLimit | None:
        cat = limit_category or sub.category
        lim = get_limit(cat, metric, sub.year)
        if lim is None:
            return None
        if lim.check_violation(value):
            op = "<=" if lim.direction == "max" else ">="
            errors.append(
                ValidationErrorItem(
                    field=field_name,
                    code="exceeds_decade_limit",
                    message=(
                        f"{metric}={value:.4g} {lim.unit} violates {sub.year} decade limit "
                        f"({op} {lim.hard_limit:.4g} {lim.unit}; {lim.provenance}: {lim.source})."
                    ),
                    hint=f"Revise design so {metric} is {op} {lim.hard_limit:.4g} {lim.unit} (safe band: {op} {lim.safe_limit:.4g}).",
                    limit_value=lim.hard_limit,
                    submitted_value=round(value, 6),
                )
            )
        else:
            r = lim.risk_ratio(value)
            if r > 0:
                risks.append((f"{metric}_near_limit({r:.2f})", r * risk_weight))
        return lim

    def _check_energy_and_thermal(
        self,
        sub: PartSubmission,
        errors: list[ValidationErrorItem],
        risks: list[tuple[str, float]],
    ) -> None:
        spec = ALL_CATEGORIES[sub.category]

        if spec.is_radiator:
            # Radiator uses power_in_kw for pumps/controls; its pump power becomes waste heat + circulation.
            if sub.power_in_kw > 0:
                total_out = sub.power_out_kw + sub.waste_heat_kw
                rel = abs(total_out - sub.power_in_kw) / sub.power_in_kw
                if rel > ENERGY_TOLERANCE:
                    errors.append(
                        ValidationErrorItem(
                            field="waste_heat_kw",
                            code="energy_imbalance",
                            message=(
                                f"Radiator pump power_in_kw ({sub.power_in_kw:.3f}) != "
                                f"power_out_kw + waste_heat_kw ({total_out:.3f})."
                            ),
                            hint="Ensure power_out_kw + waste_heat_kw equals power_in_kw within ±2%.",
                            limit_value=sub.power_in_kw,
                            submitted_value=total_out,
                        )
                    )
            return

        if sub.power_in_kw == 0:
            if sub.power_out_kw > 0 or sub.waste_heat_kw > 0:
                errors.append(
                    ValidationErrorItem(
                        field="power_out_kw",
                        code="energy_from_nothing",
                        message=(
                            f"Zero power_in_kw cannot produce power_out_kw ({sub.power_out_kw}) "
                            f"or waste_heat_kw ({sub.waste_heat_kw})."
                        ),
                        hint="Set power_in_kw = power_out_kw + waste_heat_kw, or zero both outputs for passive parts.",
                        limit_value=0.0,
                        submitted_value=sub.power_out_kw + sub.waste_heat_kw,
                    )
                )
            if spec.is_powered:
                errors.append(
                    ValidationErrorItem(
                        field="power_in_kw",
                        code="missing_power_input",
                        message=f"Powered category '{sub.category}' requires power_in_kw > 0.",
                        hint="Specify realistic power_in_kw, power_out_kw, and waste_heat_kw.",
                        limit_value="> 0",
                        submitted_value=0.0,
                    )
                )
            return

        # power_in_kw > 0: First Law conservation
        total_out = sub.power_out_kw + sub.waste_heat_kw
        rel = abs(total_out - sub.power_in_kw) / sub.power_in_kw
        if rel > ENERGY_TOLERANCE:
            errors.append(
                ValidationErrorItem(
                    field="waste_heat_kw",
                    code="energy_imbalance",
                    message=(
                        f"Energy conservation failed: power_in_kw ({sub.power_in_kw:.3f} kW) != "
                        f"power_out_kw ({sub.power_out_kw:.3f} kW) + waste_heat_kw ({sub.waste_heat_kw:.3f} kW)."
                    ),
                    hint=f"Set waste_heat_kw to {max(0.0, sub.power_in_kw - sub.power_out_kw):.3f} kW (within ±2%).",
                    limit_value=sub.power_in_kw,
                    submitted_value=total_out,
                )
            )

        # Second Law / decade efficiency bound
        eff = sub.power_out_kw / sub.power_in_kw
        self._check_limit(sub, "efficiency", eff, "power_out_kw", errors, risks, risk_weight=0.45)

    def _check_category_limits(
        self,
        sub: PartSubmission,
        errors: list[ValidationErrorItem],
        risks: list[tuple[str, float]],
    ) -> None:
        cap = sub.capability
        val = float(cap["value"])

        if sub.category == "main_engine":
            isp_s = float(cap.get("isp_s", 0.0))
            prop_type = str(cap.get("propulsion_type", "chemical"))
            temp_k = float(cap.get("operating_temp_k", 3000.0))
            if isp_s <= 0:
                errors.append(
                    ValidationErrorItem("capability.isp_s", "missing_spec", "main_engine requires positive capability.isp_s.", "Specify isp_s in seconds.")
                )
                return
            if prop_type not in ("chemical", "ntp", "electric"):
                errors.append(
                    ValidationErrorItem(
                        "capability.propulsion_type",
                        "invalid_propulsion_type",
                        f"Unknown propulsion_type '{prop_type}'.",
                        "Use 'chemical', 'ntp', or 'electric'.",
                        submitted_value=prop_type,
                    )
                )
                return

            # Jet power consistency: P_jet (kW) = 0.5 * F (kN) * Isp * g0
            expected_jet_kw = 0.5 * val * isp_s * G0
            if expected_jet_kw > 0:
                jet_rel = abs(sub.power_out_kw - expected_jet_kw) / expected_jet_kw
                if jet_rel > JET_POWER_TOLERANCE:
                    errors.append(
                        ValidationErrorItem(
                            field="power_out_kw",
                            code="jet_power_mismatch",
                            message=(
                                f"Engine power_out_kw ({sub.power_out_kw:.1f} kW) does not match jet power "
                                f"0.5*F*Isp*g0 ({expected_jet_kw:.1f} kW; diff {jet_rel * 100:.1f}% > 5%)."
                            ),
                            hint=f"Set power_out_kw near {expected_jet_kw:.1f} kW and adjust power_in_kw/waste_heat_kw to match.",
                            limit_value=round(expected_jet_kw, 2),
                            submitted_value=sub.power_out_kw,
                        )
                    )

            metric_name = f"{prop_type}_isp_s"
            self._check_limit(sub, metric_name, isp_s, "capability.isp_s", errors, risks, risk_weight=0.55)
            self._check_limit(sub, "operating_temp_k", temp_k, "capability.operating_temp_k", errors, risks, risk_weight=0.50)

            t_to_m = val / sub.mass_kg
            self._check_limit(sub, "thrust_to_mass_kn_per_kg", t_to_m, "capability.value", errors, risks, risk_weight=0.55)

        elif sub.category == "tank":
            dry_frac = sub.mass_kg / val
            self._check_limit(sub, "dry_mass_fraction", dry_frac, "mass_kg", errors, risks, risk_weight=0.50)
            stress = float(cap.get("structural_stress_mpa", 300.0))
            self._check_limit(
                sub,
                "structural_stress_mpa",
                stress,
                "capability.structural_stress_mpa",
                errors,
                risks,
                limit_category="structural_plate",
                risk_weight=0.45,
            )

        elif sub.category == "radiator":
            temp_k = float(cap.get("operating_temp_k", 0.0))
            emissivity = float(cap.get("emissivity", 0.85))
            if temp_k <= 200.0:
                errors.append(
                    ValidationErrorItem("capability.operating_temp_k", "invalid_temp", "Radiator operating_temp_k must be > 200 K.", "Provide realistic radiator temperature in Kelvin.")
                )
                return
            if not (0.1 <= emissivity <= 0.92):
                errors.append(
                    ValidationErrorItem(
                        "capability.emissivity",
                        "invalid_emissivity",
                        f"Emissivity {emissivity} outside physical radiator range [0.1, 0.92].",
                        "Set capability.emissivity in [0.1, 0.92].",
                        [0.1, 0.92],
                        emissivity,
                    )
                )
                return

            self._check_limit(sub, "operating_temp_k", temp_k, "capability.operating_temp_k", errors, risks, risk_weight=0.50)
            # Stefan-Boltzmann physical bound: Q (kW) <= 2 * eps * sigma * A * T^4 / 1000
            # Required minimum radiating area A_min (one-sided panel, two radiating faces):
            flux_kw_per_m2 = 2.0 * emissivity * STEFAN_BOLTZMANN * (temp_k ** 4) / 1000.0
            required_area_m2 = val / max(1e-9, flux_kw_per_m2)
            implied_areal_mass = sub.mass_kg / required_area_m2
            areal_lim = get_limit("radiator", "areal_mass_kg_per_m2", sub.year)
            if areal_lim is not None:
                if areal_lim.check_violation(implied_areal_mass):
                    min_mass = required_area_m2 * areal_lim.hard_limit
                    errors.append(
                        ValidationErrorItem(
                            field="capability.value",
                            code="stefan_boltzmann_violation",
                            message=(
                                f"Rejecting {val:.1f} kW at {temp_k:.0f} K (eps={emissivity:.2f}) requires >= "
                                f"{required_area_m2:.1f} m^2, implying {implied_areal_mass:.2f} kg/m^2 < decade floor "
                                f"{areal_lim.hard_limit:.2f} kg/m^2 ({areal_lim.provenance}: {areal_lim.source})."
                            ),
                            hint=f"Increase radiator mass_kg to >= {min_mass:.1f} kg, raise operating_temp_k, or lower heat_rejection_kw.",
                            limit_value=areal_lim.hard_limit,
                            submitted_value=round(implied_areal_mass, 3),
                        )
                    )
                else:
                    r = areal_lim.risk_ratio(implied_areal_mass)
                    if r > 0:
                        risks.append((f"radiator_thin_panels({r:.2f})", r * 0.50))

        elif sub.category == "water_recycler":
            rec = float(cap.get("recovery_fraction", 0.0))
            if not (0.5 <= rec <= 1.0):
                errors.append(
                    ValidationErrorItem("capability.recovery_fraction", "invalid_recovery", "recovery_fraction must be in [0.5, 1.0].", "Set realistic recovery_fraction (e.g., 0.94-0.98).")
                )
            else:
                self._check_limit(sub, "recovery_fraction", rec, "capability.recovery_fraction", errors, risks, risk_weight=0.50)
            mass_per_l = sub.mass_kg / val
            self._check_limit(sub, "mass_per_l_day_kg", mass_per_l, "mass_kg", errors, risks, risk_weight=0.40)

        elif sub.category == "scrubber_rack":
            mass_per_crew = sub.mass_kg / val
            self._check_limit(sub, "mass_per_crew_kg", mass_per_crew, "mass_kg", errors, risks, risk_weight=0.45)

        elif sub.category == "pressure_door":
            area = float(cap.get("opening_area_m2", 2.0))
            if area <= 0:
                errors.append(ValidationErrorItem("capability.opening_area_m2", "non_positive", "opening_area_m2 must be > 0.", "Provide positive opening area in m^2."))
            else:
                mass_ratio = sub.mass_kg / (val * area)
                self._check_limit(sub, "mass_per_kpa_m2", mass_ratio, "mass_kg", errors, risks, risk_weight=0.45)
            stress = float(cap.get("structural_stress_mpa", 300.0))
            self._check_limit(
                sub,
                "structural_stress_mpa",
                stress,
                "capability.structural_stress_mpa",
                errors,
                risks,
                limit_category="structural_plate",
                risk_weight=0.40,
            )

        elif sub.category == "hauling_robot":
            p_to_m = val / sub.mass_kg
            self._check_limit(sub, "payload_to_mass", p_to_m, "capability.value", errors, risks, risk_weight=0.50)

        elif sub.category == "ice_digger":
            if sub.power_in_kw > 0:
                rate_per_kw = val / sub.power_in_kw
                self._check_limit(sub, "excavation_t_day_per_kw", rate_per_kw, "capability.value", errors, risks, risk_weight=0.50)

        elif sub.category == "battery_cells":
            spec_e = val / sub.mass_kg
            self._check_limit(sub, "specific_energy_kwh_per_kg", spec_e, "capability.value", errors, risks, risk_weight=0.55)

        elif sub.category == "bearings_motors":
            ptw = val / sub.mass_kg
            self._check_limit(sub, "power_to_weight_kw_per_kg", ptw, "capability.value", errors, risks, risk_weight=0.45)

        elif sub.category == "structural_plate":
            stress = float(cap.get("structural_stress_mpa", 300.0))
            self._check_limit(sub, "structural_stress_mpa", stress, "capability.structural_stress_mpa", errors, risks, risk_weight=0.45)

        elif sub.category == "chips":
            if sub.power_in_kw > 0:
                tops_per_w = val / (sub.power_in_kw * 1000.0)
                self._check_limit(sub, "tops_per_watt", tops_per_w, "capability.value", errors, risks, risk_weight=0.55)

    def _compute_hidden_reliability(
        self,
        *,
        sub: PartSubmission,
        risk_contributions: list[tuple[str, float]],
        firm_skill_level: float,
        ancestor_exists: bool,
    ) -> HiddenReliability:
        """Deterministically derive true hidden reliability from design aggression, skill, and seed."""
        factors = [name for name, _ in risk_contributions]
        base_risk = sum(weight for _, weight in risk_contributions)

        # Low brochure failure claim relative to complexity increases overpromise risk
        claimed_p = sub.claimed_annual_failure_prob()
        if sub.kind == "module" and claimed_p < 0.015:
            extra = (0.015 - claimed_p) / 0.015 * 0.35
            base_risk += extra
            factors.append(f"optimistic_brochure_failure_claim({claimed_p:.3f})")

        # Under-provisioning upkeep on a module raises wear/failure risk
        if sub.kind == "module" and sub.upkeep_hours_per_year < 12.0:
            extra = (12.0 - sub.upkeep_hours_per_year) / 12.0 * 0.25
            base_risk += extra
            factors.append(f"low_declared_upkeep({sub.upkeep_hours_per_year:.1f}h)")

        # Clean-sheet design without ancestor carries first-article teething risk
        if not ancestor_exists and sub.ancestor_design is None:
            base_risk += 0.12
            factors.append("clean_sheet_no_ancestor")

        # Firm skill mitigates or amplifies execution risk
        skill_clamped = max(0.5, min(1.5, firm_skill_level))
        skill_delta = (1.0 - skill_clamped) * 0.30
        if skill_delta > 0.02:
            factors.append(f"low_firm_skill({skill_clamped:.2f})")
        elif skill_delta < -0.02:
            factors.append(f"high_firm_skill({skill_clamped:.2f})")

        net_risk = max(0.0, base_risk + skill_delta)

        # Seeded deterministic jitter specific to (seed, part_id, year)
        digest = hashlib.sha256(f"{self.seed}:{sub.part_id}:{sub.year}:{sub.maker}".encode()).digest()
        part_seed = int.from_bytes(digest[:8], "big")
        rng = random.Random(part_seed)

        # Conservative designs (net_risk < 0.10) stay close to brochure; risky designs can blow up 2x-4.5x
        if net_risk < 0.10:
            jitter = rng.uniform(0.85, 1.12)
            fail_mult = max(0.75, (1.0 + net_risk * 0.8) * jitter)
            life_mult = min(1.10, max(0.88, 1.0 / (fail_mult ** 0.35)))
            wear_mult = max(0.90, 1.0 + net_risk * 0.4)
        else:
            # Plausible-but-risky: hidden reliability diverges substantially from brochure
            jitter = rng.uniform(0.90, 1.35)
            fail_mult = (1.0 + 2.4 * net_risk + 1.2 * (net_risk ** 2)) * jitter
            life_mult = max(0.40, 1.0 / (1.0 + 0.55 * net_risk))
            wear_mult = 1.0 + 0.9 * net_risk

        true_prob = min(0.85, max(0.001, claimed_p * fail_mult))
        true_life = max(1.0, sub.working_life_years * life_mult)

        return HiddenReliability(
            part_id=sub.part_id,
            risk_score=round(net_risk, 4),
            failure_rate_multiplier=round(fail_mult, 4),
            true_annual_failure_prob=round(true_prob, 5),
            true_working_life_years=round(true_life, 2),
            true_wear_multiplier=round(wear_mult, 4),
            risk_factors=tuple(factors),
        )
