# The Makers: Simulation Rules (Step 1)

This document defines the deterministic rules for `methuselah/makers/`, the stdlib-only simulation engine that generates a history of stock components and modules from company submissions. It contains no model calls, no company characters, and no company names; companies appear only as neutral IDs (such as `firm-a`) assigned to a place and an optional data-driven bloc.

## 1. Places, Components, and Modules

Places are defined as data (`PlaceSpec`), starting with Earth (`earth`) alone. Adding the Moon, Mars, or Ceres later requires only adding place data:

- **Physical and cost fields:** surface gravity (m/s²), delivered launch/transport cost per kg to orbital or remote demand, power cost ($/kWh), local material catalog (unit price, accessibility `0.1–1.0`, annual supply cap), and hourly labour rates by skill (`fabrication`, `electronics`, `propulsion`, `robotics`, `life_support`, `general`).
- **Demand state (`PlaceState`):** annual launches, orbital station crew, industrial/mining throughput (tonnes/yr), and pressurized habitat homes. Tenders emerge from these counts and from the ageing installed base, never from a fixed script.

The initial catalog covers the **12 components** from `docs/parts.md` (`seals_gaskets`, `pumps`, `valves_pipe`, `bearings_motors`, `structural_plate`, `wiring_switchgear`, `heat_exchangers`, `filters_sorbent`, `pressure_glass`, `battery_cells`, `control_boards`, `chips`) and **8 modules** (`main_engine`, `tank`, `radiator`, `scrubber_rack`, `water_recycler`, `pressure_door`, `hauling_robot`, `ice_digger`). Every module must list real component categories (and optional catalog `part_id`s) in its bill of materials.

## 2. Submission Form (`schema_version: "1.0"`)

A firm submits a versioned JSON object for each new or revised component or module:

- **Identity:** `schema_version`, `submission_id`, `part_id`, `kind` (`component` | `module`), `category`, `maker`, `year`, `place_made`, `ancestor_design` (nullable), `description`.
- **Physical & BOM:** `mass_kg`, `bom_materials` (`{material: kg}`), `bom_components` (list of `{category, part_id, qty, unit_mass_kg}`).
- **Power & Thermal:** `power_in_kw`, `power_out_kw`, `waste_heat_kw`.
- **Performance:** `capability` (`metric`, `value`, `unit`, plus category specs such as `isp_s`, `operating_temp_k`, `structural_stress_mpa`, `recovery_fraction`, `pressure_kpa`).
- **Operations & Reliability:** `build_hours_by_skill`, `upkeep_hours_per_year`, `worn_components_per_year`, `working_life_years`, `failure_modes` (`[{mode, annual_prob, severity, repair_hours, spares}]`).
- **Commercial & Interfaces:** `fittings` (`{port_type: standard_id}`), `price`, `licence_terms` (`{mode: proprietary|licensable|open, royalty_rate, upfront_fee, locked_fittings}`).

Validation returns structured errors `(field, code, message, hint, limit_value, submitted_value)` so a company agent can diagnose and revise a rejected submission without guessing.

## 3. Test House and Decade Limits

Every submission passes through the test house before entering the catalog. The test house refuses anything that violates conservation laws or decade limits, and explains why.

### Conservation Checks
1. **Mass balance:** Total BOM mass (`sum(bom_materials) + sum(qty * unit_mass_kg)`) must match `mass_kg` within ±2%. Modules must include all required component categories for their type.
2. **Energy balance:** For powered parts and engines, `power_out_kw + waste_heat_kw` must equal `power_in_kw` within ±2%, with `waste_heat_kw >= 0` and efficiency `power_out_kw / power_in_kw` inside the decade ceiling. For `main_engine`, `power_out_kw` must match jet power $P_{\text{jet}} = \frac{1}{2} F_{\text{kN}} \cdot I_{sp} \cdot g_0$ within ±5%. For passive `radiator` modules, rejected heat must obey the Stefan–Boltzmann bound $Q \le 2\,\varepsilon\,\sigma\,A\,T^4$ ($\varepsilon \le 0.92$) with area $A$ bounded by `mass_kg / min_areal_mass`.
3. **Structural & pressure bounds:** Pressurized `tank` and `pressure_door` modules must carry enough structural mass for their rated pressure and capacity under decade strength limits; `tank` dry mass cannot fall below its decade propellant-mass-fraction floor.

### Decade Limits and Provenance
Limits step forward each decade (`2030`, `2040`, `2050`, `2060+`). Every limit records whether it is **sourced** (from `docs/research/checks/`) or an **assumption** with an explicit `[low, high]` range:

