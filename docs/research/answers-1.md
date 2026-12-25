# Research Answers, Part 1 (Sections 1–4)

Prepared 2026-12-24 for Kash. Everything added for Methuselah is marked **(proposed)**; Kash's words in `docs/history.md` and `docs/world-bible.md` win over everything here.

## Two-minute summary

This file answers the **first half** of the questions in [docs/research-questions.md](../research-questions.md) that [checks/](checks/) and [earth-start.md](earth-start.md) do not already answer: **13 questions across Sections 1–4**. Sections 5–8 (14 unanswered/partial questions) are left for `answers-2.md`. Three questions in Sections 1–4 (`1.2`, `2.2`, `3.4`) are already answered in `checks/` and only cross-referenced below.

**Ten things you should know right away:**

1. **Psyche and Ceres line up only once every 57.5 years.** Vesta and Ceres line up every 17.1 years. Mercury and Ceres line up every 3 months, but cost `24.6 km/s` coplanar (`~25–28 km/s` real 3D). Trade in the Belt really has generational seasons.
2. **A single-stage hydrogen nuclear rocket cannot practically run Earth–Ceres freight.** Even from low Earth orbit, `~10.5 km/s` takes `~70%` propellant and `~24%` heavy `20 K` tanks, leaving `~6%` for engines, structure, and cargo. Bulk Belt cargo has to be nuclear-electric (`NEP`), leaving `~43–75%` for reactor + cargo.
3. **Sensors and controllers break before big steel drums.** On the real ISS (NASA ICES-2025-127), the gas analyzer (`MCA`) fails every **0.93 years**, its sample pump every **1.36 years**, and the urine processor's firmware board every **1.54 years**. Filters and pretreat tanks swap every **42–71 days**.
4. **Mercury's poles hold 20 billion to 1 trillion tonnes of water ice** under 10–30 cm of dark, carbon-rich soil, right beside `9,083 W/m²` of sunlight (6.7× Earth's). Its catch is gravity (`3.70 m/s²`, `4.3 km/s` escape) and brutal `17–25 km/s` transfers to the rest of the system.
5. **Callisto is the outer system's calmest harbor**, with `~0.1 mSv/day` surface radiation (quoted in NASA HOPE summaries; unverified in an opened PDF here) and roughly 50% water ice, but it gets `~50 W/m²` of sunlight (`~3.7%` of Earth's) and sits years away.
6. **Lagrange points are cheap to park at, not free.** Sun–Earth `L1/L2` take `~2–8 m/s/yr`. Earth–Moon `L2` Near-Rectilinear Halo Orbit (`NRHO`) takes as little as `~0.8–1.2 m/s/yr` with precision navigation. They are toll booths, relay stations, and shipyards, not mines.
7. **One person radiates ~144 W of body heat all day** (`73 W` sensible, `71 W` sweat/breath), before counting a single lamp, pump, or computer. On the ISS, hardware and station systems add **~4.7 kWe** continuous per crewmember (and up to 20 kWe peak solar array).
8. **Even a science town in Antarctica is mostly support staff.** At McMurdo (800–1,000 summer, 150–300 winter) and South Pole (150 summer, 50 winter), **roughly 70–80%** of people keep the heat, power, plumbing, galley, and vehicles running. In a 1.5M city, per-capita life-support labor shrinks sharply, but habitats still sit far above Earth's `0.94` municipal water staff per 1,000.
9. **2 rpm is the comfort zone; 3–5.4 rpm is trainable; 10 rpm breaks even pilots.** NASA/Pensacola tests summarized by Hall (2016) found 1 rpm symptom-free, 2 rpm "optimum comfort," 3 rpm easy to adapt to within days, and 10 rpm unadapted after 12 days (though Lackner & DiZio achieved narrow-task adaptation). Human pregnancy and child growth in partial gravity remain **completely untested**.
10. **A 1.5 million city looks like Singapore or Hong Kong — minus what it literally cannot build.** In Hong Kong (2025), only **2.4%** work in manufacturing, **9.2%** in construction, **7.3%** in finance/insurance, **7.2%** in health/social work, and **3.6%** in public administration. An isolated city of 1.5M **cannot** economically make its own leading-edge chips (`$15–20B+` per fab), EUV tools (1 firm on Earth), widebody jet engines (`$5–10B+` R&D), or niche biologics.

---

## Scope: Sections 1–4

