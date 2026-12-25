"""Versioned JSON submission and firm-answer schemas with actionable validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .catalog_specs import ALL_CATEGORIES, FITTING_PORTS, MATERIALS, SKILLS

SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class ValidationErrorItem:
    field: str
    code: str
    message: str
    hint: str
    limit_value: Any = None
    submitted_value: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "code": self.code,
            "message": self.message,
            "hint": self.hint,
            "limit_value": self.limit_value,
            "submitted_value": self.submitted_value,
        }


@dataclass(frozen=True)
class BomComponent:
    category: str
    qty: int
    unit_mass_kg: float
    part_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "part_id": self.part_id,
            "qty": self.qty,
            "unit_mass_kg": self.unit_mass_kg,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BomComponent":
        return cls(
            category=str(data["category"]),
            part_id=data.get("part_id"),
            qty=int(data["qty"]),
            unit_mass_kg=float(data["unit_mass_kg"]),
        )


@dataclass(frozen=True)
class FailureMode:
    mode: str
    annual_prob: float
    severity: str  # "minor" | "major" | "catastrophic"
    repair_hours: float
    spares: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "annual_prob": self.annual_prob,
            "severity": self.severity,
            "repair_hours": self.repair_hours,
            "spares": dict(self.spares),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FailureMode":
        return cls(
            mode=str(data["mode"]),
            annual_prob=float(data["annual_prob"]),
            severity=str(data["severity"]),
            repair_hours=float(data["repair_hours"]),
            spares={str(k): int(v) for k, v in data.get("spares", {}).items()},
        )


@dataclass(frozen=True)
class LicenceTerms:
    mode: str  # "proprietary" | "licensable" | "open"
    royalty_rate: float = 0.0
    upfront_fee: float = 0.0
    locked_fittings: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "royalty_rate": self.royalty_rate,
            "upfront_fee": self.upfront_fee,
            "locked_fittings": self.locked_fittings,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LicenceTerms":
        return cls(
            mode=str(data["mode"]),
            royalty_rate=float(data.get("royalty_rate", 0.0)),
            upfront_fee=float(data.get("upfront_fee", 0.0)),
            locked_fittings=bool(data.get("locked_fittings", False)),
        )


@dataclass(frozen=True)
class PartSubmission:
    schema_version: str
    submission_id: str
    part_id: str
    kind: str  # "component" | "module"
    category: str
    maker: str
    year: int
    place_made: str
    mass_kg: float
    bom_materials: dict[str, float]
    bom_components: tuple[BomComponent, ...]
    power_in_kw: float
    power_out_kw: float
    waste_heat_kw: float
    capability: dict[str, Any]
    build_hours_by_skill: dict[str, float]
    upkeep_hours_per_year: float
    worn_components_per_year: dict[str, float]
    working_life_years: float
    failure_modes: tuple[FailureMode, ...]
    fittings: dict[str, str]
    price: float
    licence_terms: LicenceTerms
    ancestor_design: str | None
    description: str

    def claimed_annual_failure_prob(self) -> float:
        """Combined probability of at least one failure mode triggering in a year."""
        survive = 1.0
        for fm in self.failure_modes:
            survive *= max(0.0, 1.0 - fm.annual_prob)
        return max(0.0, min(1.0, 1.0 - survive))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "submission_id": self.submission_id,
            "part_id": self.part_id,
            "kind": self.kind,
            "category": self.category,
            "maker": self.maker,
            "year": self.year,
            "place_made": self.place_made,
            "mass_kg": self.mass_kg,
            "bom_materials": dict(self.bom_materials),
            "bom_components": [c.to_dict() for c in self.bom_components],
            "power_in_kw": self.power_in_kw,
            "power_out_kw": self.power_out_kw,
            "waste_heat_kw": self.waste_heat_kw,
            "capability": dict(self.capability),
            "build_hours_by_skill": dict(self.build_hours_by_skill),
            "upkeep_hours_per_year": self.upkeep_hours_per_year,
            "worn_components_per_year": dict(self.worn_components_per_year),
            "working_life_years": self.working_life_years,
            "failure_modes": [fm.to_dict() for fm in self.failure_modes],
            "fittings": dict(self.fittings),
            "price": self.price,
            "licence_terms": self.licence_terms.to_dict(),
            "ancestor_design": self.ancestor_design,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PartSubmission":
        return cls(
            schema_version=str(data["schema_version"]),
            submission_id=str(data["submission_id"]),
            part_id=str(data["part_id"]),
            kind=str(data["kind"]),
            category=str(data["category"]),
            maker=str(data["maker"]),
            year=int(data["year"]),
            place_made=str(data["place_made"]),
            mass_kg=float(data["mass_kg"]),
            bom_materials={str(k): float(v) for k, v in data.get("bom_materials", {}).items()},
            bom_components=tuple(BomComponent.from_dict(c) for c in data.get("bom_components", ())),
            power_in_kw=float(data["power_in_kw"]),
            power_out_kw=float(data["power_out_kw"]),
            waste_heat_kw=float(data["waste_heat_kw"]),
            capability=dict(data["capability"]),
            build_hours_by_skill={str(k): float(v) for k, v in data.get("build_hours_by_skill", {}).items()},
            upkeep_hours_per_year=float(data["upkeep_hours_per_year"]),
            worn_components_per_year={
                str(k): float(v) for k, v in data.get("worn_components_per_year", {}).items()
            },
            working_life_years=float(data["working_life_years"]),
            failure_modes=tuple(FailureMode.from_dict(f) for f in data.get("failure_modes", ())),
            fittings={str(k): str(v) for k, v in data.get("fittings", {}).items()},
            price=float(data["price"]),
            licence_terms=LicenceTerms.from_dict(data["licence_terms"]),
            ancestor_design=data.get("ancestor_design"),
            description=str(data["description"]),
        )


REQUIRED_SUBMISSION_FIELDS: tuple[str, ...] = (
    "schema_version",
    "submission_id",
    "part_id",
    "kind",
    "category",
    "maker",
    "year",
    "place_made",
    "mass_kg",
    "bom_materials",
    "bom_components",
    "power_in_kw",
    "power_out_kw",
    "waste_heat_kw",
    "capability",
    "build_hours_by_skill",
    "upkeep_hours_per_year",
    "worn_components_per_year",
    "working_life_years",
    "failure_modes",
    "fittings",
    "price",
    "licence_terms",
    "ancestor_design",
    "description",
)


def parse_and_validate_submission_dict(
    raw: dict[str, Any],
    known_places: set[str] | None = None,
) -> tuple[PartSubmission | None, list[ValidationErrorItem]]:
    """Validate raw JSON dict into a PartSubmission with actionable errors."""
    errors: list[ValidationErrorItem] = []

    if not isinstance(raw, dict):
        return None, [
            ValidationErrorItem(
                field="root",
                code="invalid_type",
                message="Submission must be a JSON object.",
                hint="Provide a top-level JSON dictionary matching schema_version 1.0.",
            )
        ]

    for key in REQUIRED_SUBMISSION_FIELDS:
        if key not in raw:
            errors.append(
                ValidationErrorItem(
                    field=key,
                    code="missing_field",
                    message=f"Required field '{key}' is missing.",
                    hint=f"Include '{key}' in the submission JSON.",
                )
            )

    if errors:
        return None, errors

    if raw["schema_version"] != SCHEMA_VERSION:
        errors.append(
            ValidationErrorItem(
                field="schema_version",
                code="unsupported_schema_version",
                message=f"Unsupported schema_version '{raw['schema_version']}'.",
                hint=f"Set schema_version to '{SCHEMA_VERSION}'.",
                limit_value=SCHEMA_VERSION,
                submitted_value=raw["schema_version"],
            )
        )

    cat = raw["category"]
    if cat not in ALL_CATEGORIES:
        errors.append(
            ValidationErrorItem(
                field="category",
                code="unknown_category",
                message=f"Unknown category '{cat}'.",
                hint=f"Choose one of: {', '.join(sorted(ALL_CATEGORIES))}.",
                submitted_value=cat,
            )
        )
    else:
        spec = ALL_CATEGORIES[cat]
        if raw["kind"] != spec.kind:
            errors.append(
                ValidationErrorItem(
                    field="kind",
                    code="kind_category_mismatch",
                    message=f"Category '{cat}' is a '{spec.kind}', not '{raw['kind']}'.",
                    hint=f"Set kind to '{spec.kind}'.",
                    limit_value=spec.kind,
                    submitted_value=raw["kind"],
                )
            )

    if known_places is not None and raw["place_made"] not in known_places:
        errors.append(
            ValidationErrorItem(
                field="place_made",
                code="unknown_place",
                message=f"Place '{raw['place_made']}' is not registered.",
                hint=f"Use a registered place: {', '.join(sorted(known_places))}.",
                submitted_value=raw["place_made"],
            )
        )

    try:
        sub = PartSubmission.from_dict(raw)
    except (TypeError, ValueError, KeyError) as exc:
        return None, errors + [
            ValidationErrorItem(
                field="root",
                code="parse_error",
                message=f"Could not parse submission fields: {exc}",
                hint="Check numeric types, nested bom_components, failure_modes, and licence_terms.",
            )
        ]

    errors.extend(validate_submission_form(sub))
    if errors:
        return None, errors
    return sub, []


def validate_submission_form(sub: PartSubmission) -> list[ValidationErrorItem]:
    """Validate field-level structural constraints of a parsed PartSubmission."""
    errors: list[ValidationErrorItem] = []

    if sub.schema_version != SCHEMA_VERSION:
        errors.append(
            ValidationErrorItem(
                field="schema_version",
                code="unsupported_schema_version",
                message=f"Unsupported schema_version '{sub.schema_version}'.",
                hint=f"Set schema_version to '{SCHEMA_VERSION}'.",
                limit_value=SCHEMA_VERSION,
                submitted_value=sub.schema_version,
            )
        )

    if not sub.submission_id.strip():
        errors.append(
            ValidationErrorItem("submission_id", "empty_string", "submission_id cannot be empty.", "Provide a unique submission_id.")
        )
    if not sub.part_id.strip():
        errors.append(
            ValidationErrorItem("part_id", "empty_string", "part_id cannot be empty.", "Provide a non-empty part_id.")
        )
    if not sub.maker.strip():
        errors.append(
            ValidationErrorItem("maker", "empty_string", "maker cannot be empty.", "Set maker to your firm_id.")
        )
    if sub.year < 2030 or sub.year > 2250:
        errors.append(
            ValidationErrorItem(
                "year",
                "year_out_of_range",
                f"Year {sub.year} is outside simulation range [2030, 2250].",
                "Submit a year within the active round.",
                limit_value=[2030, 2250],
                submitted_value=sub.year,
            )
        )
    if sub.mass_kg <= 0:
        errors.append(
            ValidationErrorItem("mass_kg", "non_positive", "mass_kg must be > 0.", "Provide positive physical mass in kg.", 0.0, sub.mass_kg)
        )
    if sub.power_in_kw < 0 or sub.power_out_kw < 0 or sub.waste_heat_kw < 0:
        errors.append(
            ValidationErrorItem(
                "power_in_kw",
                "negative_power",
                "power_in_kw, power_out_kw, and waste_heat_kw must be >= 0.",
                "Use non-negative power and waste heat figures in kW.",
            )
        )
    if sub.price <= 0:
        errors.append(
            ValidationErrorItem("price", "non_positive", "price must be > 0.", "Set a positive unit selling price.", 0.0, sub.price)
        )
    if sub.working_life_years <= 0:
        errors.append(
            ValidationErrorItem(
                "working_life_years",
                "non_positive",
                "working_life_years must be > 0.",
                "Set expected working life in years (> 0).",
                0.0,
                sub.working_life_years,
            )
        )
    if sub.upkeep_hours_per_year < 0:
        errors.append(
            ValidationErrorItem(
                "upkeep_hours_per_year",
                "negative_value",
                "upkeep_hours_per_year must be >= 0.",
                "Set non-negative annual upkeep hours.",
                0.0,
                sub.upkeep_hours_per_year,
            )
        )

    for mat, kg in sub.bom_materials.items():
        if mat not in MATERIALS:
            errors.append(
                ValidationErrorItem(
                    f"bom_materials.{mat}",
                    "unknown_material",
                    f"Unknown material '{mat}'.",
                    f"Allowed materials: {', '.join(MATERIALS)}.",
                    submitted_value=mat,
                )
            )
        elif kg <= 0:
            errors.append(
                ValidationErrorItem(
                    f"bom_materials.{mat}",
                    "non_positive",
                    f"Material '{mat}' mass must be > 0.",
                    "Remove zero entries or set positive kg.",
                    0.0,
                    kg,
                )
            )

    for idx, comp in enumerate(sub.bom_components):
        if comp.category not in ALL_CATEGORIES or ALL_CATEGORIES[comp.category].kind != "component":
            errors.append(
                ValidationErrorItem(
                    f"bom_components[{idx}].category",
                    "invalid_bom_component",
                    f"'{comp.category}' is not a valid component category.",
                    "Reference one of the 12 stock component categories.",
                    submitted_value=comp.category,
                )
            )
        if comp.qty <= 0 or comp.unit_mass_kg <= 0:
            errors.append(
                ValidationErrorItem(
                    f"bom_components[{idx}]",
                    "non_positive",
                    "Component qty and unit_mass_kg must both be > 0.",
                    "Provide positive integer qty and positive unit_mass_kg.",
                )
            )

    if sub.kind == "component" and len(sub.bom_components) > 0:
        errors.append(
            ValidationErrorItem(
                "bom_components",
                "component_has_subcomponents",
                "Components are built from raw materials, not other components.",
                "Move constituent mass into bom_materials and leave bom_components empty.",
            )
        )

    if not sub.build_hours_by_skill:
        errors.append(
            ValidationErrorItem(
                "build_hours_by_skill",
                "empty_build_hours",
                "build_hours_by_skill cannot be empty.",
                f"Specify positive build hours across relevant skills ({', '.join(SKILLS)}).",
            )
        )
    else:
        for sk, hrs in sub.build_hours_by_skill.items():
            if sk not in SKILLS:
                errors.append(
                    ValidationErrorItem(
                        f"build_hours_by_skill.{sk}",
                        "unknown_skill",
                        f"Unknown skill '{sk}'.",
                        f"Allowed skills: {', '.join(SKILLS)}.",
                        submitted_value=sk,
                    )
                )
            elif hrs <= 0:
                errors.append(
                    ValidationErrorItem(
                        f"build_hours_by_skill.{sk}",
                        "non_positive",
                        f"Build hours for skill '{sk}' must be > 0.",
                        "Provide positive build hours.",
                        0.0,
                        hrs,
                    )
                )

    for wcat, qty in sub.worn_components_per_year.items():
        if wcat not in ALL_CATEGORIES or ALL_CATEGORIES[wcat].kind != "component":
            errors.append(
                ValidationErrorItem(
                    f"worn_components_per_year.{wcat}",
                    "unknown_worn_component",
                    f"Worn component '{wcat}' is not a valid component category.",
                    "Use one of the 12 component categories.",
                    submitted_value=wcat,
                )
            )
        elif qty < 0:
            errors.append(
                ValidationErrorItem(
                    f"worn_components_per_year.{wcat}",
                    "negative_value",
                    f"Worn quantity for '{wcat}' cannot be negative.",
                    "Set >= 0.",
                    0.0,
                    qty,
                )
            )

    if not sub.failure_modes:
        errors.append(
            ValidationErrorItem(
                "failure_modes",
                "missing_failure_modes",
                "Every part must declare at least one failure mode.",
                "Add at least one FailureMode with mode, annual_prob, severity, repair_hours, spares.",
            )
        )
    for idx, fm in enumerate(sub.failure_modes):
        if not (0.0 < fm.annual_prob < 1.0):
            errors.append(
                ValidationErrorItem(
                    f"failure_modes[{idx}].annual_prob",
                    "invalid_probability",
                    f"Failure mode '{fm.mode}' annual_prob must be in (0, 1).",
                    "Provide a realistic annual failure probability strictly between 0 and 1.",
                    [0.0, 1.0],
                    fm.annual_prob,
                )
            )
        if fm.severity not in ("minor", "major", "catastrophic"):
            errors.append(
                ValidationErrorItem(
                    f"failure_modes[{idx}].severity",
                    "invalid_severity",
                    f"Invalid severity '{fm.severity}'.",
                    "Use 'minor', 'major', or 'catastrophic'.",
                    submitted_value=fm.severity,
                )
            )
        if fm.repair_hours < 0:
            errors.append(
                ValidationErrorItem(
                    f"failure_modes[{idx}].repair_hours",
                    "negative_value",
                    "repair_hours must be >= 0.",
                    "Set non-negative repair hours.",
                )
            )

    if sub.category in ALL_CATEGORIES:
        spec = ALL_CATEGORIES[sub.category]
        for port in spec.fitting_ports:
            if port not in sub.fittings or not sub.fittings[port].strip():
                errors.append(
                    ValidationErrorItem(
                        f"fittings.{port}",
                        "missing_fitting",
                        f"Category '{sub.category}' requires fitting standard for '{port}'.",
                        f"Declare fittings['{port}'] (e.g., 'iso-std-1' or a proprietary standard).",
                    )
                )
        for port in sub.fittings:
            if port not in FITTING_PORTS:
                errors.append(
                    ValidationErrorItem(
                        f"fittings.{port}",
                        "unknown_fitting_port",
                        f"Unknown fitting port '{port}'.",
                        f"Allowed ports: {', '.join(FITTING_PORTS)}.",
                        submitted_value=port,
                    )
                )

        cap_metric = sub.capability.get("metric")
        cap_val = sub.capability.get("value")
        if cap_metric != spec.capability_metric:
            errors.append(
                ValidationErrorItem(
                    "capability.metric",
                    "wrong_capability_metric",
                    f"Category '{sub.category}' expects capability metric '{spec.capability_metric}', got '{cap_metric}'.",
                    f"Set capability.metric='{spec.capability_metric}' and capability.unit='{spec.capability_unit}'.",
                    limit_value=spec.capability_metric,
                    submitted_value=cap_metric,
                )
            )
        if not isinstance(cap_val, (int, float)) or float(cap_val) <= 0:
            errors.append(
                ValidationErrorItem(
                    "capability.value",
                    "non_positive",
                    "capability.value must be a positive number.",
                    f"Provide positive numeric {spec.capability_metric} in {spec.capability_unit}.",
                    0.0,
                    cap_val,
                )
            )

    if sub.licence_terms.mode not in ("proprietary", "licensable", "open"):
        errors.append(
            ValidationErrorItem(
                "licence_terms.mode",
                "invalid_licence_mode",
                f"Invalid licence mode '{sub.licence_terms.mode}'.",
                "Use 'proprietary', 'licensable', or 'open'.",
                submitted_value=sub.licence_terms.mode,
            )
        )
    if not (0.0 <= sub.licence_terms.royalty_rate <= 0.5):
        errors.append(
            ValidationErrorItem(
                "licence_terms.royalty_rate",
                "royalty_out_of_range",
                "royalty_rate must be between 0.0 and 0.5.",
                "Set royalty_rate in [0.0, 0.5].",
                [0.0, 0.5],
                sub.licence_terms.royalty_rate,
            )
        )
    if sub.licence_terms.upfront_fee < 0:
        errors.append(
            ValidationErrorItem(
                "licence_terms.upfront_fee",
                "negative_value",
                "upfront_fee cannot be negative.",
                "Set upfront_fee >= 0.",
            )
        )

    desc = sub.description.strip()
    if len(desc) < 10 or len(desc) > 400:
        errors.append(
            ValidationErrorItem(
                "description",
                "invalid_description_length",
                f"Description length {len(desc)} must be between 10 and 400 characters.",
                "Write a concise 10-400 character summary of the design.",
                [10, 400],
                len(desc),
            )
        )

    return errors


# --- Firm Answer Schema (one file per firm per round) ---


@dataclass(frozen=True)
class CapacityInvestment:
    year: int
    category: str
    added_annual_units: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "year": self.year,
            "category": self.category,
            "added_annual_units": self.added_annual_units,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CapacityInvestment":
        return cls(
            year=int(data["year"]),
            category=str(data["category"]),
            added_annual_units=int(data["added_annual_units"]),
        )


@dataclass(frozen=True)
class HiringPlan:
    year: int
    skill: str
    delta_workers: int  # positive = hire, negative = lay off

    def to_dict(self) -> dict[str, Any]:
        return {"year": self.year, "skill": self.skill, "delta_workers": self.delta_workers}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HiringPlan":
        return cls(year=int(data["year"]), skill=str(data["skill"]), delta_workers=int(data["delta_workers"]))


@dataclass(frozen=True)
class PriceUpdate:
    year: int
    part_id: str
    new_price: float

    def to_dict(self) -> dict[str, Any]:
        return {"year": self.year, "part_id": self.part_id, "new_price": self.new_price}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PriceUpdate":
        return cls(year=int(data["year"]), part_id=str(data["part_id"]), new_price=float(data["new_price"]))


@dataclass(frozen=True)
class LicenceAction:
    year: int
    action: str  # "license_in" | "copy_design" | "offer_licence"
    source_part_id: str
    new_part_id: str | None = None
    new_price: float | None = None
    royalty_rate: float | None = None
    upfront_fee: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "year": self.year,
            "action": self.action,
            "source_part_id": self.source_part_id,
            "new_part_id": self.new_part_id,
            "new_price": self.new_price,
            "royalty_rate": self.royalty_rate,
            "upfront_fee": self.upfront_fee,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LicenceAction":
        return cls(
            year=int(data["year"]),
            action=str(data["action"]),
            source_part_id=str(data["source_part_id"]),
            new_part_id=data.get("new_part_id"),
            new_price=float(data["new_price"]) if data.get("new_price") is not None else None,
            royalty_rate=float(data["royalty_rate"]) if data.get("royalty_rate") is not None else None,
            upfront_fee=float(data["upfront_fee"]) if data.get("upfront_fee") is not None else None,
        )


@dataclass(frozen=True)
class CorporateAction:
    year: int
    action: str  # "borrow" | "repay" | "acquire" | "merge_propose" | "merge_accept" | "close"
    target_firm: str | None = None
    amount: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "year": self.year,
            "action": self.action,
            "target_firm": self.target_firm,
            "amount": self.amount,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CorporateAction":
        return cls(
            year=int(data["year"]),
            action=str(data["action"]),
            target_firm=data.get("target_firm"),
            amount=float(data.get("amount", 0.0)),
        )


@dataclass(frozen=True)
class FirmAnswer:
    """Complete versioned answer submitted by one firm for a 10-year round."""

    schema_version: str
    firm_id: str
    round_start_year: int
    submissions: tuple[dict[str, Any], ...] = ()  # raw submission dicts so test house can reject bad ones cleanly
    price_updates: tuple[PriceUpdate, ...] = ()
    capacity_investments: tuple[CapacityInvestment, ...] = ()
    hiring_plans: tuple[HiringPlan, ...] = ()
    rd_spend_by_skill: dict[str, float] = field(default_factory=dict)  # annual R&D budget per skill
    credit_months_offered: int = 0  # supplier credit terms offered to buyers (0..36 months)
    licence_actions: tuple[LicenceAction, ...] = ()
    corporate_actions: tuple[CorporateAction, ...] = ()
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "firm_id": self.firm_id,
            "round_start_year": self.round_start_year,
            "submissions": [dict(s) for s in self.submissions],
            "price_updates": [p.to_dict() for p in self.price_updates],
            "capacity_investments": [c.to_dict() for c in self.capacity_investments],
            "hiring_plans": [h.to_dict() for h in self.hiring_plans],
            "rd_spend_by_skill": dict(self.rd_spend_by_skill),
            "credit_months_offered": self.credit_months_offered,
            "licence_actions": [la.to_dict() for la in self.licence_actions],
            "corporate_actions": [ca.to_dict() for ca in self.corporate_actions],
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FirmAnswer":
        if data.get("schema_version") != SCHEMA_VERSION:
            raise ValueError(f"Unsupported FirmAnswer schema_version: {data.get('schema_version')}")
        return cls(
            schema_version=str(data["schema_version"]),
            firm_id=str(data["firm_id"]),
            round_start_year=int(data["round_start_year"]),
            submissions=tuple(dict(s) for s in data.get("submissions", ())),
            price_updates=tuple(PriceUpdate.from_dict(p) for p in data.get("price_updates", ())),
            capacity_investments=tuple(CapacityInvestment.from_dict(c) for c in data.get("capacity_investments", ())),
            hiring_plans=tuple(HiringPlan.from_dict(h) for h in data.get("hiring_plans", ())),
            rd_spend_by_skill={str(k): float(v) for k, v in data.get("rd_spend_by_skill", {}).items()},
            credit_months_offered=int(data.get("credit_months_offered", 0)),
            licence_actions=tuple(LicenceAction.from_dict(la) for la in data.get("licence_actions", ())),
            corporate_actions=tuple(CorporateAction.from_dict(ca) for ca in data.get("corporate_actions", ())),
            notes=str(data.get("notes", "")),
        )
