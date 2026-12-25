# Port Economy Paper Check (Normal Year, Traffic-Derived)

Paper check only — no simulation code changed yet. Grounded in `docs/history.md` (*"Water built it, the port keeps it"*, 12M off-Earth population in 2180: 3M Earth-Moon, 5M Mars, 1.5M Ceres, 1M Vesta, 50k Psyche, small Belt stations), `docs/research/01-ships-and-travel.md`, and `data/society/calibration_v2.json`.

## 1. Old vs. New Export Scale

- **Old `calibration_v2.json` (unsourced):** `188.0M t/yr` water + `101.5M t/yr` Mars propellant = **`289.5M t/yr`** (**`4,562.4M` scrip/yr**). Mars does not need Ceres propellant (`~3.6 km/s` from Mars surface vs `~2.9 km/s` + 19-month trip from Ceres).
- **New rule:** Demand comes from **ships calling at Ceres** plus **dry Belt settlements (Vesta)**. Mars and Earth take minimal water (`1.0M t/yr` combined for deep-space/treaty ships only).

## 2. Two Traffic Scenarios (All Assumptions Visible & Changeable)

Prices: propellant **`21` scrip/t**, spot water **`14` scrip/t**. *(Vesta = `1M` people; `20M t/yr` = `54.8 L/person/day` gross incl. leaks, shielding, and local fuel.)*

### Per-Call Assumptions — Scenario B (Balanced for `1.5M` Residents)
| Ship Class | Calls/yr | Prop (t) | Water (t) | Repair/Refit | Cargo/Store | Crew Spend | Ins/Cred/Brk | Berth/Clin/Sup |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Belt ore bulkers & tugs (Vesta/Psyche/rock) | 7,800 | 1,200 | 300 | 55,000 | 65,000 | 40,000 | 28,000 | 32,000 |
| Scheduled freighters (Earth/Mars/Belt) | 2,600 | 2,200 | 400 | 115,000 | 165,000 | 95,000 | 75,000 | 65,000 |
| Passenger liners & colony ferries | 650 | 1,800 | 500 | 130,000 | 70,000 | 210,000 | 85,000 | 110,000 |
| Independent prospectors, salvagers, runners | 11,000 | 220 | 40 | 22,000 | 12,000 | 16,000 | 8,000 | 14,000 |
| Water tankers to Vesta / dry Belt | 800 | 900 | 25,000 | 60,000 | 45,000 | 35,000 | 42,000 | 30,000 |
| Jupiter / outer-system survey & tenders | 150 | 4,500 | 600 | 280,000 | 100,000 | 130,000 | 120,000 | 120,000 |
| **Total (`63.0` ships/day; ~`252` docked at 4d stay)** | **23,000** | **20.07M t** | **25.23M t\*** | **1,144.5M** | **1,164.5M** | **919.0M** | **608.2M** | **686.1M** |

*(\*Includes `1.0M t/yr` Mars/Earth water. Scenario A below uses `11,560` calls/yr = `31.7` ships/day with ~`15–20%` lower per-call fees.)*

### Side-by-Side External Balance (`M` scrip/yr)
| Line Item | Scenario A (`31.7/day`) | Scenario B (`63.0/day`) | Notes |
|---|---:|---:|---|
| Propellant sales (`21/t`) | 198.4 (`9.45M t`) | 421.4 (`20.07M t`) | Ships refueling at Ceres |
| Water sales (`14/t`) | 181.8 (`12.99M t`) | 353.3 (`25.23M t`) | Vesta/Belt tankers + ship potable + `1M t` Mars/Earth |
| **Water + Propellant subtotal** | **380.3 (`17.3%`)** | **774.7 (`14.6%`)** | Down `83–92%` from old `4,562.4M` |
| Repairs & refits | 452.6 | 1,144.5 | `repair-yard`, small yards |
| Cargo handling & storage | 465.4 | 1,164.5 | `hiring-hall`, `port-office` |
| Crew hiring & shore spend | 385.2 | 919.0 | `belt-crews`, `retail-guild`, `commons-guild` |
| Insurance, credit & brokerage | 236.3 | 608.2 | `claims-houses`, banks, brokers |
| Berth fees, clinics & ship supplies | 283.9 | 686.1 | `port-office`, `clinic-spinning-ward`, `ceres-vats` |
| **Port services subtotal** | **1,823.4 (`82.7%`)** | **4,522.4 (`85.4%`)** | Port is `~5–6×` larger than water |
| **Total Outside Income** | **2,203.7** | **5,297.0** | Buyers = ship owners, Vesta, Belt/Mars/Earth lines |
| Food imports (`35%` of meals @ `4`) | -1,533.0 | -1,533.0 | Scaled linearly with population in Scenario A check |
| Plastics + metals + parts imports | -728.5 | -728.5 | `361.4` plastics + `70.8` metals + `296.3` parts |
| Chips + robots imports | -1,306.7 | -1,306.7 | `642.4` chips (USNA) + `664.3` robots (Rest of Earth) |
| Long-life drugs + basic medicine | -422.9 | -422.9 | `362.9` drugs (USNA) + `60.0` medicine (Europe) |
| Foreign dividends & Europe interest | -450.0 | -450.0 | Approx. opening baseline |
| **Total External Outflows (`1.5M`)** | **-4,441.0** | **-4,441.0** | Matches `calibration_v2.json` |
| **Net Balance (Income − Outflows)** | **`-2,237.4`** | **`+856.0`** | Scenario B leaves `~16%` buffer for shocks/growth |
| **Implied Sustainable Population** | **`~744,000`** | **`~1,500,000+`** | At `calibration_v2` import intensity per person |