| # | Question (short) | Status before this file | In this file? |
|---|---|---|---|
| **1.1** | Routes: Δv, trip time, windows (slow vs fast) | Partial (`checks/ships.md` covers Ceres–Earth/Mars/Vesta) | **Yes** — full 12-route matrix |
| **1.2** | Engine types: thrust, Ve, power, mass, radiator, tested vs paper | Answered in [checks/ships.md](checks/ships.md) | Pointer only |
| **1.3** | Mass shares: propellant, structure, shielding, cargo | Unanswered | **Yes** |
| **1.4** | What wears out first on long flights, frequency, crew hours | Partial (thrusters in `ships.md`; ECLSS partial in `life.md`) | **Yes** — full subsystem ranking |
| **2.1** | Compare 12 settlement sites + forever imports | Unanswered (scattered facts in `checks/ceres.md`) | **Yes** — full 12-place matrix |
| **2.2** | Ceres ice depth, purity, salts, strength, melt energy | Answered in [checks/ceres.md](checks/ceres.md) & [ships.md](checks/ships.md) | Pointer only |
| **2.3** | Economic reason to exist & single paying product per site | Unanswered | **Yes** |
| **2.4** | Lagrange points: stability, station-keeping, best uses | Unanswered (`checks/ceres.md` #23 only flags EM L4/L5 drift) | **Yes** |
| **3.1** | Daily per-person air, water, food, power, heat, area, recovery | Partial (`checks/life.md` misses power & heat rejection) | **Yes** — power/heat + rollup |
| **3.2** | Habitat workers & spares per 1,000; air failure time | Partial (`checks/life.md` has CO₂ times & ISS floor) | **Yes** — city/analog scale |
| **3.3** | Spin rate/radius/g tolerance; growing up in low g | Partial (`checks/life.md`: Brandeis 403 left spin unverified) | **Yes** — Hall 2016 + gaps |
| **3.4** | Shielding thickness (ice/rock) for full life | Answered in [checks/life.md](checks/life.md) (`7.2–7.6 m` ice / `5–8 m` rock) | Pointer only |
| **4.1** | Workers per ton/MW/1,000 residents & change since 1950 | Partial (`checks/work.md` lacks 1950 trend & several sectors) | **Yes** |
| **4.2** | Robot cost, power, life, repair & technicians per fleet | Partial (`checks/work.md` lacks tech ratio & repair source) | **Yes** |
| **4.3** | Industry shares in isolated 1.5M city (SGP, ISL, HKG, co. towns) | Unanswered (only total emp/pop % in `checks/work.md`) | **Yes** — 2025 official APIs |
| **4.4** | Products a 1.5M city cannot make for itself, and why | Unanswered | **Yes** |

*Left for `answers-2.md` (Sections 5–8):* `5.1`, `5.2`, `5.5`, `6.1`, `6.2`, `6.3`, `7.1`, `7.2`, `7.3`, `7.4`, `8.1`, `8.2`, `8.3`, `8.4` (`5.3`, `5.4`, `6.4` are already covered in `checks/money.md` and `checks/societies.md`).

---

## 1. Ships and travel

### 1.1 Routes: Δv, trip time, and launch windows (slow cargo vs fast crew)

**Straight answer:** Coplanar Hohmann transfers give the floor for slow bulk cargo, and real 3D inclination adds **1–3 km/s** on tilted targets (Ceres `10.6°`, Vesta `7.14°`, Mercury `7.0°`). Slow nuclear-electric (`NEP`) freight takes **1–4 years** across the main system. Fast fusion crew liners (`40–80 km/s` exhaust) cut that to **3–8 months** in the inner/middle system, at **2–4× the Δv**.

**Numbers** (heliocentric circular coplanar Hohmann **calculated** from live JPL SBDB & NASA Fact Sheet semi-major axes, 2026; slow/fast trip times **proposed guesses** anchored to [checks/ships.md](checks/ships.md) ranges):

| Route | Window (`yr`) | Hohmann dep + arr (`km/s`) | Hohmann trip (`d`) | Slow NEP cargo (`mo`, est.) | Fast fusion crew (`mo`, est.) | Notes |
|---|---:|---:|---:|---:|---:|---|
| Earth ↔ Moon *(cislunar)* | continuous | `~3.1–3.2` TLI + `~0.8–0.9` LOI | `3–5 d` | `3–6 d` (chem) / `30–90 d` (EP tug) | `2–4 d` | Landing adds `~1.8–2.1 km/s` |
| Earth ↔ Mercury | `0.32 yr` (`116 d`) | `7.53 + 9.61 = 17.14` | `105.5 d` | `8–16 mo` (`22–30 km/s` spiral/3D) | `3–4 mo` (`20–30 km/s`) | High `7.0°` tilt, `e=0.206` |
| Earth ↔ Mars | `2.14 yr` (`25.6 mo`) | `2.94 + 2.65 = 5.59` | `258.9 d` | `10–14 mo` (`~8–12 km/s` 3D) | `3–5 mo` (`15–22 km/s`) | Aerocapture cuts arrival burn |
| Earth ↔ Vesta | `1.38 yr` (`16.5 mo`) | `5.52 + 4.43 = 9.95` | `397.9 d` | `12–18 mo` | `5–7 mo` | `i=7.14°` |
| Earth ↔ Ceres | `1.28 yr` (`15.4 mo`) | `6.32 + 4.86 = 11.18` | `472.2 d` | `12–18 mo` | `6–8 mo` (`19–30 km/s`) | `i=10.59°` ([ships.md](checks/ships.md)) |
| Earth ↔ Jupiter | `1.09 yr` (`13.1 mo`) | `8.79 + 5.64 = 14.44` | `997.9 d` | `36–54 mo` (`3–4.5 yr`) | `12–20 mo` (`20–35 km/s`) | Deep gravity well at Callisto |
| Mercury ↔ Mars | `0.28 yr` (`101 d`) | `12.58 + 8.77 = 21.35` | `170.5 d` | `12–24 mo` | `4–6 mo` | Steep inner-system energy climb |
| Mercury ↔ Ceres | `0.25 yr` (`92 d`) | `15.54 + 9.03 = 24.57` | `361.8 d` | `18–30 mo` | `6–9 mo` | Worst regular trunk line |
| Mars ↔ Vesta | `3.90 yr` (`46.8 mo`) | `2.47 + 2.22 = 4.69` | `494.5 d` | `14–22 mo` | `5–8 mo` | Cheap but rare window |
| Mars ↔ Ceres | `3.18 yr` (`38.2 mo`) | `3.27 + 2.82 = 6.09` | `574.0 d` | `10–17 mo` | `4.5–7 mo` | Matches [ships.md](checks/ships.md) |
| Vesta ↔ Ceres | `17.14 yr` | `0.75 + 0.72 = 1.48` | `750.0 d` | `12–25 mo` (near) / `3+ yr` (far) | `4–8 mo` (near) / `8–13 mo` (far) | `4.93°` rel. tilt adds `1.0–1.6 km/s` |
| Ceres ↔ Psyche | **`57.45 yr`** | `0.25 + 0.24 = 0.49` | `877.2 d` | `20–30 mo` (near) | `6–12 mo` (near) | Only `0.16 AU` apart; drifts across Sun in `~29 yr` |
| Ceres ↔ Jupiter | `7.52 yr` | `2.55 + 2.18 = 4.73` | `1,453.3 d` | `36–48 mo` | `12–18 mo` | `i=10.59°` penalizes Ceres vs Themis |

*Note on Earth–Moon:* `3.1–3.2 km/s` TLI + `~0.8–0.9 km/s` LOI + `~1.8–2.1 km/s` lunar landing are standard textbook values (**unverified** on an opened Apollo PDF here; consistent with `v_esc = 2.38 km/s` from NASA's Moon Fact Sheet).

**Source & short quote:**
- [JPL SBDB: 1 Ceres](https://ssd-api.jpl.nasa.gov/sbdb.api?sstr=1&phys-par=1) (opened): `a = 2.77 AU`, `e = 0.0797`, `i = 10.6 deg`, `per = 1680 d`, `GM = 62.6284 km^3/s^2`.
- [JPL SBDB: 4 Vesta](https://ssd-api.jpl.nasa.gov/sbdb.api?sstr=4&phys-par=1) (opened): `a = 2.36 AU`, `e = 0.0902`, `i = 7.14 deg`, `per = 1330 d`, `GM = 17.2882844 km^3/s^2`.
- [JPL SBDB: 16 Psyche](https://ssd-api.jpl.nasa.gov/sbdb.api?sstr=16&phys-par=1) (opened): `a = 2.93 AU`, `e = 0.135`, `i = 3.1 deg`, `per = 1830 d`, `GM = 1.601 km^3/s^2`.
- [NASA Mercury Fact Sheet](https://nssdc.gsfc.nasa.gov/planetary/factsheet/mercuryfact.html), [Mars](https://nssdc.gsfc.nasa.gov/planetary/factsheet/marsfact.html), [Moon](https://nssdc.gsfc.nasa.gov/planetary/factsheet/moonfact.html), [Venus](https://nssdc.gsfc.nasa.gov/planetary/factsheet/venusfact.html) (opened).
- *What I could not verify:* Exact 3D Lambert minimum-Δv porkchop plots across every eccentricity/node combination, and fusion specific-power limits (no working fusion drive exists).

**How sure:** **High** for Hohmann Δv, trip times, and synodic periods (`±0.1 km/s` coplanar); **Medium** for real 3D penalties (`±1–2 km/s`); **Low / Guess** for 2180 fast fusion trip times (`±30–50%`).

**What it means for the game:** Every corridor has its own trade calendar—Mercury and Earth cycle fast, Mars waits over three years, Vesta waits 17, and Psyche waits nearly a human lifetime (57.5 years) before drifting past Ceres again.

---

### 1.2 Engine types *(already answered)*

Covered in [docs/research/checks/ships.md](checks/ships.md) (Section 3A: `LOX/LH2`, `H2 NTP`, `H2O NTP/STP`, `NEP`, direct-drive fusion, plus `FFRE`/`AFFRE` caveats and radiator math).

---

### 1.3 Share of a loaded ship that is propellant, structure, shielding, and cargo

**Straight answer:** Propellant dominates chemical and hydrogen-nuclear ships (`48–73%`), while bulky `20 K` hydrogen tanks swallow another **`~21–24%`** of an NTP ship. Nuclear-electric (`NEP`) and fusion freighters flip the math: propellant drops to **`10–45%`**, leaving **`37–76%`** combined for cargo, habitat, and ship payload. Deep-space **crewed** ships must also sacrifice **`6–12%`** (or far more for full lifetime GCR burial) to radiation shielding.

**Numbers:**
*Two measured/study-grounded NASA MTAS Mars reference ships (2023, round-trip, unshielded-beyond-hab):*
- **MTAS NEP/Chem Mars (`678 MT`, 760 d):** Propellant **`74.9%`** (`256 MT` Xe + `252 MT` `LOX/LCH4`), dry structure/reactor/radiators/hab/cargo **`25.1%`** (`~170 MT`).
- **MTAS `H2` NTP Mars (`934 MT`, 690 d):** Propellant **`~60.8%`** (`~568 MT LH2`, correcting p. 38's contradictory `~850 MT`), `LH2` tanks **`>21.4%`** (`>200 MT`), engines/structure/hab/cargo **`~17.8%`** (`~166 MT`).

*Single-leg rocket-equation budgets for Methuselah routes (**calculated guesses**, single stage, `v_e`: chem `4.46`, `H2 NTP` `8.83`, `NEP` `30`, fusion `60 km/s`; engine+structure base `4–14%`, tankage `8–10%` of propellant except `35%` for `LH2` NTP):*

| Route & Ship Type | `Δv` (`km/s`) | Propellant | Structure + Engine + Tanks | Shielding | Cargo / Payload |
|---|---:|---:|---:|---:|---:|
| LEO → Moon surface (`LOX/LH2`, 1-stage) | `5.8` | **`72.8%`** | `9.8%` | `1.0%` | **`16.4%`** |
| Earth → Mars (`H2` NTP, MTAS-class leg) | `5.7` | **`47.6%`** | `23.6%` | `2.0%` | **`26.8%`** |
| Earth → Ceres (`H2` NTP, 1-stage LEO) | `10.5` | **`69.6%`** | `24.3%` | `0.0%` | **`6.1%`** *(breaks!)* |
| Earth → Ceres (`NEP` cargo, 12–18 mo) | `15.0` | **`39.3%`** | `17.1%` | `0.0%` | **`43.5%`** |
| Earth → Ceres (`NEP` crew, storm shelter) | `15.0` | **`39.3%`** | `17.1%` | `6.0%` | **`37.5%`** |
| Mars → Ceres (`NEP` cargo, 10–17 mo) | `10.0` | **`28.3%`** | `16.3%` | `0.0%` | **`55.4%`** |
| Vesta → Ceres (`NEP` cargo, near window) | `3.0` | **`9.5%`** | `14.8%` | `0.0%` | **`75.7%`** |
| Ceres → Jupiter (`NEP` cargo, 3–4 yr) | `8.0` | **`23.4%`** | `15.9%` | `0.0%` | **`60.7%`** |
| Earth → Ceres (Fusion liner, ~7 mo) | `28.0` | **`37.3%`** | `15.7%` | `10.0%` | **`37.0%`** |
| Earth → Mars (Fusion liner, ~4 mo) | `18.0` | **`25.9%`** | `14.6%` | `8.0%` | **`51.5%`** |
| Earth → Mercury (Fusion liner, ~4 mo) | `22.0` | **`30.7%`** | `15.1%` | `10.0%` | **`44.2%`** |
| Ceres → Jupiter (Fusion liner, ~1.5 yr) | `20.0` | **`28.3%`** | `14.8%` | `12.0%` | **`44.8%`** |

*Note:* Using water/propellant tanks **as** the crew's storm shelter (`20 g/cm²` ≈ `20 cm` water per NASA-STD-3001) lowers dedicated shielding to `~2–6%`. Full **lifetime GCR shielding** (`7.2–7.6 m` ice, [life.md](checks/life.md)) is far too heavy for a fast liner; ships accept ~`1.8 mSv/day` in transit and rely on buried habitats at each end.

**Source & short quote:**
- [NASA MTAS Report (May 2023)](https://www.govinfo.gov/content/pkg/GOVPUB-NAS-PURL-gpo215649/pdf/GOVPUB-NAS-PURL-gpo215649.pdf) (opened, p. 38 & p. 52): `"934 MT in 1200 x 7000 km Aggregation Orbit"`, `"678 MT in 500 km Circular Aggregation Orbit"`, `"the mass of the propellant required only differs by ~10% (~60,000 kg) but the mass of the tanks required to store those propellants differ by a factor of 7 (more than 200,000 kg)."` (See [ships.md](checks/ships.md) for the p. 38 `~850 MT` typo.)
- [NASA BVAD 2022 Rev 2](https://ntrs.nasa.gov/api/citations/20210024855/downloads/BVAD_2.15.22-final.pdf) (opened, Table 3-16 & 3-19): `"System Power-Mass Penalty 12 kg/kWe"` (reactor only in MTAS: `~12 kg/kWe`; full NEP propulsion `~40 kg/kWe`), thermal control `"30.4 kg/kW"` (Shuttle flow-through) to `"323.9 kg/kW"` (ISS sun-tracking).
- *What I could not verify:* Tank/structure/radiator fractions for a mature 2180 fusion liner (`10%` tankage and `12%` engine/structure are engineering guesses, range `±5–10` percentage points).

**How sure:** **High** on rocket-equation propellant fractions for fixed `Δv`/`v_e` and NASA MTAS baselines; **Low / Guess** on 2180 fusion engine dry mass and cargo shares (`±10–15` percentage points).

**What it means for the game:** Bulk freighters carry half their launch mass in ore or water only if they fly slow electric drives; if a faction wants to arrive fast in a nuclear-thermal ship, it mostly hauls its own hydrogen tanks.

---

### 1.4 What wears out first on a long flight, how often, and crew maintenance hours

**Straight answer:** On real long-duration habitats/spacecraft (ISS), **gas sensors, sampling pumps, firmware boards, catalytic reactors, brine/urine pumps, and electrolyzer domes** fail first — every **0.9 to 3.4 years** per single string — while **urine filters, pretreat tanks, and brine filters** are consumed every **42 to 71 days**. Station-wide routine operations and logistics consume **~24.4 crew-hours/week** combined (`12.8` routine ops + `11.6` logistics), on top of repair wrench-turning.

**Numbers** (all measured ISS fleet data from 2011–2025, per **single hardware string**):

*Top corrective wear-out items (shortest MTBF, NASA ICES-2025-127, 2025):*

| Component | Subsystem | Mass (`kg`) | MTBF (`hr`) | Years | Pure R&R (`hr`) |
|---|---|---:|---:|---:|---:|
| Major Constituent Analyzer (gas sensor) | Air Rev. | `13.9` | **`8,180`** | **`0.93 yr`** | `5.0 h` |
| MCA Series Sample Pump | Air Rev. | `3.1` | **`11,900`** | **`1.36 yr`** | `0.75 h` |
| UPA Firmware Controller Assembly | Water/Urine | — | **`13,453`** | **`1.54 yr`** | `1.54 h` |
| ACS Electronics Unit | Air Supply | — | **`21,832`** | **`2.49 yr`** | `1.20 h` |
| UPA Fluids Control & Pump Assembly | Water/Urine | `45.6` | **`22,759`** | **`2.60 yr`** | `1.93 h` |
| Water Storage Controller Shelf | Water Storage | `20.8` | **`26,320`** | **`3.00 yr`** | `0.67 h` |
| WPA Catalytic Reactor | Water Proc. | `57.4` | **`27,077`** | **`3.09 yr`** | `6.0 h` |
| OGA Hydrogen Dome Assembly | O₂ Gen. | **`136.7`** | **`29,551`** | **`3.37 yr`** | `1.59 h` (`14 h` full Table 1!) |
| OGA Water Assembly ORU | O₂ Gen. | `34.6` | **`37,885`** | **`4.32 yr`** | `4.19 h` |
| WPA Pump/Separator | Water Proc. | `27.6` | **`39,429`** | **`4.50 yr`** | `1.15 h` |

*Fastest scheduled replacements (NASA ICES-2025-127, 2025):*
- WHC Filter Insert (`0.24 kg`): every **`42 days`** (`0.33 h`)
- Brine Filter (`5.35 kg`): every **`60 days`** (`0.17 h`)
- WHC Pretreat Tank with Hose (`11.0 kg`): every **`71 days`** (`2.17 h`)
- BPA Brine Bladder: disposed within **`35 weeks`** (`24 L` batch / `26 d`); unit life **`10.8 yr`**
- WHC Pipeline / ACY Urine Filter Hose: every **`180 days`** (`1.4–2.0 h`)
- OGA Hydrogen Sensor (`4.63 kg`): every **`201 days`** (`0.75 h`)

*Deep-space propulsion & attitude wear (from [checks/ships.md](checks/ships.md)):*
- `NSTAR` ion thruster: grid penetrated at **`30,352 hr` (`3.46 yr`)** (cathode keeper eroded away).
- Unshielded Hall thruster: **`<10,000 hr`** (`1.1 yr`); magnetically shielded: **`>50,000 hr`** (`5.7 yr`).
- `H2` NTR full-thrust core: **`~4 hr`** cumulative at `2,700 K` (hot-H₂ corrosion).
- *Dawn* reaction wheels: lost 3 of 4 across `11.1 yr` (`~3–4 yr` avg before failure under heavy duty).

*Crew hours (Stromgren et al. 2019, Expeditions 28–55, 2011–2018; ICES-2025-127; BVAD 2022):*
- **Single-string ECLSS wrench-turning floor** ([checks/life.md](checks/life.md)): **`~1.0 hr/wk`** (`22.2 hr/yr` corrective + `31.1 hr/yr` scheduled PM), excluding diagnostics, tool gathering/stowing, and redundant racks.
- **ISS station-wide Routine Ops:** **`12.8 ± 2.5 hr/wk`**; **Routine Logistics Ops:** **`11.6 ± 2.5 hr/wk`** (Gateway target: `7 hr/wk` logistics).
- **Available productive crew work-time** (BVAD Table 3-29): **`67.2 CM-hr/wk`** nominal in transit (`50–73.9`), **`69.7 CM-hr/wk`** on surface.
- **Port turnaround (chemical/orbital tug, NASA TM-4075, [ships.md](checks/ships.md)):** **`82.7–118.7 crew-hr`**.

**Source & short quote:**
- [NASA ICES-2025-127 (July 2025)](https://ntrs.nasa.gov/api/citations/20250003955/downloads/ICES-2025-127_Final_Rev%20B.pdf) (opened, Tables 1–10): `"Table 1 includes the crew time needed to R&R major ORUs. However, it does not include the gathering and stowing time needed for the R&R."` (Note: Table 1 lists `14 hrs` for OGA Hydrogen vs Table 10's `1.59 hr` MTTR for just the Dome ORU — showing full rack teardown takes nearly 9× longer than pure swap.)
- [Stromgren et al. 2019 (NTRS 20190033167)](https://ntrs.nasa.gov/api/citations/20190033167/downloads/20190033167.pdf) (opened, Table 3): `"Routine Ops 12.8 2.5 Per week"`, `"Routine Logistics Ops 11.6 2.5 Per week"`, `"predicted to decrease by 15% from the historical time spent on the ISS"`.
- [NASA BVAD 2022 Rev 2](https://ntrs.nasa.gov/api/citations/20210024855/downloads/BVAD_2.15.22-final.pdf) (opened, Table 3-29).
- *What I could not verify:* Exact failure rates for solar-array micrometeoroid hits, radiator leaks, and fusion magnets over multi-year Belt voyages; actual total *troubleshooting* hours per failure on ISS (NASA tracks R&R separately from ground-led diagnosis).

**How sure:** **High** for ISS ECLSS component MTBFs and routine ops hours; **Medium** for scaling to 2180 ships (`1–3×` better reliability is reasonable, but radiation + Belt dust make valves/seals worse).

**What it means for the game:** On a year-long voyage, a crew spends more hours nursing sensors, filters, pumps, and controller boards than dodging asteroids — and running out of a `0.24 kg` filter insert hurts faster than losing a hull plate.

---

## 2. Where people could settle

### 2.1 Twelve-site comparison matrix (and what each must import forever)

**Straight answer:** Only **Earth** has everything. Among the rest, **Ceres, Mars, and Titan** have the best mix of water, carbon, and nitrogen — though **Titan** lacks accessible metals and sunlight, **Mars** struggles to export past `5.03 km/s` escape velocity, and **Ceres** has almost zero uranium/thorium. **Dry rocky/metallic worlds (Moon, Vesta, Psyche)** are starved of volatiles or carbon/nitrogen; **Lagrange points** have nothing at all.

**Numbers** (gravity, escape, solar irradiance, orbital data from opened JPL SBDB & NASA Fact Sheets 2026; radiation from opened [ceres.md](checks/ceres.md)/[life.md](checks/life.md) except where marked unverified; volatile abundances from opened PubMed/Lawrence 2013, Prettyman 2012, and [ceres.md](checks/ceres.md)):

| Place | Water | Metals | C & N | Sunlight (`W/m²`, `% Earth`) | Gravity (`m/s²`, `g`) | Escape / Earth Hohmann `Δv` | Unshielded Radiation | Must Import Forever |
|---|---|---|---|---:|---:|---:|---|---|
| **Moon** (poles) | Lean: `≥5 L/m²` top 1 m (`~0.3 wt%`) | Fe, Ti, Al, Si in regolith (oxides) | Very low C & N | `1,361` (`100%`; polar rims near-perm.) | `1.62` (`0.165 g`) | `2.38 km/s` / `~5.8` from LEO | `~500 mSv/yr` (1.37 mSv/d solar min) | **Nitrogen, bulk carbon, phosphorus, complex goods** |
| **Mars** | Abundant (mid-lat & polar ice) | Abundant Fe/Al/Si oxides; sparse native Cu/PGM | Atm: `95% CO₂`, **`2.59% N₂`** | `586` (`43%`; dust cuts) | `3.73` (`0.38 g`) | `5.03 km/s` / `5.59` helio | `~232 mSv/yr` surface | **High-tech chips, drugs, heavy precision tools** (almost self-sufficient in elements) |
| **Phobos** | **Unconfirmed** (likely dry/weakly hydroxylated) | Fe/Mg silicates (chondritic) | Low/uncertain organics | `586` (`43%`) | `~0.0057` (`0.0006 g`) | `~11 m/s` / `~5.6` + Mars capture | `~350–500 mSv/yr` (half-sky shielded by Mars, *guess*) | **Confirmed water, N, life-support mass, metals refining** |
| **Mercury poles** | **`20 Gt–1 Tt`** near-pure ice under `10–30 cm` lag | Huge Fe core (`r=2,074 km`), Mg/Si/Ti | Dark organic C lag; **poor N** | **`9,083` (`667%`)**; PSRs `<100 K` | `3.70` (`0.38 g`) | `4.3 km/s` / **`17.14`** helio | **Very high** (solar storms/wind; *exact dose unverified*) | **Nitrogen, bulk organics, fissiles/high-tech parts** |
| **Venus clouds** (`50–55 km`) | Trace (`H₂SO₄` droplets, very dry!) | **Zero accessible** (surface `92 bar`, `465 °C`) | Huge `CO₂` & `N₂` (~3.5% of atm!) | `2,601` (`191%`, hazy) | `8.87` (`0.90 g`) | `10.36 km/s` / `~7.5+` *(est.)* | **Very low** (thick atm overhead) | **ALL metals, rock, structural mass, bulk water** |
| **NEAs** (C-/M-type) | C-type: `~20%` bound water (depletes fast) | M-type: Fe–Ni, PGMs (`~10` large `<4.5 km/s`) | C-type: high C; low-mod N | `~600–1,400` (`44–100%`) | `~0` | `<1 m/s` / **`<4.5`–`6.65`** from LEO | `~550–700 mSv/yr` (4π sky) | **Everything missing on its type; permanent industrial base & replacement rocks** |
| **Ceres** | **`3–5×10¹⁶ t`** crust ice (`10–30%` polar top 1 m) | `16 wt%` Fe, `1.1%` Ni (oxides, no Cu veins) | Up to **`20 wt% C`**, `NH₄` clays & Occator salts | `177` (`13%`) | `0.284` (`0.029 g`) | `0.516 km/s` / `11.18` helio | `~525 mSv/yr` surface (`~700` orbit) | **Fissile fuel (`U/Th` = `8/30 ppb`!), Cu/specialty metals, chips, drugs** |
| **Vesta** | **Very dry** (`H` only in equatorial clays, no ice!) | Differentiated Fe–Ni core (`r≈110 km`), basalt crust | Very low C & N (HED rocks) | `244` (`18%`, `a=2.36 AU`) | `~0.25` (`0.025 g`) | `0.364 km/s` / `9.95` helio | `~500–550 mSv/yr` (*guess*, 4π~700) | **Water, carbon, nitrogen, fissiles** (forever thirsty!) |
| **Psyche** | **Very dry / unconfirmed** | **`30–60 vol%`** Fe–Ni metal (`ρ=4.17 g/cm³`) | Very low C & N | `159` (`11.7%`, `a=2.93 AU`) | `~0.11` (`0.011 g`) | `0.170 km/s` / `~11.8` helio (*est.*) | `~530–560 mSv/yr` (*guess*) | **Water, propellant, carbon, nitrogen, food, crew** |
| **Callisto** | **`~50 wt%`** water ice (`ρ=1,830 kg/m³`) | Rocky core/silicates (hard to reach under ice) | Surface `CO₂`, organics, trace `NH₃` | **`~50`** (`3.7%`, `5.2 AU`) | `1.24` (`0.126 g`) | `2.4 km/s` / `14.44` helio | **`~36 mSv/yr`?** (`0.1 mSv/d` *unverified NASA HOPE*) | **Sunlight/fissiles, native metals, high-tech parts, people** |
| **Titan** | Deep ice crust (bedrock is ice!) | **Zero accessible** surface metals | `1.5 bar N₂` atm + methane/ethane seas | **`~15`** (`1.1%`, hazy `9.5 AU`) | `1.35` (`0.138 g`) | `2.64 km/s` (`~4` w/ drag) / `>16` | **Very low** (dense `N₂` atm + magnetosphere) | **ALL metals, silicon, fissiles/fusion fuel, spare electronics** |
| **Lagrange pts** | **Zero** | **Zero** | **Zero** | `1,361` (eclipse-free at SE L1/L2) | `0` | `~0` / `~3.2–3.9` (EM) | `~670–700 mSv/yr` (4π sky) | **Everything** (water, air, mass, fuel, shielding, food) |

*Quick checks:* Ceres's `~8 ppb U / ~30 ppb Th` grade is confirmed in [ceres.md](checks/ceres.md). Vesta's dry regolith is confirmed by Dawn GRaND (`Prettyman et al. 2012`: *"The highest hydrogen concentrations coincide with older, low-albedo regions near the equator, where water ice is unstable."*). Mercury's ice mass (`2×10¹⁶–10¹⁸ g = 20 Gt–1 Tt`) is confirmed by `Lawrence et al. 2013` (*Science*).

**Source & short quote:**
- [Lawrence et al. 2013, *Science* (PubMed 23196909)](https://pubmed.ncbi.nlm.nih.gov/23196909/) (opened): `"The total mass of water at Mercury's poles is inferred to be 2 × 10(16) to 10(18) grams... beneath a surficial layer 10 to 30 cm thick that is less rich in hydrogen."`
- [Neumann et al. 2013, *Science* (PubMed 23196910)](https://pubmed.ncbi.nlm.nih.gov/23196910/) (opened): `"dark regions are consistent with a surface layer of complex organic material that likely overlies buried ice and provides thermal insulation."`
- [Prettyman et al. 2012, *Science* (PubMed 22997135)](https://pubmed.ncbi.nlm.nih.gov/22997135/) (opened): `"The highest hydrogen concentrations coincide with older, low-albedo regions near the equator, where water ice is unstable."`
- [NASA Mercury Facts](https://science.nasa.gov/mercury/facts/) & [Callisto](https://science.nasa.gov/jupiter/jupiter-moons/callisto/) (opened): `"day temperatures can reach highs of 800°F (430°C)... drop to minus 290 degrees Fahrenheit (minus 180 degrees Celsius)"`; `"Callisto may have a secret: a salty ocean beneath its surface."`
- *What I could not verify:* Callisto's exact `0.1 mSv/day` figure in an opened primary NASA HOPE PDF (`20030063128.pdf` returned a 40-byte error file); Mercury polar radiation dose rate in mSv/yr (solar wind + SPEs); Phobos water content (still awaiting JAXA MMX).

**How sure:** **High** on gravity, escape, sunlight, and major volatiles; **Medium** on Mercury ice mass (2-order-of-magnitude range) and Callisto radiation; **Low / Guess** on Vesta/Psyche/Phobos exact GCR dose rates.

**What it means for the game:** No single off-world city can live alone — Ceres needs copper and fissiles, Vesta and Psyche need Ceres's water, Mercury needs nitrogen, and Titan has oceans of fuel with no metal to build a pipe.

---

### 2.2 Ceres's ice *(already answered)*

Covered in [docs/research/checks/ceres.md](checks/ceres.md) (Section 2A: `~10–30 wt%` polar top 1 m, `~0%` free ice at Occator, `~40 km` stiff crust at `~10²⁵ Pa·s`, `30–90 vol%` ice depending on 2020 vs 2024 model) and [checks/ships.md](checks/ships.md) (`0.15 MWh/t` pure melt, `0.36 MWh/t` `10%`-ice ore, `0.84–1.05 MWh/t` sublimation, `6.0–7.8 MWh/t` to tanked `LOX/LH2`).

---

### 2.3 Economic reason to exist and single paying product per site

**Straight answer:** Half of these places have a clear, single export that pays for them. The other half — **Phobos, Venus clouds, and Sun–Earth L3** — struggle to beat cheaper neighbors on a pure balance sheet unless politics, science, or war pays the bill.

**Numbers & assessment** *(all economic assessments are **proposed** syntheses grounded in [checks/ceres.md](checks/ceres.md), [earth-start.md](earth-start.md), and Section 2.1)*:

| Place | Real economic reason to exist? | Single paying product | Main flaw / rival |
|---|---|---|---|
| **Moon** (poles) | **Yes** | Science, tourism, defense high-ground, & **lunar regolith/Al/O₂** for cislunar building | Polar ice is thin (`~0.3 wt%`); C-type NEAs beat it on `Δv` for water |
| **Mars** | **Yes** | **Self-sufficient bulk civilization** (food, plastics, ships, land, talent) | `5.03 km/s` gravity well kills bulk commodity export to space |
| **Phobos** | **Weak** | **Mars-orbit staging & radiation-shielded teleop hub** (for Mars surface robots) | No confirmed water ice (`checks/ceres.md` #21); loses fuel role to Ceres/Mars |
| **Mercury poles** | **Maybe (hard-SF bet)** | **Ultra-cheap solar power / beamed energy & inner-system metal** (`9,083 W/m²` + giant Fe core) | `17–25 km/s` transport cost locks products inside Mercury's orbit |
| **Venus clouds** | **Weak / Political** | **Atmospheric `N₂`/`CO₂` harvesting** or prestige/science stations | No metal, no rock, no water; `10.36 km/s` gravity well crushes exports |
| **NEAs** | **Yes (hit-and-run)** | **Platinum-group metals (`PGMs`)** for Earth & **cislunar water** (`<4.5 km/s`) | Each rock depletes fast; only `~10` large PGM NEOs predicted ([Elvis 2013](https://arxiv.org/pdf/1312.4450.pdf)) |
| **Ceres** | **Yes (strongest Belt hub)** | **Water/propellant + Belt shipyards & carbon plastics/fertilizer** | `10.6°` tilt loses `1–2 km/s` to low-tilt **24 Themis** (`0.74°`) & **10 Hygiea** (`3.83°`) |
| **Vesta** | **Yes** | **Basalt/metal bulk parts & strategic inner-Belt waystation** | Zero ice — totally dependent on water imports (matches Kash's Vesta draft!) |
| **Psyche** | **Yes (company town)** | **Bulk Fe–Ni structural metal** (`30–60 vol%` metal at `0.17 km/s` escape!) | `57.5 yr` Ceres synodic cycle; zero water/C/N; robot-heavy enclave |
| **Callisto** | **Yes (outer gateway)** | **Jovian fuel, water & science/radiation-safe base** (outside lethal belts) | Only `3.7%` Earth sunlight; tiny near-term market |
| **Titan** | **Weak until late era** | **Nitrogen (`N₂`) & chemical feedstocks** for outer-system habitats | `9.5 AU` distance, `~4 km/s` launch, zero metals |
| **Lagrange points** | **Yes (EM L1/L2, SE L1/L2)** | **Logistics hub, shipyard, telescope, relay, & customs toll** | No raw mass of its own; pure service/defense real estate |

**Source & short quote:** Cross-referenced to opened [checks/ceres.md](checks/ceres.md) (Elvis 2013, Campins 2010, ESO 2019, JPL SBDB) and [earth-start.md](earth-start.md) (USGS/prices). No opened primary paper calculates 2180 interplanetary GDP per body — **every economic verdict above is a proposed judgment**.

**How sure:** **Medium** on physical comparative advantages; **Low / Guess** on which sites actually pay off commercially in 2180 (depends heavily on fusion costs and launch price).

**What it means for the game:** Ceres, Psyche, NEAs, Mars, and Earth–Moon L1/L2 earn their keep naturally; places like Venus clouds, Phobos, or Mercury only exist as wild, ideological, or defense-funded bets — which makes them great for crazy governments.

---

### 2.4 Lagrange points: stability, station-keeping costs, and best uses

**Straight answer:** Collinear points (**L1, L2, L3**) are **unstable** saddles — drift away without small periodic burns. Triangular points (**L4, L5**) are **stable** in ideal three-body math, **but** in the real Earth–Moon system solar gravity slowly pulls things out, so real stations still budget small station-keeping burns. Sun–Earth `L1/L2` are **dirt cheap** (`~2–8 m/s/yr`); Earth–Moon `L2` NRHO (`Gateway`-type) is even cheaper (`~0.8–1.2 m/s/yr` with precision tracking!).

**Numbers:**

| Point | Distance from smaller body | 1-way light from Earth (`calc.`) | Stability (real Solar System) | Station-keeping `Δv` (`m/s/yr`) | Best use |
|---|---|---:|---|---:|---|
| **Sun–Earth L1** | `~1.50M km` sunward | `5.0 s` | **Unstable** | **`~2–7.5 m/s/yr`** (SOHO `~2`, ISEE-3 `~7.5`, *search summary*) | Solar warning stations, sunshades, Earth–Venus/Mercury relay |
| **Sun–Earth L2** | `~1.50M km` anti-sunward | `5.0 s` | **Unstable** | **`~2–4 m/s/yr`** (JWST `~2–2.5`, *search summary*) | Deep-space telescopes, quiet cold labs, outer-system comms |
| **Sun–Earth L3** | `~2 AU` (behind Sun) | `~16.6 min` | **Unstable** | Low (few `m/s/yr`, *guess*) | Almost useless; hidden backup / military vault |
| **Sun–Earth L4 / L5** | `1.00 AU` (`±60°` on orbit) | `8.3 min` | **Stable** (Trojan trap) | `~0 m/s/yr` (drift only if tight formation) | Quiet storage, mega-habitat clusters, deep-space watch |
| **Earth–Moon L1** | `~58,000 km` Earthward of Moon | `1.1 s` | **Unstable** | **`~5–15 m/s/yr`** (traditional Lissajous/halo, *search summary*) | **Cislunar port / tollgate** between Earth and Moon surface |
| **Earth–Moon L2** (NRHO) | `~64,500 km` far side of Moon | `1.5 s` | **Unstable** (9:2 NRHO nearly stable!) | **`~0.77–1.25 m/s/yr`** (arXiv:2512.01182, **opened!**) | Far-side comms relay, Gateway depot, lunar-to-interplanetary staging |
| **Earth–Moon L3** | `~384,400 km` opp. Moon | `1.3 s` | **Unstable** | Low–modest (*unverified*) | Minimal advantage over GEO/HEO |
| **Earth–Moon L4 / L5** | `~384,400 km` (`±60°` on orbit) | `1.3 s` | **Weakly unstable** (4-body Sun perturbation, [ceres.md](checks/ceres.md) #23) | **Low** (`~1–10 m/s/yr`, *guess*) | Big O'Neill habitats, shipyards, quarantine/free ports |

**Source & short quote:**
- [NASA Science: What Are Lagrange Points?](https://science.nasa.gov/solar-system/resources/faq/what-are-lagrange-points/) (opened): `"Of the five Lagrange points, three are unstable and two are stable. The unstable Lagrange points – labeled L1, L2, and L3 – lie along the line connecting the two large masses."`
- [Shimane et al. 2025, arXiv:2512.01182](https://arxiv.org/pdf/2512.01182) (opened, Table 6, p. 11–12): `9:2` Gateway NRHO mean yearly station-keeping cost **`82.8–88.3 cm/s`** (`0.83–0.88 m/s/yr`), 95th percentile **`107.6–125.8 cm/s`** (`1.08–1.26 m/s/yr`), max **`124.6–141.7 cm/s`** (with `3-σr = 5 km`, `3-σv = 3 cm/s`).
- [Slíz, Kovács & Süli 2017, arXiv:1702.06581](https://arxiv.org/pdf/1702.06581.pdf) (verified in [ceres.md](checks/ceres.md) #23): solar perturbations cause finite-time chaotic escape at Earth–Moon `L4/L5`.
- *What I could not verify directly on an opened primary PDF:* Exact JWST (`~2–2.5 m/s/yr`), SOHO (`~2 m/s/yr`), ISEE-3 (`~7.5 m/s/yr` = `30.06 m/s` / 4 yr), and ARTEMIS Earth–Moon `L1/L2` operational annual totals (the EO Portal HTML pages lacked those tables in text scrape; Folta's NASA/ISSFD PDFs were not opened). Treat those specific values as **medium-confidence secondary numbers**.

**How sure:** **High** for distances, light-times, stability, and NRHO `0.8–1.3 m/s/yr`; **Medium** for SE `L1/L2` (`2–8 m/s/yr`) and EM `L1/L2` traditional halo (`5–15 m/s/yr`).

**What it means for the game:** Parking a giant station at `EM-L1`, `EM-L2`, or `L4/L5` barely drinks any fuel — which turns Earth–Moon Lagrange space into real estate people fight over, not orbit upkeep people go broke on.

---

## 3. Air, water, food and the human body

### 3.1 Per person per day: power & heat rejection *(plus rollup from `life.md`)*

**Straight answer:** An active adult produces **`12.43 MJ/day` (`143.8 W`)** of body heat — half sensible (`73.0 W` to cabin air) and half latent (`70.8 W` as breath/sweat moisture). Add cabin lights, air fans, pumps, water recycling, and computers, and a real space station draws roughly **`4.7 kWe`** continuous per person (`ISS`, 6 crew on `~28 kWe` continuous; `14–20 kWe/person` peak arrays). In a large **city** on Earth (or a dense habitat without propellant export), total residential + commercial power drops closer to **`1.5 kWe/person`** average — **all of which turns into waste heat** that must be pumped out through radiators!

**Numbers** (2022–2025 primary sources; air/water/food/recovery/area rollup from [checks/life.md](checks/life.md)):

| Item (per person per day) | Value | Range | Unit | Source |
|---|---:|---:|---|---|
| O₂ consumed *(rollup)* | `0.895` | `0.82–0.90` | `kg/d` | [NASA BVAD 2022](https://ntrs.nasa.gov/api/citations/20210024855/downloads/BVAD_2.15.22-final.pdf) Table 3-31 |
| CO₂ exhaled *(rollup)* | `1.085` | `1.04–1.085` | `kg/d` | BVAD 2022 Table 3-31 |
| Water (drink+food / mature hygiene) *(rollup)* | `2.50` / `6.62` | `3.2–10.2` (total spacecraft) | `kg/d` | BVAD 2022 Table 4-20 (`310 L/d` US home) |
| Food energy / dry solids *(rollup)* | `12.78` / `0.80` | `10.5–12.8` | `MJ/d` / `kg/d` | BVAD 2022 Table 3-31 |
| **Total metabolic heat load** | **`12.43` (`143.8 W`)** | `11.8–18.0` (`208 W` heavy day) | `MJ/d` (`W`) | BVAD 2022 Table 3-31 & p. 45 |
| **Sensible heat (air/walls)** | **`6.31` (`73.0 W`)** | — | `MJ/d` (`W`) | BVAD 2022 Table 3-31 |
| **Latent heat (sweat/breath)** | **`6.12` (`70.8 W`)** | — | `MJ/d` (`W`) | BVAD 2022 Table 3-31 |
| **Station electric power (ISS, 6 crew)** | **`~4.7 kWe`** | `4.7–20.0` (avg vs array peak) | `kWe/person` | BVAD 2022 Table 3-16 (`28 kWe` cont.; `84–120 kWe` arrays) |
| **Urban habitat power + heat (excl. fuel export)** | **`~1.5–2.5 kWe/kWth`** | `1.0–4.0` *(guess)* | `kW/person` | Scaled; Ceres w/ `14–25 GW` port = `9.3–16.7 kWe/person` |
| **Water / O₂ recovery measured** *(rollup)* | **`98%` / `~50%`** | `93–98%` / `0–50%` | `%` | [checks/life.md](checks/life.md) (Sabatier removed 2018!) |
| **Crop growing area (O₂ only)** *(rollup)* | `30` (plants) / `8` (*Chlorella*) | `8–50` | `m²/person` | [checks/life.md](checks/life.md) (BIOS-I/3) |

**Source & short quote:**
- [NASA BVAD 2022 Rev 2](https://ntrs.nasa.gov/api/citations/20210024855/downloads/BVAD_2.15.22-final.pdf) (opened, Table 3-31, p. 58): `"Total Metabolic Heat Load: 12.426 MJ/CM-d"`, `"Sensible Metabolic Heat Load: 6.308 MJ/CM-d"`, `"Latent Metabolic Heat Load: 6.118 MJ/CM-d"`.
- Same document, p. 45: `"a heavy workload can generate more than 800 W/CM of thermal loading... 82 kg male could be as high as 18 MJ/CM-d (208.3 W/CM)"`.
- Same document, Table 3-16, p. 39: `"28 kWe; ISS Continuous power with deployable cells"`, `"original ISS arrays producing 84 – 120 kWe"`.
- *What I could not verify:* Exact modern 2025 ISS crew-only ECLSS wattage (separate from science payloads) in an opened NASA table; `1.5–2.5 kWe/person` for a 1.5M city habitat is a **guess** (`1.0–4.0 kWe/person` range).

**How sure:** **High** for metabolic heat loads (`±10–15%`) and ISS gross power; **Medium** for 2180 city-scale per-capita power (`1.0–4.0 kWe/person`).

**What it means for the game:** Every megawatt of light, vat food, and compute inside Ceres's buried rings becomes a megawatt of heat that has to be pumped outside to glowing radiator fields — lose your cooling loop and the ring cooks before it chokes.

---

### 3.2 Habitat workers and spare parts per 1,000 people *(plus rollup)*

**Straight answer:** Isolated research outposts run on **~700–800 support/maintenance workers per 1,000 residents** (Antarctica's McMurdo & South Pole), and the tiny 6-person ISS burns **~70 kg/person/year** (`70,000 kg` per 1,000!) just in single-string ECLSS spares. A mature city of **1.5 million** captures massive economies of scale — municipal water takes only **`~0.94–1.5` staff per 1,000** on Earth — so a closed-loop habitat town probably lands at **~10–40 dedicated air/water/thermal/power workers per 1,000** (**guess**), or **15,000–60,000** people keeping 1.5M alive.

**Numbers:**
- **Antarctic analogs** (USAP/NSF, *search summary — primary USAP FY budget PDF not opened*):
  - McMurdo Station: `800–1,000+` summer / `150–300` winter; **`~70–80%`** support contractors (`700–800` per 1,000).
  - Amundsen-Scott South Pole: `~150` summer / `~50` winter; majority are trades/life-support/galley/mechanics.
- **ISS floor** (6 crew, NASA ICES-2025-127, opened, [life.md](checks/life.md)): **`~423 kg/yr`** single-string ECLSS ORUs (`247` corrective + `177` scheduled PM) = **`~70 kg/person-yr`**, and **`~24.4 hr/wk`** routine ops + logistics across station. **Do not linearly multiply** to 1.5M.
- **Earth municipal water/wastewater floor** ([work.md](checks/work.md), World Bank / Tynan & Kingdom 2002): **`0.94–1.5` staff per 1,000 residents** (`1,400–2,250` for 1.5M).
- **Ceres 1.5M closed-habitat estimate (**guess**):**
  - Power plants (`20–25 GW` incl. fuel export, [work.md](checks/work.md)): **`10,000–15,000`** (`~7–10` per 1,000)
  - Closed-loop water + air + thermal + pressure seals (`5–15×` Earth municipal water): **`7,000–22,000`** (`~5–15` per 1,000)
  - Spare parts mass (industrial city scale vs ISS, **guess**): **`~5–20 kg/person-yr`** (`7,500–30,000 t/yr` of filters, sorbents, pumps, seals, valves, catalyst beds).
- **Air-failure timeline *(rollup from [life.md](checks/life.md))*:** At `1.04 kg/d` CO₂, hitting **`5,200 ppm`** takes **`4.1 hr`** (`20 m³`/person), **`10.1 hr`** (`50 m³`), **`20.3 hr`** (`100 m³`), **`40.5 hr`** (`200 m³`); **`4%` IDLH** takes **`1.4 / 3.5 / 7.0 / 13.9 days`**.

**Source & short quote:**
- [NASA ICES-2025-127](https://ntrs.nasa.gov/api/citations/20250003955/downloads/ICES-2025-127_Final_Rev%20B.pdf) (opened): see Table 2–10 sums in [checks/life.md](checks/life.md).
- [Schwartz PhD / Tynan & Kingdom 2002](https://repub.eur.nl/pub/8052/PhD%20Klaas%20Schwartz.pdf) (via [checks/work.md](checks/work.md)): `"Staff per 1,000 population served: <0.94 staff per 1,000 served"`.
- *What I could not verify:* Exact NSF/Antarctic Support Contract headcount breakdown by trade (opened NSF pages weren't pulled in full), and **no real closed city of 1.5M exists** — the `10–40` workers/1,000 and `5–20 kg/person-yr` spares are labeled **guesses**.

**How sure:** **High** for ISS ORU floor, municipal water floor, and CO₂ build-up times; **Low / Guess** for 1.5M closed-city spares and ECLSS headcount (`3×` uncertainty band).

**What it means for the game:** Small frontier outposts burn most of their bodies just keeping the heater and toilets running, while Ceres survives at city scale because it spreads that upkeep over 1.5 million people — and **that** is why the duty shift matters.

---

### 3.3 Spin rate, radius, gravity tolerance — and growing up in low gravity

**Straight answer:** Everyone in the aerospace literature agrees **2 rpm** (`224 m` radius for `1 g`) is comfortable for ordinary people with no drama. **3 rpm** (`99 m`) causes mild symptoms people adapt to in ~2 days; **4 rpm** (`56 m`) and **5.4–6 rpm** (`22–31 m`) work only for low-susceptibility or trained crews. **10 rpm** defeats even air-sick-proof pilots over 12 days of continuous living. As for **human pregnancy and growing up in `0.03–0.38 g`**: **zero human data exists** — we only have 4-day frozen mouse embryo cultures on the ISS (`2023`) and `0.3–1 g` short centrifuge tests (`AGBRESA`).

**Numbers** (Hall 2016, opened PDF, summarizing 5 landmark comfort charts + Pensacola tests; ring math verified in [life.md](checks/life.md)):

| Source / Study | Target `g` | Min. radius (`m`) | Max spin (`rpm`) | What people felt |
|---|---:|---:|---:|---|
| **Graybiel (1977)** Pensacola | — | — | **`1.0 rpm`** | `"even highly susceptible subjects were symptom-free, or nearly so"` |
| **Gilruth (1969)** "optimum" | `0.90 g` | **`201.2 m`** | **`2.0 rpm`** | Optimum comfort for general population (`1.0 g` at `2 rpm` = **`223.6 m`**) |
| **Cramer (1985)** / Graybiel | `1.00 g` | **`99.4 m`** | **`3.0 rpm`** | Symptoms, `"not significantly handicapped"`; easy adaptation |
| **Hill & Schnitzer (1962)** | `1.00 g` | **`55.9 m`** | **`4.0 rpm`** | `8.5% g` Coriolis at `1 m/s` walk (`12%` at `1.4 m/s`) |
| **Graybiel (1977)** | — | — | **`5.4 rpm`** | Only **low-susceptibility** subjects did well; nearly symptom-free by day 2 |
| **Gilruth / Gordon / Stone** | `0.9–1.0 g` | **`22.1–24.8 m`** | **`6.0–6.4 rpm`** | Upper disputed limit of comfort charts |
| **Graybiel (1977)** | — | — | **`10.0 rpm`** | `"Even pilots without a history of air sickness did not fully adapt in a period of twelve days."` |
| **Lackner & DiZio (2003)** | — | — | **`10.0 rpm`** | Adapted `"relatively easily and quickly if subjects make the same movement repeatedly"` (narrow task, NOT free living!) |

*What is known vs unknown about low gravity, pregnancy & kids:*
- **Known (mice, 2023):** Frozen 2-cell mouse embryos thawed and cultured **4 days** on ISS (13 days total space exposure, `4.29 mGy / 7.15 mSv`) developed into **normal blastocysts** (`Wakayama et al. 2023`, opened).
- **Known (rats, 1977):** *Cosmos 936* centrifuged rats at `53.5 rpm` for 18.5 d — preserved bone and red blood cells, but caused equilibrium/righting-reflex disorders from high spin (`Hall 2016`).
- **Known (adults, 2020):** `AGBRESA` 60-day bed-rest study (`30 min/day` at `+1 Gz` CoM, `~30.5 rpm`, [life.md](checks/life.md)) showed partial protection; NASA notes exercise alone cannot fully fix `0 g` transit + `0.38 g` Mars bone/muscle loss.
- **Completely unknown:** Whether **`0.03 g` (Ceres), `0.16 g` (Moon), or `0.38 g` (Mars)** is enough for human implantation, full-term gestation, normal bone/heart/brain/vestibular development, or safe childbirth; minimum continuous `g` threshold (`0.3 g`? `0.5 g`? `0.7 g`?) for children; and whether partial-g-raised adults can ever tolerate `1 g` on Earth.

**Source & short quote:**
- [Theodore W. Hall, ICES-2016-194 (July 2016)](https://www.spacearchitect.org/pubs/ICES-2016-194.pdf) (opened, pp. 6–8): `"all agreed that 2 rpm is comfortable; Gilruth even characterized everything below 2 rpm as 'optimum comfort.'"` + verbatim Graybiel (1977) & Lackner/DiZio (2003) quotes above.
- [Wakayama et al. 2023, *iScience* (PMC10725056)](https://pmc.ncbi.nlm.nih.gov/articles/PMC10725056/) (opened): `"The embryos cultured under microgravity conditions developed into blastocysts with normal cell numbers, ICM, trophectoderm, and gene expression profiles similar to those cultured under artificial-1 g control"`
- *What I could not verify:* Original Graybiel (1977) & Lackner/DiZio (2003) papers directly (quoted via Hall 2016; Brandeis page returned HTTP 403 in `life.md`). Zero clinical human developmental data exists for partial gravity.

**How sure:** **High** on adult spin-rate adaptation (2–10 rpm) and geometry; **Very Low / Unknown** on partial-g child development (genuine scientific blank slate).

**What it means for the game:** Rich families buy homes on the big, slow `2 rpm` outer rings (`~224 m+` radius) while newcomers vomit on cheap fast-spinning decks — and by 2180, *somebody's* children proved whether `0.38 g` (Mars) or `0.16 g` (inner ring) is safe the hard way.

---

### 3.4 Shielding thickness *(already answered)*

Covered in [docs/research/checks/life.md](checks/life.md) (`6.6–7.0+ t/m²` water = **`7.2–7.6 m` solid ice**; `10.3–11 t/m²` regolith = **`~5–8 m` rock/regolith** for `<20 mSv/yr` adult limit; budget **`8–10 m`** for solar-minimum margin at `2.77 AU`).

---

## 4. Work, industry and robots

### 4.1 Workers per ton, MW, or 1,000 residents — and change since 1950

**Straight answer:** Since the 1950s, mechanization slashed human labor per unit by **`10×` to `25×`** in ports, steel, and farming, and cut nuclear/mining staffing sharply too. The big warning for Ceres: **ship repair, construction, and bespoke precision machining** have *not* automated anywhere near as fast as bulk steel or container cranes.

**Numbers** (2020–2026 primary sources + historical benchmarks; U.S. coal, nuclear, and municipal water cross-referenced to [checks/work.md](checks/work.md)):

| Industry | 1950s–1960s | Modern (2015–2025) | Change | Unit & Source status |
|---|---|---|---|---|
| **Port cargo (break-bulk → container)** | **`~1.7 t/hr`** (gang `~20` men; `~$5.83/t`, 1956) | **`~30–400 t/hr`** per crane (`$0.16/t` initial *Ideal-X*; modern terminal `~$6.54/t` incl. capex) | **`~18–200×` faster**; ship stay `3 wk → 18 hr` | **Search summary** (wiiw/Levinson/Bernhofen); modern tariff **opened** ([work.md](checks/work.md)) |
| **Steelmaking (U.S.)** | **`~15–20` man-hr/t** (`~17` around 1960; `10.1` in 1980) | **`1.5–1.9` man-hr/t** avg; **`0.5` man-hr/t** top EAF mini-mill | **`~10–35×` less labor** | **Search summary** (AISI/Platts/PSU); exact AISI PDF not opened |
| **Farming (U.S. total)** | 1948 baseline (`1.0×` output) | Output **`~3×` 1948** in 2023; input `+0.12%/yr`; labor fell `~70–80%` | **`~10–15×` output/hr** (*est.*) | **Opened** [USDA ERS](https://www.ers.usda.gov/data-products/agricultural-productivity-in-the-united-states/summary-of-recent-findings) (`"nearly three times its 1948 level in 2023"`); exact labor % *search summary* |
| **Coal mining (U.S.)** | Much higher (1950s–70s `~5×` lower *unverified*) | **`9.29 t/hr`** surf. / **`3.27 t/hr`** underground (`74` vs `26 t/8h shift`, 2020) | `~5×` (*unverified* in `work.md`) | **Opened** LBNL/EIA ([work.md](checks/work.md)) |
| **Nuclear power** | Early 1970s higher (small bespoke sites) | **`0.49–0.82 FTE/MW`** (`430 + 0.386×MW` per site; `~11.2 FTE/TWh` fuel cycle) | Site floor stays flat (`~430` FTE!) | **Opened** U.S. EPA 2022 ([work.md](checks/work.md)) |
| **Offshore platforms** | Large manned 1970s–80s crews (`200–345` beds, Statfjord A/B/C) | Modern `NUIs`: **`0` permanent beds**; giant hubs still **`200–280` beds** (`~150k bpd`, Hibernia) | **Huge split** (remote vs hub) | **Opened** IChemE NUI ([work.md](checks/work.md)); bed counts *search summary* |
| **Shipbuilding** | Piece-by-piece berth builds | Korea/China modular/robotic yards dominate; U.S. low-volume yards lag badly (`MH/CGT`) | Exact 1950→2025 ratio **unverified** | *Could not open primary OECD/CNA `MH/CGT` PDF* |
| **Semiconductors** | Small lab lines (`~1960s`) | Modern mega-fab: **`~2,400–3,000+`** STEM/ops staff (*unverified* in `work.md`), `$12–20B+` | Capital skyrocketed faster than headcount | *Partial* ([earth-start.md](earth-start.md)) |
| **Municipal water** | Higher manual reading/ops | **`0.94–1.5` staff / 1,000 residents** (top-quartile target) | — | **Opened** World Bank / AMWA ([work.md](checks/work.md)) |

**Source & short quote:**
- [USDA ERS Agricultural Productivity (2025/2026)](https://www.ers.usda.gov/data-products/agricultural-productivity-in-the-united-states/summary-of-recent-findings) (opened): `"The level of U.S. farm output was nearly three times its 1948 level in 2023, growing at an average annual rate of 1.52 percent over the period. Aggregate input use increased modestly at 0.12 percent annually."`
- EPA, LBNL, and World Bank water quotes verified directly in [checks/work.md](checks/work.md).
- *What I could not verify directly in an opened primary PDF:* Exact 1956 break-bulk `1.7 t/hr` / `$5.83/t` (secondary Bernhofen/Levinson summaries), exact 1960 steel `17 MH/t` / `10.1` / `0.5` (AISI/Platts trade summaries), and exact **shipbuilding `MH/CGT`** numbers (OECD/CNA primary PDFs not opened). Label those ranges `±30–50%`.

**How sure:** **High** on modern coal, nuclear, water, and USDA farm output; **Medium** on steel/port historical multiples (widely cited, primary tables not opened here); **Low** on shipbuilding `MH/CGT` and fab headcount.

**What it means for the game:** Moving ice and boxes barely takes any dockhands in 2180 — jobs cluster in **repairs, upgrades, maintenance, and services**, not shoveling cargo.

---

### 4.2 Industrial robot costs, life, repair — and technicians per fleet

**Straight answer:** A bare industrial arm averages **`$65,839`** (2026), but the **installed cell costs `3–5×` more (`$200k–$400k+`)**, draws **`1–5 kW`**, and runs **`12–15 years`**. Industry deployment guidelines put maintenance staffing at roughly **1 robot technician per 10–20 robots** (`1:10–15` for harsh welding/mining; `1:20–30` for simple palletizing), multiplied across shifts for 24/7 uptime.

**Numbers:**
- **Bare robot arm:** **`$65,839`** avg (range **`$25k–$180k`**, A3 Q3 2026, [work.md](checks/work.md)).
- **Installed cell (tooling, sensors, safety, programming):** **`3–5×` bare arm** = **`$80k–$400k+`** ([work.md](checks/work.md)).
- **Power draw:** **`1–5 kW`** average running (`~3 kW` typical = `~22 MWh/yr` at `20 h/d`; vendor guide, [work.md](checks/work.md)).
- **Service life:** **`12 yr`** IFR statistical standard; **`~15 yr`** UNECE/IFR pilot study; **`5–6 yr`** tax life; `<5 yr` unverified for cheap units ([work.md](checks/work.md)).
- **Annual maintenance opex:** **`~7–12%` of cell capex** (`$9k–$17k` on `$100k` cited internally — **flagged unverified** by independent primary study in [work.md](checks/work.md); use `7–17%/yr` wide band).
- **Technicians per robot fleet (search summary, no primary IFR/BLS table exists):**
  - Harsh/continuous welding, cutting, dust, mining: **`1 tech per 10–15 robots`** per shift
  - Mature, clean palletizing / pick-and-place: **`1 tech per 20–30 robots`** per shift
  - *For 24/7 operations (3 shifts + leave ≈ `4–5×` shift count):* a fleet of **1,000 mining/yard robots** needs **`~150–400` total maintenance techs/integrators** (`~0.15–0.40` FTE/robot)! (**Guess** scaled from shift guidelines.)

**Source & short quote:**
- Arm price, cell multiplier, power, and `12–15 yr` life verified in [checks/work.md](checks/work.md) (A3 Q3 2026, IFR *World Robotics 2026*, Relling Systems, RoboDK).
- *What I could not verify:* **No primary empirical survey** (IFR, BLS, MIT, NBER) publishes a universal technician-to-robot ratio or independent maintenance-cost % of capex. The `1:10` to `1:30` shift ratios are industry-guide rules of thumb — treat them as **Low / Guess** with a `3×` range.

**How sure:** **High** on arm price (`2026`) and `12 yr` IFR life; **Low / Guess** on `1:10–1:30` tech ratios and `7–17%/yr` repair cost.

**What it means for the game:** Bots don't eliminate Ceres's mechanics — they turn 1,000 cheap laborers into 150–400 fiercely protective robotics techs and integrators who hold the keys to every mine and dock.

---

### 4.3 Workforce shares in an isolated city of 1.5 million (Singapore, Hong Kong, Iceland, company towns)

**Straight answer:** Modern rich hub cities put **`~74–86%`** of workers in **services**, only **`2.4–12%`** in **manufacturing**, and **`4.4–14%`** in **construction**. Tiny **Hong Kong** (`~7.5M`) and **Singapore** (`~6.1M`) survive by exporting finance, trade, shipping, and high-value tech while importing food and raw materials. **Iceland** (`~392k`) is the closest isolated-resource match: `4.2%` fishing/ag, `9.0%` manufacturing (aluminum smelters), `8.0%` construction, and **high health/education shares (`24.9%` combined!)**.

**Numbers** (**ALL opened official 2025 API data** — ILOSTAT `EMP_TEMP_SEX_ECO_NB_A` & Hong Kong C&SD Table `210-06305`, plus MOM Singapore total-employment check):

| Industry | **Singapore** 2025 *Residents only* (`2.38M`, ILOSTAT) | **Hong Kong** 2025 *Total* (`3.67M`, C&SD) | **Iceland** 2025 *Total* (`227k`, ILOSTAT) | **Ceres 1.5M** *(proposed starting sketch)* |
|---|---:|---:|---:|---:|
| Ag / Fishing / Vat food (`A`) | `0.05%` | *(in Other `0.7%`)* | **`4.18%`** | **`2–4%`** (vats + greens) |
| Mining / Ice / Salts (`B`) | `0.03%` | *(in Other)* | `0.0%` | **`2–4%`** (polar ice + Occator salts) |
| **Manufacturing / Shipyard** (`C`) | **`8.84%`** *(MOM total: `12.1%`)* | **`2.40%`** | **`9.01%`** | **`10–16%`** (workshop + refits + parts!) |
| **Utilities: Power, Air, Water** (`D+E`) | `0.74%` | *(in Other)* | **`1.53%`** | **`3–6%`** (reactors + closed ECLSS!) |
| **Construction** (`F`) | `4.36%` *(MOM total: **`13.8%`**)* | **`9.21%`** | **`7.97%`** | **`8–12%`** (excavating rings/burial) |
| Trade: Wholesale / Retail (`G`) | `14.17%` | `14.13%` (`7.7%` imp/exp + `6.4%` retail) | `11.32%` | **`10–13%`** |
| **Transport / Docks / Storage** (`H`) | **`8.79%`** | **`7.15%`** *(+ `0.69%` postal)* | **`6.32%`** | **`7–11%`** (docks, tugs, haulers) |
| Lodging / Food service (`I`) | `6.14%` | `7.02%` | `5.90%` | **`6–8%`** (noodle counters, crew berths) |
| Telecom / Compute / Info (`J`) | `5.45%` | `3.56%` | `4.33%` | **`3–5%`** |
| Finance & Insurance (`K`) | **`9.90%`** | **`7.27%`** | `3.01%` | **`4–7%`** (escrow, share trade, ship ins.) |
| Real estate / Prof / Admin (`L+M+N`) | `15.95%` | `16.15%` | `9.73%` | **`9–13%`** (law, brokers, cleaning) |
| Public admin / Security (`O`) | `6.63%` | `3.59%` | `5.70%` | **`4–6%`** (Council, registrars, locks) |
| **Education** (`P`) | `6.44%` | `6.52%` | **`12.26%`** | **`5–8%`** |
| **Health & Social** (`Q`) | `7.69%` | `7.19%` | **`12.66%`** | **`6–9%`** (clinics, 1 g wards, trauma) |
| Arts / Other services (`R+S+U`) | `4.82%` | `14.42%` *(incl. domestic help)* | `5.96%` | **`4–6%`** |

*Crucial Singapore caveat:* ILOSTAT's `2.38M` covers **Singapore residents (citizens + PRs) only** — omitting `~1.74M` foreign Work Permit / pass holders. MOM's total-employment summary (**4.12M** workers at year-end 2025, *search summary*) puts **Construction at `13.8%`**, **Manufacturing at `12.1%`**, and **Services at `73.5%`**. That matches Ceres closely: **voteless migrant workers** do the dangerous ring-digging and welding!

*Company-town contrast (from [checks/work.md](checks/work.md) & [money.md](checks/money.md)):* Kiruna (`~18,000` people) puts **`25.7%`** (`4,624 / 18,000` group-wide, high bound!) in its single miner LKAB and **`86.5%`** of ages 20–64 in work. Single-industry towns are far more lopsided than a 1.5M Belt capital.

**Source & short quote:**
- [ILOSTAT `EMP_TEMP_SEX_ECO_NB_A` (2025, SGP & ISL)](https://rplumber.ilo.org/data/indicator/?id=EMP_TEMP_SEX_ECO_NB_A&ref_area=SGP+HKG+ISL&sex=SEX_T&timefrom=2023&format=.csv) (opened CSV): `SGP Total 2,376.4k`, `ISL Total 227.2k`.
- [Hong Kong C&SD Table 210-06305 (2025)](https://www.censtatd.gov.hk/api/get.php?id=210-06305&lang=en&full_series=1) (opened JSON): `Total: 3,672.0k`, `Manufacturing: 88.3k (2.40%)`, `Construction: 338.1k (9.21%)`, `Financing and insurance: 267.0k (7.27%)`.
- *What I could not verify directly on an opened page:* MOM's exact 2025 press release URL returned a 404/generic shell, so Singapore's `4,117k` total / `13.8%` construction / `12.1%` manufacturing came from search summary snippets of `mom.gov.sg`.

**How sure:** **High** on Hong Kong, Iceland, and Singapore-resident shares (opened official APIs); **Medium** on Singapore total incl. foreign workers; **Guess** on the proposed Ceres 1.5M target bands.

**What it means for the game:** Just like Singapore, Ceres runs a two-tier city where a comfortable minority keeps the finance, council, and clinics while voteless newcomers build the rings, run the docks, and keep the station breathing.

---

### 4.4 Products an isolated city of 1.5 million cannot make for itself, and why

**Straight answer:** A 1.5 million city can build **hulls, pressure doors, standard valves, pumps, pipes, furniture, plastics, vatted food, and ship refits**. It **cannot** economically make products whose **minimum efficient scale (MES)** exceeds the city's whole market, or whose supply chain spans dozens of countries and billions in fixed R&D.

**Numbers & bottlenecks** (from opened [earth-start.md](earth-start.md), [work.md](checks/work.md), and MES/industry references):

| Product | Why 1.5M Ceres cannot make it | Real-world scale/cost hurdle | Source |
|---|---|---|---|
| **Leading-edge chips** | Fixed fab + tool costs require global volume running 24/7 | **`$12B–$20B+`** per fab (`$37B+` multi-fab clusters, Samsung Taylor); **`44` EUV tools** shipped *worldwide* in 2024 | [earth-start.md](earth-start.md) (NIST 2024, ASML 2024, **opened**) |
| **EUV lithography & EDA tools** | 1-firm global monopoly & extreme software moat | **ASML `100%` of EUV**; **3 firms (`74%`)** of EDA (`32/29/13%`, 2024) | [work.md](checks/work.md) (ASML 2024, TrendForce, **opened**) |
| **Novel biologics & long-life drugs** | Huge R&D burn + multi-decade trials + trade secrets | Pharma R&D = **`20.9%`**, Biotech = **`42.9%`** of sales (Damodaran 2026); plus closed distribution lockouts | [earth-start.md](earth-start.md) & [societies.md](checks/societies.md) (**opened**) |
| **Clean-sheet rocket/jet engines** | Billions in R&D, metallurgy, & certification amortized over huge fleets | **`$5B–$10B+`** & `~10 yr` (*search summary*); U.S. aero R&D **`4.0%`** company-funded (`~9–10%` w/ gov) | [earth-start.md](earth-start.md) (**opened** for R&D %); `$5–10B` **unverified** |
| **Specialty alloys, Ti sponge & rad-hard Si** | Lean local ore + energy/scale concentration | Even the **USA produced `0%` of world Ti sponge in 2025** (`China 70.3%`, `Japan 14.3%`)! | [earth-start.md](earth-start.md) (USGS MCS 2026, **opened**) |
| **Enriched nuclear fuel (`LEU/HALEU`)** | Zero local ore (`8 ppb U`!) + massive centrifuge cartel | **`$108.70/SWU`**; `59%` mined in 2 countries (`KAZ+CAN`), `4` enrichers globally | [earth-start.md](earth-start.md) & [ceres.md](checks/ceres.md) (**opened**) |
| **High-precision robot actuators/joints** | Sub-micron gearboxes & magnets locked in narrow clusters | `Kitamura` (Japan) & `Suame` (Ghana) archetypes in [companies.md](../companies.md); global R&D/scale moat | Proposed / [companies.md](../companies.md) |
| **Rare specialty chemicals & optics** | Needs tiny global batches across thousands of SKUs | Too small a local market (`1.5M` = `0.02%` of Earth) to run profitable plants | Economic principle (**proposed**) |

*Rule of thumb for the simulation **(proposed)**:* Let Ceres build **anything chunky, standard, repairable, or metal/carbon-heavy** (hulls, tanks, pipes, simple pumps, seals, solar frames, structural trusses, vat food, refits, adapters, older **large-node `Elbe`-class chips**). Force Ceres to **import** **frontier chips, long-life drugs, reactor fuel, precision robot joints, fusion/rocket cores, and specialized sensors/catalysts** — because even an entire Belt of 12M people is smaller than Tokyo.

**Source & short quote:**
- [earth-start.md](earth-start.md) (opened NIST Dec 2024: `"unleashes nearly $37 billion in manufacturing investments from Samsung"`; USGS MCS 2026: `"The United States did not produce titanium sponge metal in 2025."`; ASML 2024: `44 EUV systems`).
- [checks/work.md](checks/work.md) (opened ASML 2024: `"the world's only manufacturer of EUV lithography systems"`).
- *What I could not verify directly on an opened primary PDF:* Exact clean-sheet commercial jet engine R&D (`$5–10B`) and oil refinery minimum efficient scale (`200k–500k bpd`) came from search summaries.

**How sure:** **High** on chips, EUV, titanium sponge, uranium enrichment, and pharma R&D; **Medium** on engine development cost bands; **Proposed** on the exact 2180 Ceres make-vs-buy cutoff.

**What it means for the game:** Even if Ceres declares total independence tomorrow, it still cannot print a cutting-edge chip, brew the American long-life drug, or enrich its own reactor fuel — so every embargo hits those exact crates first.

---

## Questions only Kash can answer

1. **Propulsion tier for 2180 express liners (`Q1.1` / `Q1.3`):** Do we lock **direct-drive fusion** (`6–8 mo` Earth–Ceres, `4.5–7 mo` Mars–Ceres, expensive American/corporate liners) plus **NEP bulk freighters** (`12–18 mo`, carrying `~80%+` of tonnage), or keep everything strictly non-fusion (`NEP` + `LOX/LH2`, `12–18 mo` minimum to Earth)?
   - **Recommendation:** Lock the **three-tier mix** from [checks/ships.md](checks/ships.md) (NEP freighters + rare expensive fusion express liners + chemical tugs). It keeps human trips playable inside a year without breaking physics, and gives Ceres two exports (`water` + energy-heavy `LH2/LOX`).
2. **Where does Ceres get its fissile fuel (`Q2.1` / `Q4.4`)?** Ceres cannot mine its own uranium (`8 ppb`). Should **15–45 t/yr** of imported fuel (say from `General Fuel` Saskatchewan or `Steppe Resources` Kazakhstan) be the real leash on Ceres's Council, or should Ceres switch to **deuterium fusion** from its own ice?
   - **Recommendation:** **Imported fissile fuel in 2180**, with deuterium fusion as the contested big project players can fund or sabotage. It reinforces the water-and-credit squeeze you already like.
3. **Human pregnancy in low gravity (`Q3.3`):** Nobody in real life knows if `0.03 g` (Ceres), `0.16 g` (Moon), or `0.38 g` (Mars) allows healthy childhood. By 2180, what did humanity learn the hard way?
   - **Recommendation:** Make **`≥0.35–0.4 g`** workable (so Mars children grow up tall and lean but healthy), **`<0.15 g`** harmful for pregnancy (so Ceres **requires** big buried `2 rpm` outer rings for mothers and kids, and inner-deck children become visibly light-boned as in `world-bible.md`).
4. **Marginal outposts (`Q2.3`):** Should **Mercury's poles**, **Venus's clouds**, and **Phobos** stay in the 2180 map even though their raw economics are weak compared to Ceres, Mars, and Earth–Moon Lagrange?
   - **Recommendation:** **Keep Mercury's poles** (your child-fostering crater/ridge idea is too good to cut — fund it as a solar-beaming + metal enclave!), **keep Phobos** as a small Mars-orbit defense/teleop rock, and **leave Venus clouds** either uninhabited or as a tiny prestige/science outpost.
5. **Ceres's non-resident migrant floor (`Q4.3`):** In real Singapore (`4.12M` workers, `2.38M` residents), **`~42%`** of the workforce are non-citizens doing construction and factory jobs. On Ceres, `96%` of residents already lack founding shares (`history.md`). Should we keep the clean split (4% founding families vs 96% voteless), or add a **third bottom tier** (temporary off-world contract crews on docks/rings who don't even live permanently on Ceres)?
   - **Recommendation:** Keep **4% founding families vs 96% voteless** as the main line, and add **dockside transient crews** (ships' companies on short layovers) as a smaller floating layer — easy to simulate and rich for tavern/port politics.