| Limit | 2030 | 2040 | 2050 | Provenance & Range |
|---|---:|---:|---:|---|
| Chemical `main_engine` max $I_{sp}$ | 467 s | 470 s | 475 s | Sourced: Goebel 2nd Ed. Table 1-1 (`checks/ships.md`: 440–467 s) |
| Electric / NTP `main_engine` max $I_{sp}$ | 3,200 s | 4,190 s | 4,500 s | Sourced: Goebel & NASA MTAS (`checks/ships.md`: 2,600–4,190 s flight; NTP 870–950 s from 2040) |
| `water_recycler` max recovery fraction | 0.980 | 0.985 | 0.990 | Sourced: NASA ISS BPA milestone (`checks/life.md`: 0.93–0.98) |
| `radiator` max operating temperature | 550 K | 650 K | 750 K | Sourced/assumption: `checks/ships.md` Brayton radiator `500–650 K` (`[500, 800] K`) |
| `radiator` min areal mass (two-sided) | 6.0 kg/m² | 4.5 kg/m² | 3.5 kg/m² | Assumption: deployable space radiator panels (`[3.0, 9.0]` kg/m²) |
| `hauling_robot` max working life | 15 yr | 17 yr | 20 yr | Sourced: IFR World Robotics 2026 (`checks/work.md`: 12–15 yr service life) |
| `hauling_robot` min power per payload | 1.0 kW | 0.8 kW | 0.6 kW | Sourced: RoboDK/FANUC (`checks/work.md`: 1–5 kW industrial robot) |
| `battery_cells` max specific energy | 0.30 kWh/kg | 0.45 kWh/kg | 0.60 kWh/kg | Assumption: aerospace Li-ion / solid-state (`[0.25, 0.70]` kWh/kg) |
| `structural_plate` max working stress | 500 MPa | 620 MPa | 750 MPa | Assumption: Al-Li / Ti / composite aerospace structures (`[400, 900]` MPa) |
| `pumps` / `bearings_motors` max efficiency | 0.88 | 0.90 | 0.92 | Assumption: industrial/flight rotating machinery (`[0.80, 0.94]`) |
| `scrubber_rack` min mass per crew | 25 kg/crew | 20 kg/crew | 16 kg/crew | Assumption: scaled from ISS CDRA/ECLSS racks (`[15, 40]` kg/crew) |
| `ice_digger` max output per kW | 0.50 t/d/kW | 0.70 t/d/kW | 0.95 t/d/kW | Assumption: permafrost cutting in stiff ice-rock (`checks/ceres.md`, `[0.3, 1.2]`) |

### Hidden True Reliability
Every limit defines a **safe threshold** (typically 80% of the hard decade ceiling). A submission inside the hard limit passes, but pushing into the risky band (80–100%), claiming unusually long life with low upkeep/spares, or shipping a brand-new design without an ancestor or high firm skill induces a **hidden reliability gap**: the true annual failure rate rises (and true working life shrinks) relative to the brochure claim, determined deterministically from the design's risk score and the simulation seed. The hidden truth is never shown to firms or buyers; it reveals itself only as installed units accumulate operating years, triggering real failures, spares consumption, warranty/recall penalties (when realized failures exceed 2× brochure claims), and track-record erosion.

## 4. Firm Books, Capacity, Learning, and Reconciliation

Each firm maintains a stock-flow-consistent ledger: `cash`, `debt`, `plant` (capacity lines per category plus in-progress construction projects), `workers` by skill, `skills` proficiency, `patents`, `stock` (raw materials, components, finished modules), and its own `installed_base`.

- **Capacity takes time and money:** Expanding annual production capacity in a category costs upfront capex per unit of capacity and takes 1–3 years to come online (1 yr for simple mechanical components, 2 yr for modules/robotics, 3 yr for `chips` and `main_engine`). Existing plant incurs fixed annual overhead and depreciates linearly.
- **Wright's Law learning curve:** Cumulative volume $N$ of a design family lowers build hours per unit via $h(N) = h_0 \cdot \max(0.40,\, N^{\log_2 b})$ with default progress ratio $b = 0.85$ (assumption, range `[0.80, 0.92]`). Licensed production inherits 50% of the licensor's cumulative volume; unassisted copies after patent expiry inherit 20%.
- **Reconciliation invariants (checked every year):**
  1. *Money:* `cash_end == cash_start + inflows - outflows` for every firm, and every transaction reconciles across counterparties.
  2. *Materials:* `materials_end == materials_start + bought - consumed` per firm and material, with no negative inventory.
  3. *Units:* `stock_end == stock_start + produced + bought - sold_primary - sold_spares - consumed_in_bom - scrapped` per part, and `installed_end == installed_start + installed - retired - catastrophic_losses`.

