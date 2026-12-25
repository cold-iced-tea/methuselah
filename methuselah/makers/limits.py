"""Decade engineering limits with explicit sources or honest assumption ranges."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DecadeLimit:
    """One physical or engineering bound for a decade."""

    category: str
    metric: str
    unit: str
    decade: int
    direction: str  # "max" (submitted <= hard_limit) or "min" (submitted >= hard_limit)
    hard_limit: float
    safe_limit: float  # crossing safe_limit toward hard_limit incurs hidden reliability risk
    provenance: str  # "sourced" | "assumption"
    source: str
    range_low: float
    range_high: float

    def check_violation(self, value: float) -> bool:
        if self.direction == "max":
            return value > self.hard_limit
        return value < self.hard_limit

    def risk_ratio(self, value: float) -> float:
        """Return 0.0 if inside safe_limit, scaling up to 1.0 at hard_limit."""
        if self.direction == "max":
            if value <= self.safe_limit:
                return 0.0
            span = max(1e-9, self.hard_limit - self.safe_limit)
            return min(1.0, (value - self.safe_limit) / span)
        # direction == "min"
        if value >= self.safe_limit:
            return 0.0
        span = max(1e-9, self.safe_limit - self.hard_limit)
        return min(1.0, (self.safe_limit - value) / span)


def _decade_bucket(year: int) -> int:
    if year < 2040:
        return 2030
    if year < 2050:
        return 2040
    if year < 2060:
        return 2050
    return 2060


# Every limit explicitly declares provenance ("sourced" or "assumption") and [range_low, range_high].
DECADE_LIMITS: tuple[DecadeLimit, ...] = (
    # --- Main engine: chemical Isp (Goebel 2nd Ed Table 1-1 via checks/ships.md) ---
    DecadeLimit("main_engine", "chemical_isp_s", "s", 2030, "max", 467.0, 445.0, "sourced", "Goebel, Katz & Mikellides 2nd Ed. Table 1-1 via docs/research/checks/ships.md (LOX/LH2 440-467 s)", 440.0, 467.0),
    DecadeLimit("main_engine", "chemical_isp_s", "s", 2040, "max", 470.0, 452.0, "sourced", "Goebel 2nd Ed. Table 1-1 + minor nozzle expansion improvement (checks/ships.md)", 445.0, 475.0),
    DecadeLimit("main_engine", "chemical_isp_s", "s", 2050, "max", 475.0, 458.0, "assumption", "Near-stoichiometric chemical ceiling for LOX/LH2 (checks/ships.md)", 450.0, 480.0),
    DecadeLimit("main_engine", "chemical_isp_s", "s", 2060, "max", 478.0, 460.0, "assumption", "Physical chemical combustion ceiling for LOX/LH2", 455.0, 482.0),
    # --- Main engine: NTP Isp (NASA MTAS 2023 via checks/ships.md) ---
    DecadeLimit("main_engine", "ntp_isp_s", "s", 2030, "max", 870.0, 800.0, "sourced", "NASA MTAS (2023) solid-core NTP lower flight envelope via checks/ships.md (870-950 s)", 820.0, 900.0),
    DecadeLimit("main_engine", "ntp_isp_s", "s", 2040, "max", 920.0, 860.0, "sourced", "NASA MTAS (2023) 2039 Mars NTP baseline 900 s at 2700 K via checks/ships.md", 870.0, 950.0),
    DecadeLimit("main_engine", "ntp_isp_s", "s", 2050, "max", 960.0, 900.0, "sourced", "NASA MTAS (2023) upper solid-core NTR range via checks/ships.md", 900.0, 1000.0),
    DecadeLimit("main_engine", "ntp_isp_s", "s", 2060, "max", 1020.0, 940.0, "assumption", "Advanced carbide solid-core NTR progression", 920.0, 1100.0),
    # --- Main engine: electric Isp (Goebel 2nd Ed & MTAS via checks/ships.md) ---
    DecadeLimit("main_engine", "electric_isp_s", "s", 2030, "max", 3500.0, 2600.0, "sourced", "Goebel 2nd Ed. NSTAR/Hall flight range (1979-3196 s; MTAS 2600 s) via checks/ships.md", 2000.0, 4190.0),
    DecadeLimit("main_engine", "electric_isp_s", "s", 2040, "max", 4190.0, 3400.0, "sourced", "Goebel 2nd Ed. NEXT-C flight ion upper throttle 4190 s via checks/ships.md", 2600.0, 4500.0),
    DecadeLimit("main_engine", "electric_isp_s", "s", 2050, "max", 4800.0, 3900.0, "assumption", "High-power magnetically shielded Hall/MPD electric progression", 3500.0, 5500.0),
    DecadeLimit("main_engine", "electric_isp_s", "s", 2060, "max", 5500.0, 4400.0, "assumption", "Mature megawatt NEP thruster progression", 4000.0, 6500.0),
    # --- Main engine: thrust-to-weight (kN/kg) ---
    DecadeLimit("main_engine", "thrust_to_mass_kn_per_kg", "kN/kg", 2030, "max", 1.20, 0.85, "assumption", "Flight cryogenic rocket engine T/W (~120:1 upper bound, ~85:1 conservative)", 0.60, 1.50),
    DecadeLimit("main_engine", "thrust_to_mass_kn_per_kg", "kN/kg", 2040, "max", 1.40, 1.00, "assumption", "Additive-manufactured turbopump & chamber T/W progression", 0.80, 1.80),
    DecadeLimit("main_engine", "thrust_to_mass_kn_per_kg", "kN/kg", 2050, "max", 1.60, 1.15, "assumption", "Advanced alloy cryogenic T/W progression", 0.90, 2.00),
    DecadeLimit("main_engine", "thrust_to_mass_kn_per_kg", "kN/kg", 2060, "max", 1.75, 1.25, "assumption", "Mature high-pressure staged-combustion T/W", 1.00, 2.10),
    # --- Main engine: operating temperature (K) ---
    DecadeLimit("main_engine", "operating_temp_k", "K", 2030, "max", 3500.0, 3100.0, "sourced", "Regeneratively cooled chamber / MTAS 2700 K NTR core limit via checks/ships.md", 2700.0, 3600.0),
    DecadeLimit("main_engine", "operating_temp_k", "K", 2040, "max", 3650.0, 3250.0, "assumption", "Improved thermal barrier coatings in regen chambers", 2800.0, 3800.0),
    DecadeLimit("main_engine", "operating_temp_k", "K", 2050, "max", 3800.0, 3400.0, "assumption", "High-temp ceramic matrix composite chambers", 3000.0, 4000.0),
    DecadeLimit("main_engine", "operating_temp_k", "K", 2060, "max", 3900.0, 3500.0, "assumption", "Refractory composite combustion limits", 3100.0, 4100.0),
    # --- Main engine: efficiency ---
    DecadeLimit("main_engine", "efficiency", "fraction", 2030, "max", 0.82, 0.72, "assumption", "Propulsion thermal/electrical conversion efficiency ceiling", 0.60, 0.86),
    DecadeLimit("main_engine", "efficiency", "fraction", 2040, "max", 0.85, 0.75, "assumption", "Propulsion conversion efficiency progression", 0.65, 0.88),
    DecadeLimit("main_engine", "efficiency", "fraction", 2050, "max", 0.88, 0.78, "assumption", "Propulsion conversion efficiency progression", 0.70, 0.90),
    DecadeLimit("main_engine", "efficiency", "fraction", 2060, "max", 0.90, 0.80, "assumption", "Propulsion conversion efficiency ceiling", 0.72, 0.92),
    # --- Tank: dry mass fraction (mass_kg / capacity_kg) ---
    DecadeLimit("tank", "dry_mass_fraction", "kg/kg", 2030, "min", 0.055, 0.085, "sourced", "NASA MTAS tankage ratios (~5-8% dense propellant; LH2 heavier) via checks/ships.md", 0.045, 0.25),
    DecadeLimit("tank", "dry_mass_fraction", "kg/kg", 2040, "min", 0.048, 0.075, "assumption", "Composite overwrapped cryo tankage progression", 0.040, 0.20),
    DecadeLimit("tank", "dry_mass_fraction", "kg/kg", 2050, "min", 0.042, 0.065, "assumption", "Thin-liner carbon composite cryo tankage", 0.035, 0.18),
    DecadeLimit("tank", "dry_mass_fraction", "kg/kg", 2060, "min", 0.038, 0.060, "assumption", "Mature ultra-light tankage floor", 0.032, 0.15),
    # --- Structural stress (tank, pressure_door, structural_plate) ---
    DecadeLimit("structural_plate", "structural_stress_mpa", "MPa", 2030, "max", 520.0, 410.0, "assumption", "Al-Li / Ti aerospace plate allowable working stress with safety factor", 350.0, 650.0),
    DecadeLimit("structural_plate", "structural_stress_mpa", "MPa", 2040, "max", 640.0, 500.0, "assumption", "Aerospace composite & advanced Ti plate allowable stress", 450.0, 780.0),
    DecadeLimit("structural_plate", "structural_stress_mpa", "MPa", 2050, "max", 760.0, 600.0, "assumption", "Carbon-matrix & nano-alloy structural plate allowable stress", 550.0, 900.0),
    DecadeLimit("structural_plate", "structural_stress_mpa", "MPa", 2060, "max", 850.0, 680.0, "assumption", "High-strength orbital structural alloys", 620.0, 1000.0),
    # --- Radiator: operating temp & areal mass (Stefan-Boltzmann via checks/ships.md) ---
    DecadeLimit("radiator", "operating_temp_k", "K", 2030, "max", 550.0, 460.0, "sourced", "Space Brayton/pumped-loop radiator range (500-650 K) via checks/ships.md", 400.0, 600.0),
    DecadeLimit("radiator", "operating_temp_k", "K", 2040, "max", 650.0, 540.0, "sourced", "High-temp space Brayton radiator (650 K reference) via checks/ships.md", 500.0, 720.0),
    DecadeLimit("radiator", "operating_temp_k", "K", 2050, "max", 750.0, 630.0, "assumption", "Liquid-metal heat-pipe space radiator progression", 600.0, 850.0),
    DecadeLimit("radiator", "operating_temp_k", "K", 2060, "max", 850.0, 720.0, "assumption", "Refractory liquid-metal radiator progression", 680.0, 950.0),
    DecadeLimit("radiator", "areal_mass_kg_per_m2", "kg/m2", 2030, "min", 6.0, 8.5, "assumption", "Deployable space radiator panel mass per m2", 4.5, 11.0),
    DecadeLimit("radiator", "areal_mass_kg_per_m2", "kg/m2", 2040, "min", 4.5, 6.5, "assumption", "Composite heat-pipe space radiator areal mass", 3.5, 8.5),
    DecadeLimit("radiator", "areal_mass_kg_per_m2", "kg/m2", 2050, "min", 3.5, 5.2, "assumption", "Thin-fin carbon-carbon radiator panels", 2.8, 7.0),
    DecadeLimit("radiator", "areal_mass_kg_per_m2", "kg/m2", 2060, "min", 3.0, 4.5, "assumption", "Advanced lightweight radiator panels", 2.4, 6.0),
    # --- Water recycler: recovery fraction (NASA ISS BPA via checks/life.md) ---
    DecadeLimit("water_recycler", "recovery_fraction", "fraction", 2030, "max", 0.980, 0.950, "sourced", "NASA ISS WRS + Brine Processor Assembly 98% (93-94% pre-BPA) via checks/life.md", 0.930, 0.985),
    DecadeLimit("water_recycler", "recovery_fraction", "fraction", 2040, "max", 0.986, 0.965, "assumption", "Improved brine distillation and membrane recovery", 0.960, 0.990),
    DecadeLimit("water_recycler", "recovery_fraction", "fraction", 2050, "max", 0.991, 0.975, "assumption", "Near-closed catalytic water loop", 0.970, 0.994),
    DecadeLimit("water_recycler", "recovery_fraction", "fraction", 2060, "max", 0.994, 0.980, "assumption", "Mature closed-loop habitat water recovery", 0.975, 0.996),
    DecadeLimit("water_recycler", "mass_per_l_day_kg", "kg/(L/day)", 2030, "min", 1.2, 2.0, "assumption", "Compact closed-loop water recovery rack mass per L/day", 0.8, 3.0),
    DecadeLimit("water_recycler", "mass_per_l_day_kg", "kg/(L/day)", 2040, "min", 0.9, 1.6, "assumption", "Next-gen water recovery specific mass", 0.6, 2.4),
    DecadeLimit("water_recycler", "mass_per_l_day_kg", "kg/(L/day)", 2050, "min", 0.7, 1.3, "assumption", "Mature habitat water recovery specific mass", 0.5, 2.0),
    DecadeLimit("water_recycler", "mass_per_l_day_kg", "kg/(L/day)", 2060, "min", 0.6, 1.1, "assumption", "High-throughput water recovery specific mass", 0.4, 1.8),
    # --- Scrubber rack: mass per crew (scaled from ISS CDRA/BVAD via checks/life.md) ---
    DecadeLimit("scrubber_rack", "mass_per_crew_kg", "kg/crew", 2030, "min", 25.0, 38.0, "assumption", "Scaled from ISS CDRA rack mass (~150-250 kg for 4-6 crew; checks/life.md)", 18.0, 45.0),
    DecadeLimit("scrubber_rack", "mass_per_crew_kg", "kg/crew", 2040, "min", 20.0, 32.0, "assumption", "Solid-amine continuous CO2 scrubber progression", 15.0, 38.0),
    DecadeLimit("scrubber_rack", "mass_per_crew_kg", "kg/crew", 2050, "min", 16.0, 26.0, "assumption", "Compact regenerative CO2 scrubber progression", 12.0, 32.0),
    DecadeLimit("scrubber_rack", "mass_per_crew_kg", "kg/crew", 2060, "min", 14.0, 22.0, "assumption", "Mature closed-habitat air revitalization", 10.0, 28.0),
    # --- Pressure door: min mass per (area * pressure) ---
    DecadeLimit("pressure_door", "mass_per_kpa_m2", "kg/(kPa*m2)", 2030, "min", 0.80, 1.25, "assumption", "Aerospace bulkhead hatch structural mass per kPa*m2 (101 kPa, ~2 m2 -> >=160 kg)", 0.60, 1.80),
    DecadeLimit("pressure_door", "mass_per_kpa_m2", "kg/(kPa*m2)", 2040, "min", 0.68, 1.05, "assumption", "Composite-reinforced pressure hatch progression", 0.50, 1.50),
    DecadeLimit("pressure_door", "mass_per_kpa_m2", "kg/(kPa*m2)", 2050, "min", 0.58, 0.90, "assumption", "Lightweight orbital pressure hatch progression", 0.45, 1.30),
    DecadeLimit("pressure_door", "mass_per_kpa_m2", "kg/(kPa*m2)", 2060, "min", 0.52, 0.82, "assumption", "Mature composite hatch floor", 0.40, 1.15),
    # --- Hauling robot: service life & payload-to-mass (IFR 2026 & RoboDK via checks/work.md) ---
    DecadeLimit("hauling_robot", "working_life_years", "years", 2030, "max", 15.0, 12.0, "sourced", "IFR World Robotics 2026 (12 yr operational stock; ~15 yr UNECE study) via checks/work.md", 10.0, 16.0),
    DecadeLimit("hauling_robot", "working_life_years", "years", 2040, "max", 18.0, 14.0, "assumption", "Modular sealed-actuator industrial robot longevity", 12.0, 20.0),
    DecadeLimit("hauling_robot", "working_life_years", "years", 2050, "max", 22.0, 17.0, "assumption", "Self-diagnosing long-life industrial robots", 15.0, 25.0),
    DecadeLimit("hauling_robot", "working_life_years", "years", 2060, "max", 25.0, 19.0, "assumption", "Mature long-service space/industrial robots", 18.0, 28.0),
    DecadeLimit("hauling_robot", "payload_to_mass", "kg/kg", 2030, "max", 1.80, 1.20, "assumption", "Mobile/industrial hauling robot payload-to-kerb-mass ratio", 0.80, 2.20),
    DecadeLimit("hauling_robot", "payload_to_mass", "kg/kg", 2040, "max", 2.20, 1.50, "assumption", "Higher torque-density actuator hauling robots", 1.00, 2.60),
    DecadeLimit("hauling_robot", "payload_to_mass", "kg/kg", 2050, "max", 2.60, 1.80, "assumption", "Lightweight composite frame hauling robots", 1.20, 3.00),
    DecadeLimit("hauling_robot", "payload_to_mass", "kg/kg", 2060, "max", 2.90, 2.00, "assumption", "Mature high-payload mobile robots", 1.40, 3.40),
    # --- Ice digger: excavation rate per kW (permafrost stiffness via checks/ceres.md) ---
    DecadeLimit("ice_digger", "excavation_t_day_per_kw", "t/day/kW", 2030, "max", 0.50, 0.35, "assumption", "Mechanical cutting/thermal assist in hard cryo-permafrost (checks/ceres.md)", 0.25, 0.70),
    DecadeLimit("ice_digger", "excavation_t_day_per_kw", "t/day/kW", 2040, "max", 0.70, 0.48, "assumption", "Improved carbide cutterheads & cryo-augers", 0.35, 0.90),
    DecadeLimit("ice_digger", "excavation_t_day_per_kw", "t/day/kW", 2050, "max", 0.95, 0.65, "assumption", "Automated rotary cryo-excavators", 0.50, 1.20),
    DecadeLimit("ice_digger", "excavation_t_day_per_kw", "t/day/kW", 2060, "max", 1.15, 0.80, "assumption", "Mature industrial ice-mining rigs", 0.60, 1.40),
    # --- Components: battery cells, pumps, motors, chips, general efficiency ---
    DecadeLimit("battery_cells", "specific_energy_kwh_per_kg", "kWh/kg", 2030, "max", 0.35, 0.27, "assumption", "Aerospace Li-ion pack/cell specific energy", 0.24, 0.40),
    DecadeLimit("battery_cells", "specific_energy_kwh_per_kg", "kWh/kg", 2040, "max", 0.48, 0.36, "assumption", "Solid-state / Li-metal aerospace cells", 0.32, 0.55),
    DecadeLimit("battery_cells", "specific_energy_kwh_per_kg", "kWh/kg", 2050, "max", 0.62, 0.46, "assumption", "Li-S / advanced solid-state cells", 0.42, 0.72),
    DecadeLimit("battery_cells", "specific_energy_kwh_per_kg", "kWh/kg", 2060, "max", 0.72, 0.54, "assumption", "High-energy electrochemical storage ceiling", 0.50, 0.85),
    DecadeLimit("pumps", "efficiency", "fraction", 2030, "max", 0.88, 0.78, "assumption", "Aerospace/industrial centrifugal & positive-displacement pump efficiency", 0.70, 0.90),
    DecadeLimit("pumps", "efficiency", "fraction", 2040, "max", 0.90, 0.81, "assumption", "Precision-machined impeller pump efficiency", 0.75, 0.92),
    DecadeLimit("pumps", "efficiency", "fraction", 2050, "max", 0.92, 0.84, "assumption", "Magnetic-bearing low-loss pump efficiency", 0.78, 0.94),
    DecadeLimit("pumps", "efficiency", "fraction", 2060, "max", 0.93, 0.85, "assumption", "Near-ideal fluid pump efficiency", 0.80, 0.95),
    DecadeLimit("bearings_motors", "efficiency", "fraction", 2030, "max", 0.93, 0.86, "assumption", "Permanent-magnet brushless aerospace motor efficiency", 0.82, 0.95),
    DecadeLimit("bearings_motors", "efficiency", "fraction", 2040, "max", 0.95, 0.88, "assumption", "High-efficiency brushless motor & ceramic bearing progression", 0.85, 0.96),
    DecadeLimit("bearings_motors", "efficiency", "fraction", 2050, "max", 0.96, 0.90, "assumption", "Cryo/low-loss motor efficiency", 0.88, 0.97),
    DecadeLimit("bearings_motors", "efficiency", "fraction", 2060, "max", 0.97, 0.91, "assumption", "Mature high-efficiency electric drive", 0.89, 0.98),
    DecadeLimit("bearings_motors", "power_to_weight_kw_per_kg", "kW/kg", 2030, "max", 6.0, 4.0, "assumption", "Continuous aerospace electric motor power density", 3.0, 8.0),
    DecadeLimit("bearings_motors", "power_to_weight_kw_per_kg", "kW/kg", 2040, "max", 8.5, 5.8, "assumption", "Axial-flux high-density electric motors", 4.5, 11.0),
    DecadeLimit("bearings_motors", "power_to_weight_kw_per_kg", "kW/kg", 2050, "max", 11.0, 7.5, "assumption", "Advanced axial-flux/cryo motors", 6.0, 14.0),
    DecadeLimit("bearings_motors", "power_to_weight_kw_per_kg", "kW/kg", 2060, "max", 13.0, 9.0, "assumption", "Mature high-power-density drives", 7.0, 16.0),
    DecadeLimit("chips", "tops_per_watt", "TOPS/W", 2030, "max", 15.0, 8.0, "assumption", "Rad-tolerant space/industrial AI & control silicon (below terrestrial peak due to rad-hardening)", 4.0, 25.0),
    DecadeLimit("chips", "tops_per_watt", "TOPS/W", 2040, "max", 45.0, 25.0, "assumption", "Sub-2nm rad-tolerant chiplet progression", 15.0, 70.0),
    DecadeLimit("chips", "tops_per_watt", "TOPS/W", 2050, "max", 120.0, 70.0, "assumption", "3D-stacked photonic/rad-hard compute progression", 40.0, 180.0),
    DecadeLimit("chips", "tops_per_watt", "TOPS/W", 2060, "max", 250.0, 140.0, "assumption", "Mature radiation-tolerant neuromorphic/photonic chips", 80.0, 350.0),
    # --- Universal ceilings ---
    DecadeLimit("*", "efficiency", "fraction", 2030, "max", 0.96, 0.88, "assumption", "General electrical/mechanical conversion ceiling (Second Law + real losses)", 0.85, 0.98),
    DecadeLimit("*", "efficiency", "fraction", 2040, "max", 0.97, 0.90, "assumption", "General electrical/mechanical conversion ceiling", 0.87, 0.985),
    DecadeLimit("*", "efficiency", "fraction", 2050, "max", 0.975, 0.91, "assumption", "General electrical/mechanical conversion ceiling", 0.88, 0.99),
    DecadeLimit("*", "efficiency", "fraction", 2060, "max", 0.98, 0.92, "assumption", "General electrical/mechanical conversion ceiling", 0.90, 0.99),
    DecadeLimit("*", "working_life_years", "years", 2030, "max", 30.0, 20.0, "assumption", "Maximum credible certified design life in 2030s", 15.0, 35.0),
    DecadeLimit("*", "working_life_years", "years", 2040, "max", 35.0, 24.0, "assumption", "Maximum credible certified design life in 2040s", 20.0, 45.0),
    DecadeLimit("*", "working_life_years", "years", 2050, "max", 45.0, 30.0, "assumption", "Maximum credible certified design life in 2050s", 25.0, 60.0),
    DecadeLimit("*", "working_life_years", "years", 2060, "max", 60.0, 40.0, "assumption", "Long-life industrial/orbital structures progression", 30.0, 80.0),
)

_LIMIT_INDEX: dict[tuple[str, str, int], DecadeLimit] = {
    (lim.category, lim.metric, lim.decade): lim for lim in DECADE_LIMITS
}


def get_limit(category: str, metric: str, year: int) -> DecadeLimit | None:
    """Lookup the decade limit for (category, metric, year), falling back to wildcard '*'."""
    decade = _decade_bucket(year)
    lim = _LIMIT_INDEX.get((category, metric, decade))
    if lim is not None:
        return lim
    return _LIMIT_INDEX.get(("*", metric, decade))


def list_limits_for_decade(year: int) -> list[DecadeLimit]:
    decade = _decade_bucket(year)
    return [lim for lim in DECADE_LIMITS if lim.decade == decade]
