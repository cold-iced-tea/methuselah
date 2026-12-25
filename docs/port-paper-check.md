# Port Economy Paper Check v2 (Bottom-Up Ship Balance Sheets & Fleet)

Paper check v2 — incorporates coordinator review of v1 (`task_065694b54d66`). Grounded in `docs/history.md` (*"Water built it, the port keeps it"*, 12M off-Earth in 2180), `docs/research/01-ships-and-travel.md`, and `data/society/calibration_v2.json`.

## 1. Bottom-Up Fee Assumptions (Not Chosen to Close Any Gap)
- **Loaded yard/dock labor:** `22` scrip/worker-hr (~`70` scrip/8h shift + overhead/margin).
- **Maintenance parts:** `68` scrip/unit (`calibration_v2` base price).
- **Propellant:** `21` scrip/t. **Spot water:** `14` scrip/t. *(Water Agreement `2151–2181`: `12M t/yr` at `12` scrip/t, ~`26%` of total exports.)*
- **Berth fee:** `1,400 + 90 × crew` scrip per berth-day (scales with ship footprint & support load).
- **Crew shore spend:** `240–650` scrip/crew-member/day docked (lodging, galley, clinics, entertainment).

## 2. Ship Balance Sheets & Implied Fleet (`23,000` Calls/yr = `63.0` Ships/day)

| Ship Class (Owner) | Calls/yr | Cycle (d) | Fleet | Crew/ship (Total) | Stay (d) | Prop / Water (t) | Repair (`hrs`, `pts`) | Cargo (`t×rate`) | Crew$ | Fin$ | Berth$ | **Ceres Bill** | Voy. Rev | Other Cost | **Net/Voy** |
|---|---:|---:|---:|---:|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| Belt bulker (`belt`) | 7,800 | 75 | 1,603 | 14 (22,442) | 4 | 1,200 / 300 | 21.8k (`620h`, `120p`) | 32.4k (`18k×1.8`) | 17.9k | 22.0k | 10.6k | **134,160** | 310,000 | 85,000 | **+90,840 (29%)** |
| Freighter (`america`) | 2,600 | 180 | 1,282 | 26 (33,332) | 6 | 2,200 / 400 | 51.5k (`1350h`, `320p`) | 100.8k (`42k×2.4`) | 74.9k | 62.0k | 22.4k | **363,380** | 920,000 | 280,000 | **+276,620 (30%)** |
| Liner (`america`) | 650 | 150 | 267 | 65 (17,355) | 5 | 1,800 / 500 | 49.8k (`1400h`, `280p`) | 12.0k (`4k×3.0`) | 182.0k | 70.0k | 36.3k | **394,890** | 1,180,000 | 420,000 | **+365,110 (31%)** |
| Prospector (`belt`) | 11,000 | 90 | 2,712 | 5 (13,560) | 3 | 220 / 40 | 5.9k (`180h`, `28p`) | 0.6k (`0.3k×2.0`) | 3.6k | 4.5k | 5.6k | **25,294** | 68,000 | 18,000 | **+24,706 (36%)** |
| Water tanker (`belt`) | 800 | 160 | 351 | 12 (4,212) | 5 | 900 / 25,000 | 23.8k (`650h`, `140p`) | 25.0k (`25k×1.0`) | 20.4k | 32.0k | 12.4k | **482,520** | 690,000\* | 110,000 | **+97,480 (14%)** |
| Outer tender (`america`) | 150 | 420 | 173 | 38 (6,574) | 12 | 4,500 / 600 | 128.2k (`3200h`, `850p`) | 42.0k (`12k×3.5`) | 296.4k | 95.0k | 57.8k | **722,340** | 2,100,000 | 680,000 | **+697,660 (33%)** |
| **Total** | **23,000** | — | **6,388** | **97,475** | — | **20.07M / 25.23M\*\*** | **439.0M** | **555.5M** | **553.1M** | **467.6M** | **244.5M** | **3,034.5M** | — | — | — |

*(\*Water tanker sells `25,000 t` at Vesta at `27.6 scrip/t` landed = `690,000`. \*\*Water total includes `1.0M t/yr` Mars/Earth ship water.)*

- **Independent prospector check:** Now **`25,294` scrip/call** (down from `72,000` in v1) — about `1.2` years of one worker's wage across a `5`-person crew sharing `68,000` voyage ore/salvage proceeds (`+24,706` net before hull amortization), calling ~`4×/yr`.
- **Implied fleet vs. `12M` off-Earth:** **`6,388` ships** carrying **`97,475` active crew** = **`0.81%`** of `12M` off-Earth residents (plus ashore maintenance/dispatch/port staff). Reasonable!
- **Simultaneous docked berths:** ~`252` ships at 4d mean stay (plus drydock bays).

