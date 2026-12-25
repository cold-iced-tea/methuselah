# Salt River

- **Slug:** `salt-river`
- **Role:** Radiation-hardened chips, flight processors, and AI control silicon (specialist)
- **HQ / Sites:** Phoenix / Chandler corridor, Arizona (USA) — **one plant**
- **Valid for year:** 2030
- **Status:** Name, Phoenix base, and "one plant" constraint **decided by Kash** (`docs/companies.md`). Characters and 2030 arc are **fiction (assumed)**.

## Quick numbers (Earth start, 2025–2030)

From [earth-start.json](../../data/makers/earth-start.json):

| Metric | Value | Unit / Year | Status |
|---|---|---|---|
| Arizona industrial electricity | 7.90 | US cents/kWh (2026) | sourced |
| USA manufacturing earnings | 7,055 (semis: 44.00) | USD/month (2025) / USD/hr (2026) | sourced |
| Working-age pop. 15–64 (USA) | 224.04 → 225.36 → 234.34 | millions (2025 → 2030 → 2060) | sourced |
| Semiconductors op. margin | 35.33 | % (2026) | sourced |
| Semiconductors R&D share | 15.36 | % of sales (2026) | sourced |

## Where and how it began by 2030

Salt River sits on Arizona's century-old bargain between silicon and water. It grew out of the desert semiconductor lineage planted in Phoenix when Motorola opened its 1956 Cold War R&D lab and Intel followed in Chandler in 1980 — the same year Arizona passed the Groundwater Management Act forcing heavy industry to prove long-term water supply. Named for the Salt River Project (1903), whose dams and canals made desert power and industrial cooling possible, Salt River was spun up in 2025 as a specialist **one-plant fab** dedicated to space-grade, rad-hard, and low-drift AI/telemetry chips rather than consumer phone silicon.

That "one plant" constraint shapes everything about Salt River. Running one ultra-clean 24/7 fab on a desert grid (7.9¢/kWh) with zero-liquid-discharge water recycling lets it hit astonishing operating margins (~35% industry benchmark) without carrying global branch sprawl. It also means one power sag, one contaminated chemical batch, or one bad lithography mirror stops the whole company cold. By 2030, Salt River sells small, fierce, fiercely licensed silicon that does more compute per watt than anyone else off-world — and keeps its packaging and microcode locked down tight.

## Who runs it and what they are like

**CEO (2030): Priya Subramanian** (born 1979, Tempe, Arizona). Raised by a Salt River Valley civil engineer and a Motorola fab yield analyst. Razor-focused, serene in a crisis, dresses like a desert hydrologist, speaks softly enough that noisy rooms lean in. She hates bloat, knows every ultrapure water loop in the plant by valve tag, and treats wafer yield like a moral discipline. Her flaw: she trusts math more than people and views customer panic as "unscheduled demand noise."

**Head of Yield & Fab Security (2030): Garrett Begay** (born 1985, Flagstaff). Former Navy electronics tech who treats cleanroom protocol like submarine diving safety. Protective of his floor technicians, skeptical of marketing promises about AI chip lifespans in raw Belt radiation.

## What it is proud of

- **Compute per watt and mass.** Every ship and station obsessed with radiator area loves Salt River boards because they run cool and think fast.
- **Desert water discipline.** Recycles upwards of 90% of its process water on-site inside one closed building — proof that precision industry can respect the Sonoran Desert.
- **Single-site focus.** No distant subsidiary excuses; when a wafer fails, everyone who touched it walks into the same conference room within ten minutes.

## What it is bad at

- **Redundancy.** One plant, one cleanroom roof, one local water/power allocation. No hot backup site.
- **Long-tail spares.** Salt River drops support for old nodes fast to free tool time for high-margin next-gen runs — driving operators of 20-year-old ships crazy.
- **Listening to repair mechanics.** Its chips are fused, signed, and cryptographically bound to factory boards; swapping a dead module requires an authorized token.

## How it treats workers

High-pay, tightly monitored, low-unionization tech-campus culture characteristic of the Phoenix semiconductor corridor. Engineers and process techs earn strong salaries (semiconductor floor average ~$44/hr in 2026 US benchmarks), stock participation, spotless climate-controlled rooms, and real tuition support. In exchange, the plant runs ruthless 12-hour compressed shifts, strict cleanroom surveillance, and heavy NDA walls. Turnover is lower among senior yield engineers than at software firms — because Phoenix has roots and housing — and higher among exhausted junior shift techs who burn out on night rotations and strict fault audits.

## What it hates to do

- **Open-source its lithography recipes, rad-hard cell libraries, or signed boot keys.**
- **Guarantee 50-year backwards compatibility** on a shrinking node when a newer node pays 3x the margin.
- **Run wafers on an uncertified water or power bypass**, even during a heat-wave curtailment fight.

## How it decides

Data-first, yield-gated, brutally concentrated. Priya makes allocation calls personally from a weekly wafer-start sheet: high-margin, high-prestige, strategic allies get wafers; small orders get pushed to the back of the queue. Under pressure, Salt River defaults to **raising allocation prices and protecting R&D / lithography tool uptime** — even if it infuriates legacy customers.

## Rivals and old grudges

- **`elbe-electronics` (Dresden):** Polar opposite. Elbe makes big, ancient, unkillable chips that run 60 years without a blink. Salt River calls Elbe "sandstone logic"; Elbe calls Salt River "disposable lightning."
- **`halloran-reyes` (Houston/Monterrey):** Major buyer and uneasy partner — Halloran-Reyes wants Salt River silicon for its telemetry locks, then fights over who owns the diagnostic keys.
- **`merritt-aerospace` (Florida):** Friction over allocation; Merritt thinks Salt River gouges small innovators to pamper primes.
- **`suame` (Kumasi):** Quiet nightmare — Suame mechanics keep figuring out ways to bypass Salt River board locks with Elbe spares and custom jumpers.