*(Arithmetic check: Scenario A `198.4+181.8=380.3`, port `452.6+465.4+385.2+236.3+283.9=1823.4`, total `2203.7`. Scenario B `421.4+353.3=774.7`, port `1144.5+1164.5+919.0+608.2+686.1=4522.4`, total `5297.0`. Outflows `1533.0+728.5+1306.7+422.9+450.0=4441.0`.)*

## 3. Can `1.5 Million` People Be Supported on Reasonable Traffic?

- **On `11,560` calls/yr (`31.7` ships/day): NO.** It covers half of `1.5M` essential imports (`-2,237M/yr`), supporting **`~744,000` residents**.
- **On `23,000` calls/yr (`63.0` ships/day): YES** (`+856M/yr` margin). For context, Rotterdam handles `~80` sea-going ships/day and Singapore `~356`/day; in space, every trip is a ship and Ceres is the Belt's main junction. However, for a `12M` off-Earth total this is still dense traffic (roughly `1.9` calls per `1,000` off-Earth residents/year), so if Kash prefers leaner traffic (`~10–12k/yr`), Ceres should either shrink toward **`~750k–900k`** or cut per-person imports (more local food/recycling/parts fabrication).
- **Refinery shift:** At `45.3M t/yr` (`124k t/d` export) + `~50k t/d` net domestic, `occator-refinery` needs **`~3,600–5,000` staff** (at `48 t/worker/d`), down from `30,000`, freeing `~25,000` workers for port trades.
- **Water Agreement (`2151–2181`):** The old `100M t/yr` quota is **`2.2×` larger** than all Scenario B exports (`45.3M t/yr`). A comparable treaty quota is **`~10–15M t/yr`** (first call on ~`25–35%` of total export volume at a discount), still letting America threaten to build a rival fuel stop in 2181.

## 4. Ownership Split & Competing Council Interests

| Bloc | Owns | Wants from Council |
|---|---|---|
| **Old Water Families** | `occator-refinery` shares, water royalties | Higher fuel/water prices, protection against rival fuel stops, low royalty/water taxes |
| **New Port Money** | `repair-yard`, `hiring-hall`, `port-office`, `belt-crews`, `claims-houses`, shipyards | **Cheap fuel** to attract ships, expanded berths/docks, fast turnaround, open trade |
| **Foreign Powers** | USNA equity & credit, Europe clearing/insurance/basic meds | Treaty renewal or leverage, debt repayment, clearing access |
| **Workers / Below** | Wages (port trades, clinics, services, retail), no shares | Jobs, low food/rent/income tax, reliable air, safe shift hours |

**Traffic response rule (to build after approval):** A slow moving share of each ship class shifts away to an unnamed rival fuel stop when `(fuel_price, queue_days, repair_delay, unrest)` worsen relative to baseline, and returns slowly when Ceres stays competitive. No scheduled rival opening.

## 5. Open Decisions Before Simulation Code
1. Keep **`1.5M` residents at `~63` ships/day (`23,000/yr`)**, or scale Ceres down to **`~750k–900k` at `~32` ships/day (`11,560/yr`)**?
2. Confirm replacing the `100M t/yr` Water Agreement quota with **`~10–15M t/yr`** (matching `~25–35%` of the new export total).
3. Confirm moving `~25,000` jobs from `occator-refinery` (`30k → ~4–5k`) into port trades (`repair-yard`, `hiring-hall`, `port-office`, `belt-crews`, `claims-houses`).