## 3. External Balance (`1.5M` Residents, `M` scrip/yr)

| Line Item | Amount | Share | Notes |
|---|---:|---:|---|
| Propellant (`20.07M t @ 21`) | 421.4 | 9.3% | Ship refueling at Ceres |
| Water (`25.23M t @ 14`; `12M t` treaty @ `12` = `-24M`) | 353.3 | 7.8% | Vesta tankers (`20M t` = `54.8 L/p/d`), ship potable, `1M t` Mars/Earth |
| Port call services (repair, cargo, crew, fin, berth) | 2,259.9 | 49.8% | Bottom-up bills from calling fleet above |
| **Calling-fleet subtotal** | **3,034.5** | **66.9%** | **Alone supports `~1.02M` residents** |
| Non-call port exports (major refits/builds, Belt crew charters, Belt-Mars-Earth brokerage/escrow) | 1,500.0 | 33.1% | `550M` refits/builds (`repair-yard`) + `550M` crew charters (`belt-crews`) + `400M` clearing/escrow (`claims-houses`) |
| **Total Outside Income** | **4,534.5** | **100.0%** | **Port share = `82.9%` (`3,759.9M`); Water+Prop = `17.1%` (`774.7M`)** |
| Essential imports (`calibration_v2`, `1.5M` pop) | -3,991.0 | — | Food `1,533M`, robots `664M`, chips `642M`, plastics `361M`, drugs `363M`, parts `296M`, metals `71M`, med `60M` |
| Foreign dividends & Europe interest | -450.0 | — | Approximate opening baseline |
| **Net Balance (Income − Outflows)** | **`+93.5`** | — | Balanced (with `12M t @ 12` treaty discount: `+69.5M/yr`) |

## 4. Stress Tests (What Breaks)
- **Traffic `-25%` (`17,250` calls/yr = `47.3/d`):** Calling income drops to `2,275.9M` (plus non-call `1,125.0M` = `3,400.9M`) vs `4,441.0M` outflows → **`-1,040.1M/yr` deficit**. What breaks first: `repair-yard`, `hiring-hall`, `belt-crews`, and `claims-houses` cut staff and wages; `ceres-council` tax receipts fall; sustainable population drops toward **`~1.15M`** (or Ceres loses reserves until imports contract).
- **Fees `-25%` (same `63/d` traffic, price war vs rival stop):** Port fees drop to `1,694.9M` (plus non-call `1,125.0M` + unchanged fuel `774.7M` = `3,594.6M`) vs `4,441.0M` outflows → **`-846.4M/yr` deficit**. What breaks first: port firms run operating losses, dividends vanish, hiring stalls, sustainable population drops toward **`~1.21M`**.
- **Pure calling-fleet only (no non-call refits/charters/brokerage):** `3,034.5M` vs `4,441.0M` → **`-1,406.5M/yr` deficit** (supports **`~1.02M`** residents, not `1.5M`).

## 5. Workforce Shift (`occator-refinery` → Port Trades, Total Still `870,000` Jobs)
- `occator-refinery`: **`30,000 → 5,000`** (`-25,000`; `124k t/d` exports + domestic makeup at `48 t/worker/d` needs `~3.6–5k` workers).
- Moved `+25,000` into port trades:
  - `repair-yard`: `21,000 → 31,000` (`+10,000`)
  - `hiring-hall`: `31,500 → 38,500` (`+7,000`)
  - `port-office`: `24,000 → 28,000` (`+4,000`)
  - `belt-crews`: `60,000 → 62,000` (`+2,000`)
  - `claims-houses`: `51,000 → 53,000` (`+2,000`)
- Traffic (`port_calls_scale`) and population (`total_population`) remain **separate settings** in `calibration_v2.json`.
- `water_tonnes_per_worker_day` (`48.0`) stays a standalone input in `calibration_v2.json` so a deposit's Aurora 4X `accessibility` modifier (`0.1–1.0`) can multiply it directly in a future round (not built this round).