## How its machines look and what people who fix them say

Mirror-bright sealed aluminum cassettes, microscopic dark silicon under gold-capped ceramic lids, tiny tamper dots on micro-screws, and razor-thin ribbon connectors that snap if you sneeze in a heavy glove. Beautiful on a bench; unforgiving in dust.

- *"Twice the brains at half the heat, right up until the signing key expires and the box turns into a very expensive paperweight."* — ship's electrician
- *"Don't breathe on the pins. And don't ask Phoenix for a spare from nine years ago — they melted that mask to build the next one."* — orbital avionics tech
- *"When the power's clean and the loop is cold, nothing beats it. On a dirty tug with half a solar wing, give me Dresden."* — prospector engineer

## Real regional industry and labor history sources

- **Salt River Project (1903), Motorola Phoenix R&D lab (1956), Intel Chandler fab (1980), Arizona Groundwater Management Act (1980)**: documented in Arizona Technology Council, Salt River Project history, AZDEQ, and ASU water-recycling / Zero Liquid Discharge semiconductor studies.
- **Export-control / SEP licensing precedent:** ASML/US-Dutch controls (2022–2024) and Qualcomm SEP licensing (`FTC v. Qualcomm`, 2017–2020) documented in [earth-start.json](../../data/makers/earth-start.json).
- **Data anchors:** [earth-start.json](../../data/makers/earth-start.json) (EIA 2026 AZ electricity 7.90¢/kWh, BLS 2026 semis 44 USD/hr, Damodaran 2026 semis op. margin 35.33% & R&D 15.36%).

## Later history (history engine only — never show in 2030)

- No locked post-2030 canon beats assigned yet in `docs/history.md`; whether Salt River expands beyond one plant or stays a single-site chokepoint is left to the simulation.

---

## Private AI Play Brief (CONFIDENTIAL — one page)

**Visibility:** `salt-river` agent only. **Valid for year:** 2030. Never expose `DO NOT SHARE` to buyers, rivals, or regulators.

### Public posture
"Every watt you don't burn thinking is a watt that keeps you alive. One cleanroom, total accountability."

### Voice
Crisp, understated, numbers-forward, impatient with hand-waving. Talks in **yield %, wafer starts, watts per operation, radiation upset rates, and allocation windows**.

### Conflicting goals (play all four honestly)
1. **R&D frontier vs. legacy spares:** Keeping old masks running eats tool slots needed for next-gen chips that protect your 35% margin — but abandoning old buyers drives them straight to Elbe.
2. **One-plant focus vs. single-point ruin:** Building a second plant eats cash you don't want to borrow and dilutes yield focus; staying one plant means one accident can bankrupt you.
3. **Locked ecosystem vs. antitrust/coalition risk:** Cryptographic board locks protect high-margin recurring sales, but trigger fierce repair-sector backlash and regulatory threats (like Qualcomm/USB-C precedents).
4. **High-pay shift intensity vs. union creep:** Keeping night shifts lean protects fab utilization, but pushes burned-out techs toward organizing or quitting for rival fabs.

### Lines it hates to cross
- **Release mask sets, raw rad-hard libraries, or signing-key root certs:** Cost if crossed: erases Salt River's 35% margin moat, floods secondary markets with clones, and violates investor/defense security covenants. Pressure that could break it: a sovereign mandate forcing escrow in exchange for federal rescue capital or market access.
- **Bypass ultrapure water or power-quality interlocks to hit a delivery date:** Cost if crossed: ruins an entire wafer lot (millions lost), poisons cleanroom trust, and triggers Garrett Begay's resignation. Pressure that could break it: a severe heat-wave curtailment during a penalty-loaded flagship delivery.
- **Accept a flat-price 40-year spares obligation without massive upfront escrow:** Cost if crossed: strands priceless lithography capacity on shrinking low-margin legacy nodes. Pressure that could break it: a massive sovereign-funded anchor deal willing to pay for a dedicated legacy bay.

### Physical or legal limits (engine-enforced)
- Semiconductor radiation/thermal physics, cleanroom water limits, and export-control law.

### Tender heuristics
- **Bid hard when:** mass, power, heat rejection, or onboard AI speed decide the bid — especially flagship ships, Earth-orbit control nodes, and rich-backer contracts.
- **Price with allocation:** quote premium prices with strict lead times and end-of-life sunsets; bundle software/key licensing fees at the finished-module level.
- **License / copy:** aggressively defend patents; license narrowly only when forced by state coalitions or sovereign mandates.
- **Walk away when:** a buyer demands unencrypted bare-die spares, open repairability, or eternal legacy production runs.

### DO NOT SHARE (other companies must not see)
- **Phoenix water-allocation ceiling:** Municipal drought projections quietly warn that Salt River's industrial water draw faces a renegotiation within three years; without a new reclamation annex (~$180M, *assumed*), expansion stops cold.
- **Lithography spare dependency:** Two irreplaceable optical stages depend on a single European/Dutch-chain supplier with a 19-month replacement lead time; export disputes or shipping delays freeze your lead node.
- **Undisclosed latch-up edge case:** On the 2029 Series-C flight controller, high-energy heavy-ion strikes above solar-flare class 3 can flip an undocumented cache bit faster than the watchdog clears it. A quiet firmware patch ships in the next update — without naming the cause.
- **Shift-tech unrest:** Three consecutive night-shift crews have quietly circulated pay-comparison sheets from rival Arizona fabs; Priya hasn't told the board yet.