## 5. Tenders and Buyer Choice

Each year, place state generates primary tenders (new launches, station expansion, mines/testbeds, habitats) while the ageing installed base generates replacement and spares tenders. Each tender specifies `place_id`, `category`, `quantity`, `min_capability`, `buyer_type`, `buyer_bloc`, `preferred_fittings`, `budget_per_unit`, `eval_years`, `delivery_destination` (`surface` or `orbit`), and `credit_sensitivity`.

Buyers filter eligible bids (passed test house, meets minimum capability, maker has available capacity/stock, not barred by active political sanctions) and rank them by **effective total cost per unit of capability**:

$$\text{Score} = \text{Price} + m \cdot c_{\text{delivery}} + T_{\text{eval}} \cdot \left(h_{\text{upkeep}} w + c_{\text{spares}} + P_{\text{in}} h_{\text{op}} c_{\text{power}} + c_{\text{expected\_fail}}\right) + c_{\text{fitting\_mismatch}} + c_{\text{tariff}} - b_{\text{credit}}$$

- **Track record:** Buyers estimate failure risk using a Bayesian blend of the brochure failure rate and observed field failure history for that part and maker. Unknown new designs carry a small unproven-design uncertainty penalty; proven reliable parts earn a discount; parts with real field failures are heavily penalized.
- **Fittings lock-in:** Mismatching a buyer's installed fittings adds an explicit adapter/dual-spares surcharge (default 12–22% of unit price), allowing an older or heavier compatible product to beat a superior incompatible rival.
- **Credit & politics:** Liquidity-tight buyers reward supplier credit terms; bloc tariffs or export restrictions penalize or bar cross-bloc bids when active.
- **Allocation & determinism:** Orders go to the lowest-scoring eligible bid up to its available annual capacity, spilling remaining volume to the next best bid. Small bounded evaluation variance (±2%) uses a seeded PRNG keyed by `(seed, year, tender_id)`, making outcomes strictly deterministic for a given seed and set of submissions.

## 6. Rounds, Events, Patents, and Corporate Actions

History runs in **10-year rounds** from `2030` (`2030–2039`, `2040–2049`, `2050–2059`, ...), each executed in **10 yearly steps**:

1. **Outside events (`docs/history.md`):** Loaded as dated data (`WorldEvent`). Examples: *Second Space Race* (2032, raises launch and station growth), *AI Desk-Work Displacement* (2038, shifts labour rates and lifts robotics demand), *USNA Formation* (2044, aligns bloc trade and lifts orbital infrastructure), *Ageing Labour Squeeze* (2054, raises Earth labour rates and automation demand). Events change needs, costs, or tariffs—never chosen winners.
2. **Patents:** Proprietary designs receive patent protection for `patent_term_years` (default `20` years, configurable). Once expired, any firm may legally copy the design (producing a descendant part) at lower R&D cost. Before expiry, owners may license a design for an upfront fee plus per-unit royalty.
3. **Mergers, buyouts, defaults, and closures:** A firm may voluntarily close, merge with a consenting partner, or bid to acquire a distressed or consenting firm's plant, stock, and patents. A firm whose cash falls below zero beyond its credit limit defaults: its debt is restructured if assets cover obligations, or it enters liquidation and closes, leaving its installed base as orphan hardware needing third-party spares.

## 7. Private Briefs, Answer Format, Replay, and Outputs

At the start of each round, the engine emits one **private brief** (`schema_version: "1.0"`) per live firm containing only:
- Own books (cash, debt, plant, workers, skills, patents, stock, own installed base).
- Own history (past submissions, test-house refusal errors, past bids/sales).
- Public news (world events, patent expiries, public recalls/failure advisories, firm closures/mergers, category average market prices).
- Open tenders and place outlook.

No firm's brief contains any other firm's cash, debt, costs, margins, private bids, or any part's hidden true reliability. Each firm responds with a versioned JSON **answer** (`FirmAnswer`) listing designs, price changes, capacity investments, hiring, R&D, licensing/copying, and corporate actions. Saving `(config, seed, answers)` makes the entire multi-round history **strictly replayable**.

Simulation outputs comprise: (1) **catalog**, (2) **price history**, (3) **inter-place dependence**, (4) **installed base by age** (including orphan-part flags), and (5) a **causal chronicle** recording what happened each year and why.