## 6. Honest `1 power unit = 1 MWh` Re-Run (`docs/minerals.md` & `msg_e1496a58832b`)
- **Decision adopted:** **`1 power unit = 1 MWh`** at **`5 scrip/MWh`** base (no cheap-fusion handwave). `propellant_type` is one switchable setting in `calibration_v2.json` (`"h2o2"` built now; `"water_thermal"` reported below for comparison).
- **Wage sanity check (`5 scrip/MWh` vs `74 scrip/shift`):** `74 / 5 = 14.8 MWh/shift` — about **`3×` cheaper than Earth wholesale** (`$220/shift ÷ $45/MWh = 4.9 MWh/shift`) and **`10×` cheaper than Earth retail** (`$150/MWh = 1.5 MWh/shift`). Modest industrial-nuclear discount for dedicated co-located reactors without long-distance grid transmission. (At Earth wholesale `15 scrip/MWh`, `h2o2` fuel would hit `~110 scrip/t` and push bulkers negative at `-16k/call`.)
- **Restated station power loads in `MWh/day` (`1.5M` residents, `h2o2`):**
  - Propellant electrolysis + melting (`55,000 t/d × 6.16 MWh/t`): **`338,800 MWh/d` (`14.12 GW`)** → `618.3M/yr` *(vs `water_thermal`: `0.35 MWh/t` = `19,250 MWh/d` / `0.80 GW`)*
  - Net water melting (`150,000 t/d × 0.16 MWh/t`): **`24,000 MWh/d` (`1.00 GW`)** → `43.8M/yr`
  - Households (`1.5M × 0.032 MWh/p/d` = `32 kWh/p/d`, ~`2.5×` U.S. residential): **`48,000 MWh/d` (`2.00 GW`)** → `87.6M/yr` (billed at full `5 scrip/MWh`)
  - Air plant scrubbers/lights/pumps (`8 MWh/500res/d`): **`24,000 MWh/d` (`1.00 GW`)** → `43.8M/yr`
  - Port shore power, drydock welding, cranes & habitats: **`36,000 MWh/d` (`1.50 GW`)** → `65.7M/yr`
  - **Total (`h2o2`):** **`470,800 MWh/d` = `19.62 GW`** (`~20 × 1 GW` reactors, **`10,000` staff** at `0.51 workers/MW`, shifted `+4,000` from `retail-guild 87k → 83k` so total stays `870,000`). **Total (`water_thermal`):** **`151,250 MWh/d` = `6.30 GW`** (`~6–7 × 1 GW` reactors).
- **Ship balance sheets & estimated calls lost (`h2o2` @ `49 scrip/t` vs `water_thermal` @ `17 scrip/t` vs old `21 scrip/t`):**

| Ship Class | Old Bill (`21`) | `h2o2` Bill (`49`) | `h2o2` Net (Margin) | Est. Calls Lost\* | `water_thermal` Bill (`17`) | `water_thermal` Net (Margin) |
|---|---:|---:|---:|---:|---:|---:|
| Belt bulker | 134,160 | **167,760** (+25.0%) | +57,240 (18.5%) | 684 / 7,800 | 129,360 | +95,640 (30.9%) |
| Freighter | 363,380 | **424,980** (+17.0%) | +215,020 (23.4%) | 66 / 2,600 | 354,580 | +285,420 (31.0%) |
| Liner | 394,890 | **445,290** (+12.8%) | +314,710 (26.7%) | 12 / 650 | 387,690 | +372,310 (31.6%) |
| Prospector | 25,294 | **31,454** (+24.4%) | +18,546 (27.3%) | 938 / 11,000 | 24,414 | +25,586 (37.6%) |
| Water tanker | 482,520 | **507,720** (+5.2%) | +72,280 (10.5%) | 15 / 800 | 478,920 | +101,080 (14.6%) |
| Outer tender | 722,340 | **848,340** (+17.4%) | +571,660 (27.2%) | 4 / 150 | 704,340 | +715,660 (34.1%) |
| **Total Calling** | **3,020.5M** | **3,582.3M** (+561.8M) | — | **1,719 (7.5%)** | **2,940.3M** (-80.3M) | — |

*(\*Illustrative total-bill elasticity: `-0.35` on fuel-sensitive bulkers/prospectors/tankers, `-0.15` on freighters/liners/tenders.)*
- **Council interests (3-way split):** Water families (`occator-refinery`, export margins & cheap power), port money (`repair-yard`, `hiring-hall`, `port-office`, `belt-crews`, `claims-houses`, cheap fuel & turnaround investment), and **reactor owners** (`ceres-power`, adequate power tariffs & plant upkeep) now lobby separately in `_run_monthly_council_budget()`.
- **Closed paper audit (`h2o2`, `19.62 GW`, `10,000` power staff):** All **19/19** firms positive (`ceres-power +93.2M`, `occator-refinery +122.8M`), Council **`+0.4M`**, `ceres-credit` `22.10% CAR`, `usna-finance` `17.23% CAR` (`232.3M` equity), exact `Paid == Received` (`65,841.3M`).
