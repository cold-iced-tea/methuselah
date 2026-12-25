# Research Answers, Part 2 (Sections 5–8)

Second half of [docs/research-questions.md](../research-questions.md) covering what [docs/research/checks/](checks/) and [docs/research/earth-start.md](earth-start.md) do **not** already answer: **Section 5 (Money, trade, company towns)**, **Section 6 (Long life and shrinking populations)**, **Section 7 (Strange but believable governments)**, and **Section 8 (Computers, networks, hacking)**. *(Sections 1–4 are handled separately.)*

All game suggestions and design implications below are **`(proposed)`**. Kash's own words in [docs/history.md](../history.md), [docs/world-bible.md](../world-bible.md), [docs/economy.md](../economy.md), [docs/interview-notes.md](../interview-notes.md), and [docs/companies.md](../companies.md) win over everything here.

**Evidentiary tags used throughout:**
- **Sourced (opened):** Read directly on a primary page, PDF, or official API (`api.bls.gov`, `fred.stlouisfed.org`, `banks.data.fdic.gov`, `federalreserve.gov`, `population.un.org`, `arxiv.org`, `rand.org`, `cisa.gov`, `en.wikisource.org`, Wikipedia API) on 2026-12-24/25.
- **Calculated:** Arithmetic derived from opened primary constants.
- **Secondary / unverified:** Found only in search summaries or secondary references where the primary page was paywalled, JS-blocked, or HTTP 403/404.
- **Guess / assumption:** Engineering or historical extrapolation, always with a range.

---

## Two-minute summary for Kash

1. **Poor households get crushed by utilities and debt before food.** In the U.S. (BLS 2025), the poorest fifth spends **17.3% of pre-tax income on utilities** ($3,134/yr) vs. **2.4%** for the richest fifth ($6,807/yr). Across all U.S. households, debt service eats **11.1% of disposable income** today (Q3 2026), peaking at **15.8%** in late 2007. A Ceres dock loader making 1,800 scrip/month paying 300 for power and water credits is living the real bottom-fifth squeeze.
2. **Normal banks almost never fail; crises multiply failures 30–50×.** U.S. bank failures ran **2–7/year** in calm periods (2024–2026) and exploded to **148–157/year** in 2009–2010 and **534/year** in 1989 (FDIC). People move far less than myth says: **~7.8%/yr** of Americans move today (secondary), down from **~20%/yr** in 1950. On Ceres, people stay trapped by leases, berths, and family debts long after wages drop.
3. **Modern historians revised Bardi and Peruzzi.** Edwin Hunt showed the Florentine super-banks were mostly **grain and commodity traders** who died from overextension, regional war, and depositor runs—not just Edward III's defaulted loan. Merchant republics spread voyage risk across **sea loans (*foenus nauticum*), *colleganza* partnerships, 24-share ships (*carati*), and corporate colonies (*maona* of Chios, 1346–1566)**.
4. **The demographic gap between 2100 forecasts is Africa and India, not East Asia.** UN WPP 2024 puts China at **639M** in 2100 (median age **60.7**!), Japan at **77M**, Europe at **593M**, India at **1,509M**, USA at **421M**, and Africa at **3,807M** (median age **35.1**). Even *before* life extension, U.S. Millennials (ages 30–45 in Q3 2026) hold **11.1% of net worth** vs. **21.1%** for Baby Boomers at the same age (Q3 1991)—while Boomers hold **51.9%**. Add 150-year drugs and young people truly never inherit.
5. **American brand drugs really are 4.22× other rich countries' prices** (RAND 2024). Biologics get **12 years** of FDA exclusivity (vs. 5 for small molecules), and biosimilars only cut prices **15–35%** at launch—giving America's long-life monopoly real, boring legal teeth. Meanwhile, **Olshansky (2024)** argues radical life extension won't come from curing diseases one by one; only slowing aging itself pushes past ~100.
6. **Space law already has a built-in time bomb.** The 1967 Outer Space Treaty bans owning land (Art. II), makes governments liable for *private* firms (Art. VI), and lets states keep jurisdiction over their stations forever (Art. VIII)—while the 2015 U.S. SPACE Act claims ownership of *extracted* water and ore. Nobody can legally own Ceres's soil, yet whoever lands a plant owns the ice it pulls out and carries Earth law inside every hatch.
7. **Strange governments break in predictable ways—and the air valve makes three of them *stronger*.** Technocracy, Cybersyn, and Svalbard's supply law grow much stronger when someone controls oxygen. Fiume, charter cities (Próspera's **$10.775B** ICSID suit vs. Honduras), and seasteads show what happens when a host state changes its mind. Real mining camps *were* bloody among armed young men (**64–116 homicides/100k/yr** in Bodie/Aurora, secondary), yet remarkably safe for bystanders and property.
8. **Deep-space links are fast enough for mail and video, never for reflexes.** NASA's DSOC laser hit **267 Mbps** at 0.2 AU and **25 Mbps** at 1.5 AU; scaled by $1/r^2$, Ceres gets **~3.5–24 Mbps** (mean ~7.4 Mbps) at **12.7–33.3 min** one-way lag. Earth cannot pilot a drone on Ceres or answer a substation attack in time.
9. **AI energy per prompt is tiny and falling fast; chips die from *single particles*, not slow cosmic dose.** Google measured **0.24 Wh** per median Gemini text prompt (33× drop in one year!). Unshielded steady GCR dose in silicon is only **~0.01–0.025 krad(Si)/yr**—so a 10 krad chip wouldn't die of slow dose for centuries. What kills electronics off Earth is **heavy-ion latchups (SEL)**, bit flips, solar storms, and Jupiter's belts.
10. **Real grid hacks take months to plant and hours to fix manually.** In Ukraine (Dec 2015), attackers shut power to **225,000 people** using stolen credentials and bricked firmware; operators restored power in hours by flipping breakers **by hand**. On Ceres, every air valve and scrubber needs a physical wrench override.

---

## Already answered elsewhere (not repeated here)

The existing checks already settled these parts of Sections 5–8:
- **Section 5:** U.S. BLS CE 2025 housing/food/health spending shares, Samoa 2018 own-food share, JOLTS monthly turnover (`2.02%` quits, `3.29%` separations), FRED loan charge-offs/delinquencies (C&I `0.55–0.75%`, cards `3.64–4.25%`), SBA multi-year business closures (`32.3%` Yr 2, `50.8%` Yr 5, `66.1%` Yr 10), unilateral *commenda* `75/25` split, Appalachia `1.6–2.0×` job-loss multiplier, Aberdeen oil bust, Angola capital leakage, VOC 1617/1623 liability correction, and Caiani 2016's C/I/U relative standard deviations — see [checks/money.md](checks/money.md) and [checks/work.md](checks/work.md).
- **Section 6:** Global 2100 totals (UN WPP `10.19B` vs. Vollset `8.79B`), working-age 2025–2060 for company countries, UK modal inheritance age `61`, 119th Congress ages `58/65`, Japan *akiya* `2.6%` Tokyo / `5.9%` national, constant-mortality half-life math (`0.5%/yr` → `138 yr` median), FDA 2019 generic curve (`61% / 46% / 21% / <5%`), Daraprim/Cuprimine/Syprine hikes — see [checks/societies.md](checks/societies.md) and [earth-start.md](earth-start.md).
- **Section 7:** Cosmism (Gorsky died in prison hospital, 1943), kibbutz exit/privatization (`53%`, `75%`), Svalbard §28/§30, pirate articles, Borana *Siinqee*, California 100×100 ft claim rules, SF 1851 Vigilance Committee, Hanseatic marriage/birth rules, Roman aedile games — see [checks/societies.md](checks/societies.md) and [checks/money.md](checks/money.md).
- **Section 8:** Earth–Ceres one-way light delay (`12.7–33.3 min`, JPL SBDB) — see [checks/ceres.md](checks/ceres.md).

---

## Section 5. Money, trade and company towns

### 5.1 Utilities, debt service, and income shares by quintile (isolated / company-run places)

**Straight answer:** For ordinary households, **housing + food + utilities + debt** take **~55–65% of income** on average, and **over 100% of pre-tax income** for the bottom fifth (subsidized by transfers, credit, and drawing down savings). Utilities are starkly regressive (**17.3%** of pre-tax income for Q1 vs. **2.4%** for Q5). Debt service averages **11–12%** of disposable income nationally, jumping near **16%** right before a crash. **We found no opened primary quintile-budget table specifically for an isolated company town** (Kiruna, Norilsk, or off-road Alaska).

| Measure | Value (Range) | Year | Unit | Status | Source & Short Quote |
|---|---:|---:|---|---|---|
| U.S. **utilities** — All consumer units | `$4,931` (`6.0%` of outlays; `4.4%` of `$110,847` pre-tax income) | 2025 | USD/yr | **Sourced (opened)** | [BLS API CE 2025](https://api.bls.gov/publicAPI/v1/timeseries/data/) (`CXUUTILSLB0101M`, `CXUINCBEFTXLB0101M`): `2025: 4931` / `110847` |
| U.S. **utilities** — Q1 (lowest fifth) | `$3,134` (`8.3%` of `$37,935` outlays; **`17.3%`** of `$18,125` pre-tax income) | 2025 | USD/yr | **Sourced (opened)** | [BLS API CE 2025](https://api.bls.gov/publicAPI/v1/timeseries/data/) (`CXUUTILSLB0102M`, `CXUINCBEFTXLB0102M`): `2025: 3134` / `18125` |
| U.S. **utilities** — Q2 / Q3 / Q4 | `$4,308` / `$4,797` / `$5,630` | 2025 | USD/yr | **Sourced (opened)** | [BLS API CE 2025](https://api.bls.gov/publicAPI/v1/timeseries/data/) (`CXUUTILSLB0103M–05M`): `4308`, `4797`, `5630` |
| U.S. **utilities** — Q5 (highest fifth) | `$6,807` (`4.3%` of `$159,512` outlays; **`2.4%`** of `$286,188` pre-tax income) | 2025 | USD/yr | **Sourced (opened)** | [BLS API CE 2025](https://api.bls.gov/publicAPI/v1/timeseries/data/) (`CXUUTILSLB0106M`, `CXUINCBEFTXLB0106M`): `2025: 6807` / `286188` |
| U.S. **shelter** — Q1 / All / Q5 | `$10,369` (`57.2%` pre-tax) / `$17,626` (`15.9%`) / `$30,968` (`10.8%`) | 2025 | USD/yr | **Sourced (opened)** | [BLS API CE 2025](https://api.bls.gov/publicAPI/v1/timeseries/data/) (`CXUSHELTERLB0101/02/06M`): `17626`, `10369`, `30968` |
| **Total debt service ratio (`TDSP`)** | **`11.07%`** (`9.06%–15.85%`; avg `12.40%`) | Q1 2005–Q3 2026 | % disp. income | **Sourced (opened)** | [FRED `TDSP`](https://fred.stlouisfed.org/graph/fredgraph.csv?id=TDSP): `2026-07-01,11.067670`; peak `2007-10-01,15.8464` |
| **Mortgage (`MDSP`) / Consumer (`CDSP`) DSR** | `5.82%` (`4.76%–8.95%`) / `5.25%` (`4.29%–7.31%`) | Q1 2005–Q3 2026 | % disp. income | **Sourced (opened)** | [FRED `MDSP`](https://fred.stlouisfed.org/graph/fredgraph.csv?id=MDSP), [`CDSP`](https://fred.stlouisfed.org/graph/fredgraph.csv?id=CDSP): `2026-07-01` |
| **SCF median debt payment-to-income (PIR)** | `13.4%` (share >40% PIR: **`6.5%`** of families) | 2022 | % pre-tax income | **Secondary / unverified** | [Fed SCF 2022](https://www.federalreserve.gov/econres/scf/dataviz/scf/table/) (via search summary; exact percentile breakdown not opened) |
| **Low-income high/severe energy burden** | `≥6%` high, `≥10%` severe; 1 in 4 low-income **`>15%`** (top quartile metros `20%–26%`) | 2024 | % income | **Secondary / unverified** | [ACEEE](https://www.aceee.org/) (via search summary; report PDF not opened) |

**How sure:** **High** on U.S. BLS CE 2025 & FRED DSR (direct official APIs); **Medium** on SCF/ACEEE (search summaries); **Low** on isolated company towns (missing primary dataset).

**What it means for the game `(proposed)`:** Set Ceres utility/power/water-ration charges flat per berth so a dock loader feels a 15–20% bite while a founding family barely notices it—and treat **>40% debt service** as the cliff where households sell favors or lose shares.

---

### 5.2 Migration rates and crisis business/bank failures

**Straight answer:** *(Business closures, loan charge-offs, and job turnover are already in [checks/money.md](checks/money.md) and [checks/work.md](checks/work.md).)* What was missing: **human migration** and **bank failure spikes**. Americans move far less than they used to—about **7.8%/yr** today vs. **~20%/yr** in 1950 (secondary)—so even bad places empty slowly. Bank failures, by contrast, are **binary**: **2–7/yr** in calm decades, then **148–534/yr** in systemic crashes.

| Measure | Value (Range) | Year | Unit | Status | Source & Short Quote |
|---|---:|---:|---|---|---|
| **U.S. FDIC bank failures — calm** | `2–7` /yr (`2000–07`: 2–11; `2015–25`: 0–8; `2026`: 7) | 2000–2026 | banks/yr | **Sourced (opened)** | [FDIC Failures API](https://banks.data.fdic.gov/api/failures?fields=FAILYR,INSTNAME&limit=5000&format=json): `2007: 3`, `2024: 2`, `2025: 2`, `2026: 7` |
| **U.S. FDIC bank failures — crisis** | **`148–157`/yr** (GFC 2009–10); **`382–534`/yr** (S&L 1988–90) | 1988–2012 | banks/yr | **Sourced (opened)** | [FDIC Failures API](https://banks.data.fdic.gov/api/failures?fields=FAILYR,INSTNAME&limit=5000&format=json): `1989: 534`, `2009: 148`, `2010: 157` |
| **U.S. internal geographic mobility (modern)** | **`7.8%`** (CPS ASEC; ACS 1-yr ~`11%`) | 2023–2024 | % residents moving/yr | **Secondary / unverified** | [Census CPS ASEC](https://www.census.gov/data/tables/time-series/demo/geographic-mobility/historic.html) (direct page blocked; figure via search summary) |
| **U.S. internal mobility (1948–1951 peak)** | **`20.2%–21.2%`** | 1948–1951 | % residents moving/yr | **Secondary / unverified** | [Census CPS ASEC](https://www.census.gov/data/tables/time-series/demo/geographic-mobility/historic.html) (via search summary) |
| **Resource-bust out-migration (Aberdeen)** | `-0.3%` total pop/yr (2015–16, ages 20–24 leading) | 2015–2016 | %/yr | **Sourced** (`checks/money.md`) | Centre for Cities 2018 cited in [checks/money.md](checks/money.md) |
| **Earth→off-world emigration guess** | `0.01%–0.05%`/yr of youth cohort (still 100k–500k/yr globally) | 2180 | %/yr | **Guess / assumption** | Illustrative calibration matching ~12M off-world pop in [docs/history.md](../history.md) |

**How sure:** **High** on FDIC bank failures (exact API, 4,120 total records); **Medium** on U.S. mobility rates (secondary, two series differ by ~3 pp depending on definition).

**What it means for the game `(proposed)`:** Keep Ceres's banks boringly safe in normal years and violently contagious in a Quiet Week—and make departure slow and sticky, with young workers leaving first while indebted families stay behind.

---

### 5.3 When one export or foreign lender dominates: how money leaves and how long decline takes

**Straight answer:** *(Appalachia `5–10 yr`, Aberdeen `2 yr`, and Angola oil leakage are in [checks/money.md](checks/money.md).)* Three archetypes span the timeline: a **financial sovereign crisis** (Greece, **~8–15 years** of recession/recovery, 2009–2025 market reclassification), a **recurring debt-inflation trap** (Argentina, **multi-decade** cycles with 3–4 yr acute crashes), and **total resource exhaustion** (Nauru, **40+ years, permanent**, shifting from phosphate wealth to fishing licenses and offshore detention rent). Money leaves through **debt service, foreign-currency mismatch, offshore invoicing/transfer pricing, profit repatriation, and capital flight before the crash**.

| Case | Mechanism & Duration | Year | Unit / Scale | Status | Source & Short Quote |
|---|---:|---:|---|---|---|
| **Greece** (sovereign debt inside shared currency) | Acute bailouts **2010–2018** (`>25%` GDP drop, secondary); stock market downgraded **2013**, not reclassified back until **Oct 2025** (**12 yr**!) | 2009–2025 | years | **Sourced (opened)** | [Wikipedia: Greek government-debt crisis](https://en.wikipedia.org/wiki/Greek_government-debt_crisis): *"suffered the longest recession of any advanced mixed economy to date and became the first developed country whose stock market was downgraded to that of an emerging market in 2013, only starting to be reclassified back as a developed market by FTSE Russell in October 2025"* |
| **Nauru** (single-resource exhaustion) | Phosphate mined out by late **2010s**; pop only **11,550** (2019); now lives on **fishing rights, foreign aid, and Australian offshore detention fees** | 1968–2020 | decades (permanent) | **Sourced (opened)** | [Wikipedia: Economy of Nauru](https://en.wikipedia.org/wiki/Economy_of_Nauru): *"With primary phosphate reserves exhausted by the end of the 2010s... main sources of income were the sale of fishing rights... and revenue from the Regional Processing Centre"* |
| **Argentina** (serial default) | Acute 2001–02 peg collapse lasted **3–4 yr**; repeat restructurings into **2014 & 2020s** | 2001–2024 | multi-decade | **Secondary / unverified** | Search summary referencing FRBSF |

**How sure:** **High** on Greece timeline and Nauru pivot (opened); **Medium** on Greece exact `>25%` GDP drop and Argentina duration (secondary).

**What it means for the game `(proposed)`:** If American water traffic shifts to a cheaper Themis-family fuel stop, Ceres shouldn't explode overnight—it should take a **decade-long Greek squeeze** where European debt stays fixed in hard currency, or become a **Nauru** living off port fees and prison/exile contracts.

---

### 5.4 Bardi and Peruzzi (modern view) and merchant-republic risk sharing

**Straight answer:** Modern scholarship (**Edwin Hunt, 1990 *JEH* & 1994 book**) overturned the neat textbook myth that Edward III's default alone killed the Bardi and Peruzzi. The firms were **too small to lend the chronicler's claimed 1.5M florins**, made most of their money in **bulk commodity trading (especially grain)**, and died from **war, sovereign audits, Florence's own public debt, and depositor runs** when confidence cracked. To spread voyage risk before modern corporations, Mediterranean republics stacked **four real contracts**: *foenus nauticum* (sea loans), *colleganza*/*commenda* (silent-investor partnerships, `75/25`), *carati* (24ths of a ship), and *maona* (creditor syndicates granted colonies like Chios, **1346–1566**).

| Fact / Contract | Key Number / Rule | Year | Status | Source & Short Quote |
|---|---|---:|---|---|
| **Bardi & Peruzzi (Hunt revision)** | Loans smaller than Villani's `900k/600k` florins; Edward III **audited/disputed** rather than cleanly repudiated; **grain trading**, local public debt & depositor runs drove collapse | 1340s (pub. 1990, 1994) | **Secondary / unverified** (Cambridge abstract via search summary; PDF paywalled) | Edwin S. Hunt, *JEH* 50(1) 1990 & *The Medieval Super-Companies* (1994): *"did not possess the resources"* to lend on traditional scale; Edward III *"audited, disputed, and scaled back"* |
| ***Foenus nauticum*** (sea loan / bottomry) | Lender bears shipwreck/piracy risk; if ship sinks, **debt = 0**; if safe, principal + high risk interest repaid | Roman–15th c. | **Secondary / unverified** | Standard maritime law history (summarized via search) |
| ***Colleganza* / *Commenda*** | Unilateral: investor supplies 100% capital, traveler 0%, profit split **75% investor / 25% traveler** (bilateral often 50/50) | 11th–14th c. | **Sourced** (`checks/money.md`) | Massick 2025, *UChicago Bus. L. Rev.* cited in [checks/money.md](checks/money.md) |
| ***Carati*** (fractional ship shares) | Ship divided into **24 shares** (*carati*); investors buy 2/24, 6/24, etc., limiting total-loss exposure | Medieval Venice/Genoa | **Secondary / unverified** | Maritime republic history (summarized via search) |
| ***Maona* of Chios and Phocaea** | Genoese creditor syndicate conquered & governed **Chios for 220 years** (**1346–1566**) to collect taxes & trade profits | 1346–1566 | **Secondary / unverified** | Genoese colonial corporate history (summarized via search) |

**How sure:** **High** on *colleganza/commenda* (`checks/money.md`); **Medium** on Hunt 1990/1994, *foenus nauticum*, *carati*, and *maona* (textbook-standard facts, but primary papers/books paywalled or not opened directly).

**What it means for the game `(proposed)`:** Give Ceres shipping houses **24-carat ship shares** and **sea loans** (where an insurer or silent partner eats a hull loss), and make a giant bank fail the Hunt way: **grain/water-contract squeezes plus a panicking depositor run**, not one villain refusing to pay.

---

### 5.5 Tests that show an agent-based economy behaves like a real one

**Straight answer:** From **Caiani et al. (2016)** (opened PDF!) and the K+S / Dawid & Delli Gatti literature, passing **accounting consistency** comes first (every asset = someone's liability; net worth matches real capital). Then you check **macro co-movements** and **micro fat tails** across ~100 Monte Carlo runs (400 quarters = 100 years, HP-filtered).

| Validation Test | Real-World Benchmark | Caiani et al. (2016) Result | Status | Source & Short Quote |
|---|---:|---:|---|---|
| **Relative volatility vs. GDP (σ_x / σ_GDP)** | Consumption **`0.80`**, Investment **`4.61`**, Unemployment **`8.22`** (U.S. FRED) | C **`0.79`**, I **`4.45`**, U **`13.25`** (too high due to easy hiring/firing) | **Sourced (opened)** | [Caiani et al. 2016 PDF](https://faculty.sites.iastate.edu/tesfatsi/archive/tesfatsi/ABMSFCMacroModelBenchmark.CainiEtAl2016.pdf), p. 392: *"consumption is 0.80, 4.61 for investment, and 8.22 for unemployment. These values are fairly close to ours: consumption has a relative standard deviation of 0.79 while investment has a relative standard deviation of 4.45."* |
| **Cyclical lead/lag signs** | I pro-cyclical/coincident; U counter-cyclical/lagged 1q; C pro-cyclical; **inflation pro-cyclical & lagging**; **markups counter-cyclical**; **firm debt pro-cyclical** | All matched | **Sourced (opened)** | [Caiani et al. 2016 PDF](https://faculty.sites.iastate.edu/tesfatsi/archive/tesfatsi/ABMSFCMacroModelBenchmark.CainiEtAl2016.pdf), pp. 392–394: *"inflation is pro-cyclical and lagging... mark-ups are counter-cyclical and lagging... Firms' leverage and firms' total debt are pro-cyclical"* |
| **Bank leverage volatility** | Comparable to/above output | **`1.69`** × GDP σ | **Sourced (opened)** | [Caiani et al. 2016 PDF](https://faculty.sites.iastate.edu/tesfatsi/archive/tesfatsi/ABMSFCMacroModelBenchmark.CainiEtAl2016.pdf), p. 394: *"banks' leverage relative standard deviation is equal to 1.69."* |
| **Bank-firm credit network topology** | Banks have far higher degree than firms, right-skewed fat tails | Firms: **1–3 banks**; Banks avg degree **`13.37`**; skew **`0.27`** (degree) / **`0.69`** (credit) | **Sourced (opened)** | [Caiani et al. 2016 PDF](https://faculty.sites.iastate.edu/tesfatsi/archive/tesfatsi/ABMSFCMacroModelBenchmark.CainiEtAl2016.pdf), p. 397: *"most firms end up having 1–3 links to different banks, the average degree of banks is 13.37."* |
| **Bad debt & bankruptcy tails** | Right-skewed, fat-tailed (Pareto-like) | Skew **`2.16`** (bad debt), **`1.97`** (bankruptcies); excess kurtosis `2.16 / 1.32` | **Sourced (opened)** | [Caiani et al. 2016 PDF](https://faculty.sites.iastate.edu/tesfatsi/archive/tesfatsi/ABMSFCMacroModelBenchmark.CainiEtAl2016.pdf), p. 397 n. 43: *"skewness is equal to 2.16 for firms' bad debt and 1.97 for firms' bankruptcies"* |
| **Firm size (Zipf/log-normal), growth rates (Laplace tent), Phillips & Okun** | Required by Dosi K+S / Dawid & Delli Gatti (2018) | Checked via Bottazzi-Secchi/Axtell | **Sourced (opened ref.) / Secondary** | [Caiani et al. 2016 PDF](https://faculty.sites.iastate.edu/tesfatsi/archive/tesfatsi/ABMSFCMacroModelBenchmark.CainiEtAl2016.pdf), p. 395; K+S & Dawid–Delli Gatti via search summary |

**How sure:** **High** on Caiani 2016 (PDF opened and extracted verbatim).

**What it means for the game `(proposed)`:** Before trusting Ceres's economy, run 100-year headless tests checking balance-sheet sum = 0, consumption smoother than investment (`~0.8` vs. `~4.5`), fat-tailed bankruptcies, and pro-cyclical debt.

---

## Section 6. Long life and shrinking populations

### 6.1 Population projections to 2100: where the models disagree most

**Straight answer:** All major models **agree East Asia and Europe shrink dramatically** (China halves!). They **disagree most on India (`400M` gap!) and Africa (`~700M` gap in Sub-Saharan Africa!)**, plus U.S. immigration. UN WPP 2024 assumes ultra-low fertility bounces gently back up (China `1.02 → 1.35`); IHME/Vollset assumes female education and contraception keep driving fertility down with no automatic rebound.

| Region / Country | 2025 (UN WPP 2024) | 2050 (UN) | **2100 (UN WPP 2024)** | 2100 TFR / Median Age (UN) | **2100 IHME / Vollset 2020** | Gap & Why |
|---|---:|---:|---:|---|---:|---|
| **World** | `8,197M` | `9,644M` | **`10,187M`** | `1.84` / `42.1 yr` | **`8,790M`** (`6.8–11.8B`) | **`1.4B`** (fertility rebound vs. none) |
| **India** | `1,457M` | `1,678M` | **`1,509M`** | `1.69` / `47.8 yr` | **`1,090M`** *(secondary)* | **`~419M`** (speed of India's TFR drop) |
| **China** | `1,418M` | `1,265M` | **`639M`** | `1.35` / **`60.7 yr`** | **`732M`** *(checks/soc.)* | **`~93M`** (both show **>48–55% collapse**) |
| **Japan** | `123.4M` | `105.5M` | **`77.0M`** | `1.47` / `53.0 yr` | *~half peak* *(secondary)* | Both show **severe aging/shrinking** |
| **United States** | `346.4M` | `380.4M` | **`421.0M`** | `1.65` / `45.3 yr` | **`336M`** *(checks/soc.)* | **`~85M`** (net immigration assumptions) |
| **Europe** | `744.8M` | `704.2M` | **`593.1M`** | `1.58` / `48.6 yr` | *steeper decline* *(secondary)* | Migration & East/South Europe floor |
| **Africa (total)** | `1,532M` | `2,448M` | **`3,807M`** | `2.02` / `35.1 yr` | *lower* *(secondary)* | **Biggest absolute spread** |
| **Sub-Saharan Africa** | `1,258M` | `2,077M` | **`3,345M`** | `2.03` / `34.3 yr` | **`~3,100M`** *(secondary)* | Faster education/contraception |
| **Nigeria** | `235.1M` | `357.0M` | **`476.7M`** | `1.91` / `34.3 yr` | **`791M`** *(checks/soc., 2020)* | **`~314M`** (updated UN cut Nigeria sharply!) |

- **Status:** UN WPP 2024 column is **Sourced (opened)** directly from [`WPP2024_Demographic_Indicators_Medium.csv.gz`](https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20(Standard)/CSV_FILES/WPP2024_Demographic_Indicators_Medium.csv.gz); IHME global & 2020 top-5 come from [checks/societies.md](checks/societies.md) (`Vollset et al. 2020`). Note: **Wittgenstein Centre (WIC)** country CSV and **IHME 2024 *Lancet*** full country tables were **not opened** (paywalled/embargoed).

**How sure:** **High** on UN WPP 2024 (direct official CSV); **Medium** on IHME 2024 vs. 2020 country splits.

**What it means for the game `(proposed)`:** China's **2100 median age of 60.7** (and 55% shrinkage!) *with zero sci-fi drugs* directly justifies Kash's **Recount** and empty Belt stations—while Africa (**3.8B**, median age **35**) truly is the solar system's only young continent.

---

### 6.2 How older electorates shift spending, housing, and young people's wealth

**Straight answer:** Across OECD nations, public pension spending already averages **~8.1% of GDP** (over **16%** in Italy/Greece) as old-age dependency climbs from **33 to 52** retirees per 100 workers (2025→2050, secondary). And in **real U.S. Federal Reserve data (opened!)**, young people already hold **half the wealth share** their parents did at the same age—*before* anyone lives to 200.

| Measure | Value (Range) | Year | Unit | Status | Source & Short Quote |
|---|---:|---:|---|---|---|
| **U.S. Baby Boomers — net worth / real estate / stocks** (ages 62–80) | **`51.9%`** / **`42.3%`** / **`53.3%`** | Q3 2026 | % of U.S. total | **Sourced (opened)** | [Fed DFA CSV](https://www.federalreserve.gov/releases/z1/dataviz/download/dfa-generation-shares.csv): `2026:Q3,BabyBoom: NW=51.9% RE=42.3% Eq=53.3%` |
| **U.S. Millennials at age 30–45** vs. **Boomers at age 27–45** | NW **`11.1%`** vs. **`21.1%`**; RE **`21.4%`** vs. **`34.2%`**; Equities **`8.8%`** vs. **`19.0%`** | Q3 2026 vs. Q3 1991 | % of U.S. total | **Sourced (opened)** | [Fed DFA CSV](https://www.federalreserve.gov/releases/z1/dataviz/download/dfa-generation-shares.csv): `1991:Q3 BabyBoom` vs. `2026:Q3 Millennial` |
| **U.S. Gen X / Silent net worth share** | `27.4%` / `9.6%` (Silent down from `80.1%` in Q3 1989) | Q3 2026 | % of U.S. total | **Sourced (opened)** | [Fed DFA CSV](https://www.federalreserve.gov/releases/z1/dataviz/download/dfa-generation-shares.csv) |
| **OECD public pension spending** | **`~8.1%`** avg (up to `>16%` Italy/Greece); old-age dependency `33 → 52` per 100 (2025→2050) | 2023–2025 | % of GDP | **Secondary / unverified** | OECD *Pensions at a Glance* (via search summary; PDF not opened) |

**How sure:** **High** on Fed DFA cohort wealth shares (direct official CSV); **Medium** on OECD pension % GDP (secondary; exact 2060 combined health+LTC % GDP could not be verified directly).

**What it means for the game `(proposed)`:** Earth's gerontocracy needs no villain—just give **60%+ of Earth's electorate** paid-off housing, stock wealth, and pension checks to defend, and watch a 22-year-old take the first ship off-world out of sheer boredom.

---

### 6.3 Plausible lifespan gains from known mechanisms, and what kills you at 120, 150, 200

**Straight answer:** *(Constant-mortality math is already in [checks/societies.md](checks/societies.md): 0.5%/yr risk → 138 yr median remaining.)* With **current disease-by-disease medicine**, longevity is hitting a wall: from 1990–2019, the longest-lived countries gained only **~6.5 years** total, and `<15%` of women / `<5%` of men will hit 100 (Olshansky 2024, secondary). Only **targeting aging biology itself** breaks past ~115–120. In **mice**, proven compounds add **10–35%** median life—meaning **maybe +8 to +25 healthy years** in humans *if* they translate (huge *if*!).

| Mechanism / Study | Observed Effect | Year | Unit | Status | Source / Note |
|---|---:|---:|---|---|---|
| **Disease-by-disease ceiling** (Olshansky et al., *Nature Aging*) | **`+6.5 yr`** gain in 30 yr; `<15%` F / `<5%` M hit age 100 | 1990–2019 (pub. Oct 2024) | years / % | **Secondary / unverified** | [PubMed 39375580](https://pubmed.ncbi.nlm.nih.gov/39375580/) (returned stub HTML; figures via search summary) |
| **Rapamycin (mTOR inhibition)** in mice (NIA ITP) | **`+10% to +26%`** median lifespan | 2009–2024 | % mouse life | **Secondary / unverified** | NIA ITP studies (via search summary) |
| **Senolytics (D+Q)** in naturally aged mice | **`+30% to +35%`** *remaining* median life in some cohorts | 2018–2024 | % remaining | **Secondary / unverified** | Preclinical studies (via search summary) |
| **Metformin** in heterogeneous mice | **`0% to +10%`** (often null in ITP) | 2013–2024 | % mouse life | **Secondary / unverified** | NIA ITP (via search summary) |
| **What still kills you at 120 / 150 / 200** (if aging is slowed or paused) | **120:** cancer somatic mutations, atherosclerosis/valve calcification, dementia/protein aggregation, kidney/lung fibrosis. **150:** cumulative DNA damage, clonal hematopoiesis/immune failure, stem-cell exhaustion, extracellular matrix cross-linking. **200:** **accidents, trauma, suicide, homicide, pandemic** (`0.1–0.5%/yr` external hazard!) + radiation cancer in space. | 2180 biology | mechanism | **Guess / assumption** | Grounded in biological hallmarks + constant-hazard math (`checks/societies.md`) |

**How sure:** **Medium-Low** on mouse-to-human translation (no human longevity drug trial has shown multi-decade extension yet); **Low/speculative** on what kills a 200-year-old.

**What it means for the game `(proposed)`:** If America's drug turns down aging to `0.3–0.5%/yr` death risk, **cancer and accidents** become the real killers—making **long-lived Earthers terrified of rockets, violence, and Ceres radiation**.

---

### 6.4 Drug price and access from launch, through patent expiry, to generic/biosimilar supply

**Straight answer:** *(FDA 2019 generic curve and Daraprim/Cuprimine/Syprine lockouts are already in [checks/societies.md](checks/societies.md).)* Two big missing pieces matter for USNA vs. Europe: **(1) American brand-name drugs cost 4.22× other rich countries'** (RAND 2024, opened!), and **(2) Biologics behave completely differently from pills**—they get **12 years** of FDA exclusivity (vs. **5** for small molecules), patent thickets often stall rivals past **20 years**, and biosimilars cut prices only **15–35%** at launch (**50–70%** long-term) instead of collapsing by >95%.

| Measure | Value (Range) | Year | Unit | Status | Source & Short Quote |
|---|---:|---:|---|---|---|
| **U.S. vs. 33 OECD drug prices — ALL** | **`2.78×`** comparison nations | 2022 data (pub. Feb 2024) | ratio (gross) | **Sourced (opened)** | [RAND Press Release 2024](https://www.rand.org/news/press/2024/02/01.html): *"prices in the United States averaging 2.78 times those seen in 33 other nations"* |
| **U.S. vs. OECD — BRAND-NAME** | **`4.22×`** comparison nations | 2022 data (pub. Feb 2024) | ratio (gross) | **Sourced (opened)** | [RAND Press Release 2024](https://www.rand.org/news/press/2024/02/01.html): *"brand-named drugs, with U.S. prices averaging 4.22 times those in comparison nations."* |
| **U.S. vs. OECD — UNBRANDED GENERICS** | **`0.67×`** (33% *cheaper* in U.S.!; `90%` of volume) | 2022 data (pub. Feb 2024) | ratio (gross) | **Sourced (opened)** | [RAND Press Release 2024](https://www.rand.org/news/press/2024/02/01.html): *"unbranded generic drugs—which account for 90 percent of prescription volume in the United States—are about 67 percent of the average cost"* |
| **FDA data exclusivity (small molecule / biologic)** | **`5 yr`** (NCE) / **`12 yr`** (biologic, BPCIA) | current law | years | **Secondary / unverified** | Hatch-Waxman / BPCIA (via search summary; IRA price-negotiation delay: 7 yr / 11 yr) |
| **Biosimilar discount (launch / mature)** | **`15–35%` off** at launch; **`50–70%` off** mature; patent thickets often **`>20 yr`** | 2020–2025 | % / years | **Secondary / unverified** | DrugPatentWatch / industry summaries (via search) |

**How sure:** **High** on RAND 2024 price gaps (opened directly); **Medium** on FDA exclusivity years & biosimilar discounts (widely documented statutory/market norms, secondary fetch).

**What it means for the game `(proposed)`:** Make USNA's longevity treatment a **complex living-cell biologic** (12+ year exclusivity + closed-clinic sample lockouts + **4× price premium**), so Europe's slow copycats and Ceres's smugglers can't simply clone it in a basement lab.

---

## Section 7. Strange but believable governments

### 7.1 Fourteen real experiments: power, money, daily life, and how they ended

*(Builds on [checks/societies.md](checks/societies.md) & [checks/money.md](checks/money.md) without re-arguing verified sub-points.)*

| Experiment | Dates | Who held power | How paid for | Ordinary life | How it ended | Status & Source |
|---|---|---|---|---|---|---|
| **Technocracy Inc.** | 1933–WWII+ | Engineers & scientists ("Technate"); no politicians | Membership dues; proposed non-savable energy certificates (ergs) | Uniform grey suits, monorail/continental planning, cultish purity tests | Factional split, **banned in Canada 1940–43**; eclipsed by New Deal & WWII | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Technocracy_movement) |
| **Russian Cosmism** | 1890s–1930s | Intellectual circle (Fedorov, Tsiolkovsky, Vernadsky) | Libraries, state teaching jobs, patrons | Quasi-religious obsession with space & resurrecting the dead | Florensky shot (1937); Gorsky **died in prison hospital (Aug 1943)** | **Sourced** (`checks/societies.md`) |
| **Project Cybersyn** | 1971–1973 | Allende ministry + Stafford Beer + factory VSM committees | Chilean state budget | Telex machines (*Cybernet*) sent daily factory alerts; helped survive Nov 1972 strike | Dismantled in **Sep 1973** military coup | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Project_Cybersyn) |
| **Charter cities (ZEDE / Próspera)** | 2013–present | **Honduras Próspera Inc.** (VC-backed, **veto vote** on council) | Private capital (`>$100M` invested), land fees, regulatory fees | Parallel tax, labor & arbitration law inside an island enclave | Congress repealed **2022**; Supreme Court voided **Sep 2024**; **`$10.775B` ICSID lawsuit** pending | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Pr%C3%B3spera) + search (ICSID/SC) |
| **Seasteading (Blue Frontiers)** | 2008–2018 | Seasteading Inst. / Thiel-backed startup + host MOU | Venture/donor cash + failed ICO | Never built a floating city; drafted "SeaZone" rules | **French Polynesia** dropped MOU in **Mar 2018** over election backlash; ICO flopped | **Secondary / unverified** (search summary) |
| **Free State of Fiume** | 1920–1924 | Elected constituent assembly (after D'Annunzio's 1919–20 occupation) | Adriatic free-port trade, Hungary legacy transit | Tiny **`28 km²`** multilingual port (Italian/Croat/Hungarian), chronic coups | Annexed by Italy under **Treaty of Rome (Feb 1924)** | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Free_State_of_Fiume) |
| **Mondragon** | 1956–present | Worker-owner co-op federation (`74,117` staff, 2016) | Industrial sales (appliances, machine tools) + co-op bank | Elected boards, capped pay ratios—plus rising non-member staff | **Alive**, though **Fagor went bankrupt Nov 2013** (`checks/money.md`) | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Mondragon_Corporation) |
| **Kibbutzim** | 1910–present | General assembly of members (Degania 1910) | Collective farming → factories/tech + state land | Dining halls, pooled pay, communal child-rearing under border threat | **~75% privatized by 2014** after 1985 debt crisis & `53%` youth exit (`checks/societies.md`) | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Kibbutz) + `checks/societies.md` |
| **Hanseatic League** | ~12th c.–1669 | Merchant guild councils of **~200 towns** (Lübeck hub) | Trade tolls, monopoly *kontors*, joint naval embargoes | Strict birthright rules (1434), captains married with land as bond | Outcompeted by nation-states; last *Hansetag* **1669** | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Hanseatic_League) + `checks/money.md` |
| **Svalbard** | 1925–present | Norwegian governor; visa-free access for treaty states | Coal/mining, science, tourism; **1-yr mandatory food depot** (§28) | Company-store welfare rule (§30); police can deport if supplies drop | **Alive** (unique dual-state mining outpost) | **Sourced** (`checks/societies.md`) |
| **Antarctica** | 1959–present | **12 original** treaty parties (+ consultative states); HQ Buenos Aires | National science budgets (zero commercial mining allowed) | Military-clean bases, shared emergency rescue, no native citizens | **Alive** (entered force **23 Jun 1961**, 55+ IGY stations) | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Antarctic_Treaty_System) |
| **Outer Space Treaty** | 1967–present | **118 parties** (Oct 2025) + 20 signatories; national registries | National governments (no supranational enforcer) | No bases/WMDs; private firms bound through home state (Art. VI) | **Alive**, untested by large commercial settlements | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Outer_Space_Treaty) + [Wikisource](https://en.wikisource.org/wiki/Outer_Space_Treaty_of_1967) |
| **American West mining camps** | 1848–1890s | Miners' meetings (100×100 ft claims), elected recorders, vigilantes | Self-funded gold/silver diggings, saloon fines | Work 1 day in 3 or forfeit; whipping, banishment, hanging; non-white expulsions | Absorbed by territorial/state courts & large mining corporations | **Sourced** (`checks/societies.md`) |
| **Private Military Companies (EO)** | 1989–1998 (restarted 2020) | Ex-SADF officers / corporate board (Strategic Resource Corp.) | State cash + mining/oil concessions (**~$33M / 21 mo ≈ $1.57M/mo** in Sierra Leone, secondary) | Heavily armed contract professionals replacing weak national armies | Closed 1998 under South African anti-mercenary law; **restarted 2020** | **Sourced (opened)** [Wikipedia](https://en.wikipedia.org/wiki/Executive_Outcomes) + search (cost) |

**How sure:** **High** on dates/structure of opened entries; **Medium** on Seasteading MOU end & Executive Outcomes exact monthly fee (secondary).

**What it means for the game `(proposed)`:** Mix and match *mechanisms* rather than labels—e.g., Ceres combines **Hanseatic guild membership + Mondragon non-voting workers + Próspera corporate veto**, while small Belt rocks run **Svalbard reserves + miners' meetings**.

---

### 7.2 Which ideas grow stronger where someone controls the air?

**Straight answer (`(proposed)` analysis, grounded in Section 7.1):** **Three grow sharply stronger**—**(1) Svalbard's 1-year reserve & deportation rule** (shortages kill in hours, not months), **(2) Technocracy / Cybersyn** (real-time sensor telemetry over O₂/CO₂/filters beats voting during a scrubber failure), and **(3) Hanseatic / mining-camp "family bond & work-it-or-lose-it"** (tight exit controls stop saboteurs and free-riders). **Two *collapse* or turn tyrannical:** **Seasteading's "vote by leaving"** (you cannot swim away from a dome without a berth!) and **unconstrained charter-city vetoes** (a corporate veto over the air valve stops being a contract dispute and becomes hostage-taking).

**How sure:** **Medium** (structural inference from historical cases, not an empirical number).

**What it means for the game `(proposed)`:** Every station's "insane" law should solve one real oxygen/scrubber/berth problem—while leaving a clear villainous abuse when comfort sets in.

---

### 7.3 Frontier mining camps: how violent were they really?

**Straight answer:** *(Claim rules and SF 1851 Vigilance Committee are already in [checks/societies.md](checks/societies.md).)* **Extremely lethal for armed young men, strangely safe for bystanders and homes.** Historian **Roger McGrath (1984)** found peak boomtown homicide rates of **`116 per 100,000/yr`** in **Bodie, CA** (1878–82, ~31 killings) and **`64 per 100,000/yr`** in **Aurora, NV** (1861–65)—**10–30×** Eastern cities (`3–6/100k`)—yet robbery, burglary, and attacks on women/children were rare because killings were saloon duels among "willing combatants" (and, outside McGrath's focus, racial violence drove out Chinese, Mexican, and Native miners).

| Town | Period | Homicide Rate | Context | Status | Source |
|---|---|---:|---|---|---|
| **Bodie, California** | 1878–1882 | **`~116` / 100k / yr** (31 homicides) | Pop ~2,700–5,000; armed saloon duels | **Secondary / unverified** | McGrath (1984), *Gunfighters, Highwaymen, and Vigilantes* (via search summary; book not opened) |
| **Aurora, Nevada** | 1861–1865 | **`~64` / 100k / yr** (~16–17 homicides) | Pop ~5,000 | **Secondary / unverified** | McGrath (1984) (via search summary) |
| **Contemporary Eastern U.S. cities** | 1860s–1880s | `3–6` / 100k / yr | Baseline comparison | **Secondary / unverified** | Via search summary |

**How sure:** **Medium** (classic cited figures, but McGrath's 1984 print book was not opened directly; exact denominator/year counts vary slightly across reviews).

**What it means for the game `(proposed)`:** Make Mars outpost towns feel **courteous to families and vicious between rivals**—a high murder rate among claim-jumpers, gunmen, and drunks while nobody dares touch a neighbor's airlock.

---

### 7.4 Current space law on owning land, resources, and stations — and where it breaks first

**Straight answer:** Current law is **intentionally half-finished**. Under the **1967 Outer Space Treaty** (118 parties), **no state can own land** (Art. II), **states bear liability for their *private* companies** (Art. VI), and **each state keeps jurisdiction over its own hardware forever** (Art. VIII). The **1979 Moon Agreement** tried to make resources "common heritage," failed with only **17 parties** (zero human-spaceflight powers). So the **U.S. (2015)** and **79 Artemis Accords signatories (Dec 2026)** carved out a loophole: *you can't own the rock, only the ice and metal you dig up.*

| Treaty / Law | Parties / Date | Exact Rule (Short Quote) | Status | Source |
|---|---:|---|---|---|
| **Outer Space Treaty, Art. II** | `118` parties (Oct 2025) | *"is not subject to national appropriation by claim of sovereignty, by means of use or occupation, or by any other means."* | **Sourced (opened)** | [Wikisource OST 1967](https://en.wikisource.org/wiki/Outer_Space_Treaty_of_1967) |
| **Outer Space Treaty, Art. IV** | `118` parties | Prohibits WMDs in orbit; *"The establishment of military bases, installations and fortifications... on celestial bodies"* forbidden | **Sourced (opened)** | [Wikisource OST 1967](https://en.wikisource.org/wiki/Outer_Space_Treaty_of_1967) |
| **Outer Space Treaty, Art. VI** | `118` parties | *"bear international responsibility for national activities... whether... governmental agencies or by non-governmental entities"* | **Sourced (opened)** | [Wikisource OST 1967](https://en.wikisource.org/wiki/Outer_Space_Treaty_of_1967) |
| **Outer Space Treaty, Art. VIII** | `118` parties | *"State Party... on whose registry an object launched... shall retain jurisdiction and control over such object, and over any personnel thereof"* | **Sourced (opened)** | [Wikisource OST 1967](https://en.wikisource.org/wiki/Outer_Space_Treaty_of_1967) |
| **U.S. SPACE Act (2015)** | U.S. domestic law (May 2015) | Allows U.S. firms to *"engage in the commercial exploration and exploitation of space resources"* (water & minerals; excludes life) | **Sourced (opened)** | [Wikipedia: CSLCA 2015](https://en.wikipedia.org/wiki/Commercial_Space_Launch_Competitiveness_Act_of_2015) |
| **Moon Agreement (1979)** | **`17` parties** (0 launch powers; Saudi Arabia exited 2023) | Declares celestial bodies under participant-state jurisdiction (rejected by US, Russia, China) | **Sourced (opened)** / **Secondary** (count `17`) | [Wikipedia: Moon Treaty](https://en.wikipedia.org/wiki/Moon_Treaty) + search |
| **Artemis Accords (2020–2026)** | **`79` signatories** (Dec 13, 2026) | Non-binding U.S.-led principles; critics say resource extraction & "safety zones" violate Art. II | **Sourced (opened)** | [Wikipedia: Artemis Accords](https://en.wikipedia.org/wiki/Artemis_Accords) |

**Where it breaks first (`(proposed)`):**
1. **"Safety zones" vs. de facto land claims** (two miners want the same polar crater rim!).
2. **Art. VIII inside a mixed city** (a Chinese-registered hatch bolted to an Indian-run habitat on Ceres—whose murder law applies?).
3. **Art. VI liability for rogue colonists** (if an independent Ceres faction jams a satellite, is Beijing or Washington sued on Earth?).
4. **Salvage vs. "eternal ownership"** (Art. VIII says *nobody* can ever claim a derelict Chinese station, even after 75 years abandoned!).

**How sure:** **High** on OST text (verbatim opened); **High** on U.S./Artemis conflict; **Medium** on exact current Moon Agreement withdrawal date (secondary).

**What it means for the game `(proposed)`:** Legal ambiguity *is* the lore—China claims Ceres under Art. VIII forever, Mars enclaves keep Earth law inside their airlocks, and salvagers strip "abandoned" stations that technically still belong to a ministry in Beijing.

---

## Section 8. Computers, networks and hacking

### 8.1 Data rates, power, dish size, and delays between Earth, Mars, and Ceres

**Straight answer:** Light delay is fixed by orbital geometry; bandwidth jumped **10–100×** when lasers replaced radio. Traditional radio (**Dawn at Ceres**) crawled at **≤124 kbps**; **MRO at Mars** tops out at **5.2–6 Mbps**; **NASA's DSOC laser** hit **267 Mbps** at 0.2 AU and **25 Mbps** at 1.5 AU. Scaling DSOC cleanly by $1/r^2$ predicts **`~3.5–24 Mbps`** at Ceres today—so 2180 dedicated multi-meter laser trunks can easily carry **gigabits/sec** of queued mail, news, and models, just never real-time control.

| Link / System | Distance | One-Way Light Delay | Data Rate | Power / Dish | Status | Source & Short Quote |
|---|---:|---:|---:|---|---|---|
| **Earth ↔ Mars** | `0.36–2.68 AU` (typ. `0.52–2.68 AU`) | **`3.0–22.3 min`** (typ. `4.4–22.3 min`) | — | — | **Calculated** (JPL orbital elements) | Exact $d/c$ from Mars $q=1.381, Q=1.666\text{ AU}$, Earth $0.983–1.017\text{ AU}$ |
| **Earth ↔ Ceres** | `1.53–4.01 AU` | **`12.7–33.3 min`** | — | — | **Calculated** ([checks/ceres.md](checks/ceres.md)) | Exact $d/c$ from Ceres $q=2.547, Q=2.988\text{ AU}$ |
| **Mars ↔ Ceres** | `0.88–4.65 AU` | **`7.3–38.7 min`** | — | — | **Calculated** | Exact $d/c$ (includes opposite-side-of-Sun peak!) |
| **Dawn at Ceres (X-band RF)** | `1.6–4.0 AU` | `13–33 min` | **`10 bps–124 kbps`** | `100 W` TWTA, `1.52 m` HGA | **Secondary / unverified** | Astronautix / Spase (via search summary) |
| **MRO at Mars (X/Ka-band RF)** | `0.4–2.7 AU` | `3–22 min` | **`1–5.2 Mbps`** (up to `6 Mbps`) | `100 W` X / `35 W` Ka, `3 m` HGA | **Sourced (opened)** (`5.2 Mbps`) / **Secondary** (HW) | [Wikipedia: DSOC](https://en.wikipedia.org/wiki/Deep_Space_Optical_Communications): *"Even at its maximum data rate of 5.2 megabits per second (Mb/s), the Mars Reconnaissance Orbiter (MRO) requires 7.5 hours"* |
| **NASA DSOC laser (Psyche)** | `0.20 AU` → `1.51 AU` → `2.68 AU` → `3.30 AU` | `1.7–27.5 min` | **`267 Mbps`** → **`25 Mbps`** → **`8.3 Mbps`** (max `307M mi` / `494M km`; `13.6 Tb` total) | 22 cm flight aperture / 5 m Palomar RX | **Sourced (opened)** (`267 Mbps`, `140M mi`) / **Secondary** (rest) | [NTRS 20230001412](https://ntrs.nasa.gov/api/citations/20230001412) (`"maximum data rate of 267 Mbps"`); [Wikipedia: DSOC](https://en.wikipedia.org/wiki/Deep_Space_Optical_Communications) (`140 million miles`) |
| **DSOC scaled to Ceres ($1/r^2$)** | `1.53 / 2.77 / 4.01 AU` | `12.7–33.3 min` | **`24.2 / 7.4 / 3.5 Mbps`** | Same 2024 hardware | **Calculated** | Scaled from `25 Mbps @ 140M mi (1.51 AU)` |
| **2180 Ceres laser trunk** | `1.53–4.01 AU` | `12.7–33.3 min` | **`1–100 Gbps`** *(solar-conjunction blackout ~weeks!)* | `1–5 m` optical arrays, kW lasers | **Guess / assumption** | Engineering extrapolation of 2024 DSOC + Earth ground arrays |

**How sure:** **High** on light delays (exact orbital math) and DSOC 267 Mbps demo; **Medium** on exact RF dish/wattage specs (secondary); **Low** on 2180 Gbps ceiling (guess).

**What it means for the game `(proposed)`:** Ceres gets fast **store-and-forward** news, books, and AI model weights—with **13–33 minute silence** between replies and an annual **solar-conjunction blackout** when the Sun blocks Earth's line of sight (a great excuse for local crises to boil over unmonitored!).

---

### 8.2 Power, cooling, and hardware for AI inference — and how fast it's falling

**Straight answer:** Modern AI inference is *surprisingly cheap* per prompt and dropping fast. **Google (Aug 2025, opened paper!)** measured a **median Gemini Apps text prompt at `0.24 Wh`** (nine seconds of TV!) and **`0.26 mL` of cooling water**—**down 33× in energy in just one year** via software and hardware tuning. For **huge continuous clusters**, overhead is real (**1.72×** accelerator-only power once you add CPUs, DRAM, idle headroom, and PUE cooling), and **on airless Ceres you can't dump heat into rivers or air**—you need radiator area!

| Metric | Value (Range) | Year | Unit | Status | Source & Short Quote |
|---|---:|---:|---|---|---|
| **Median Gemini text prompt — total energy** | **`0.24 Wh`** (active accelerator `0.14 Wh` = `58%`; host CPU/DRAM `0.06 Wh` = `25%`; idle `0.02 Wh` = `10%`; PUE `0.02 Wh` = `8%`) | 2025 | Wh / prompt | **Sourced (opened)** | [Google arXiv:2508.15734v1](https://arxiv.org/html/2508.15734v1): *"the median Gemini Apps text prompt consumes 0.24 Wh of energy... active AI Accelerator power (0.14 Wh, 58% of total) and the necessary host CPU & DRAM power (0.06 Wh, 25%)"* |
| **Scaling factor above GPU/TPU draw** | **`1.72×`** accelerator power | 2025 | ratio | **Sourced (opened)** | [Google arXiv:2508.15734v1](https://arxiv.org/html/2508.15734v1): *"a scaling of 1.72 would need to be applied to active AI accelerator energy consumption"* |
| **Data-center PUE (hyperscale fleet)** | **`1.09`** (cooling water: **`0.26 mL`/prompt**) | 2025 | ratio / mL | **Sourced (opened)** | [Google arXiv:2508.15734v1](https://arxiv.org/html/2508.15734v1): *"operating at a fleet-wide average PUE of 1.09... equivalent of five drops of water (0.26 mL)"* |
| **Efficiency improvement speed** | **`33×`** drop in **1 year** (software + HW, Gemini Apps); **`~6×`** over **5 years** (Google fleet); **`~40%/yr`** chip-level *(secondary)* | 2024–2025 | factor/yr | **Sourced (opened)** (`33×`, `6×`) / **Secondary** (`40%/yr`) | [Google arXiv:2508.15734v1](https://arxiv.org/html/2508.15734v1): *"a 33x reduction in energy consumption... over one year"*; *"over six times more computing power per unit of electricity than five years ago"* |
| **Heavy agentic / reasoning / 10k-token prompt** | **`~2–30 Wh`** *(10–100× a simple text prompt)* | 2025 | Wh / task | **Guess / assumption** | Scaled from 0.24 Wh text baseline; exact frontier reasoning numbers undisclosed |

**How sure:** **High** on Google's measured 0.24 Wh & 1.72× overhead (peer-authored preprint opened directly); **Low** on 2180 energy floors (physical Landauer limits are still orders of magnitude below 2025 silicon).

**What it means for the game `(proposed)`:** Running smart local AIs on Ceres won't starve the reactors—even **10 million heavy prompts/day at 2025 efficiency** is only **`~1–10 MW`**—so **compute scarcity on Ceres comes from chip imports, maintenance, and USNA licensing, not raw megawatts**.

---

### 8.3 How radiation and age shorten the life of chips away from Earth

**Straight answer:** **Slow steady cosmic dose barely touches chips outside Jupiter's belts—single heavy ions kill them.** Notice a classic unit trap: unshielded deep-space GCR in silicon is **`0.10–0.25 Gy/yr`**, which is only **`0.010–0.025 krad(Si)/yr`** *(1 Gy = 100 rad = 0.1 krad)*. Even a cheap `10 krad(Si)` commercial chip wouldn't die from steady GCR dose for **400+ years**! What kills chips off Earth is **(1) Single Event Latchup (SEL)**—one iron ion creates a short circuit that burns the chip out if power isn't cut in milliseconds; **(2) Single Event Upsets / Functional Interrupts (SEU/SEFI)**—crashes and flipped bits requiring ECC & triple redundancy; **(3) Carrington-class solar storms**; and **(4) Jupiter's radiation belts** (Europa sees hundreds of krad/yr!).

| Environment / Part | Radiation Dose / Rating | Year | Unit | Status | Source / Math Note |
|---|---|---:|---|---|---|
| **Deep-space GCR in silicon (1 AU → 2.8 AU)** | `0.10–0.20 Gy/yr` (1 AU) → **`0.13–0.25 Gy/yr`** (2.8 AU) = **`0.010–0.025 krad(Si)/yr`** | 2020s | krad(Si)/yr | **Calculated** from radial gradient (`+3%/AU`, `checks/ceres.md`) | Corrected `1000×` error common in web summaries (`1 Gy = 0.1 krad`) |
| **COTS chip TID tolerance** | **`<1 to 10 krad(Si)`** (screened "Careful COTS": `10–30 krad(Si)`) | 2020s | krad(Si) | **Secondary / unverified** | NASA NEPP / SmallSat summaries (via search) |
| **Rad-hard chip TID tolerance (MIL-PRF-38535)** | **`100 krad` (`R`), `300 krad` (`F`), `1 Mrad` (`H`)**; SEL-immune `>60–100 MeV·cm²/mg` | 2020s | krad(Si) | **Secondary / unverified** | Rad-hard vendor / NASA NEPP specs (via search) |
| **Normal chip aging (non-rad)** | Electromigration, capacitor dry-out, solder thermal fatigue → **`5–15 yr`** shipboard | 2025 | years | **Sourced** ([earth-start.md](earth-start.md)) | ISS UPA controller MTBF only **`1.54 yr` (`13,453 hr`)** (`earth-start.md`) |

**How sure:** **High** on GCR `Gy → krad` physics conversion; **Medium** on COTS/rad-hard specs (secondary summaries; primary NEPP PDFs not opened directly).

**What it means for the game `(proposed)`:** Inside Ceres's buried `8 m`-ice rings, cheap terrestrial server racks run fine for a decade; **on unshielded ships and surface rigs**, random particle-driven board burnouts and controller glitches create steady work for repair techs—and explain why **Elbe Electronics' thick old Dresden chips** stay profitable alongside Salt River's fast ones.

---

### 8.4 Real attacks on utilities: notice time, recovery time, and defenses that worked

**Straight answer:** Real attacks split into **long quiet espionage before a strike** (months of dwell time) and **fast physical/IT disruption** (hours to days of outage). What *actually* saved Ukraine's grid in 2015 was **manual physical breaker switching** and **network isolation**, not fancy AI defenses.

| Incident | Date | Impact | Dwell / Recovery Time | Defense That Worked | Status & Source |
|---|---:|---|---|---|---|
| **Stuxnet** (Natanz centrifuges) | 2009–2010 (dev ~2005) | Targeted Siemens PLCs to destroy **~1,000** uranium centrifuges *(secondary)* | Months–years silent; discovered **Jun 2010** | Air-gap alone **failed** (USB jump); hardware physics limits & offline anomaly checks | **Sourced (opened)** [Wikipedia: Stuxnet](https://en.wikipedia.org/wiki/Stuxnet) (PLC/2005/Jun 2010) + search (`~1,000`) |
| **Ukraine Power Grid** (BlackEnergy) | Dec 2015 | **3 regional utilities**, **`~225,000` customers** lost power; UPSs disconnected; firmware bricked | Months recon *(secondary)*; power back in **hours** *(constrained ops persisted)* | **Manual local switching** by substation crews; removing remote SCADA access | **Sourced (opened)** [CISA Alert IR-ALERT-H-16-056-01](https://www.cisa.gov/news-events/ics-alerts/ir-alert-h-16-056-01): *"power outages were caused by remote cyber intrusions at three regional electric power distribution companies (Oblenergos) impacting approximately 225,000 customers... scheduled disconnects for server Uninterruptable Power Supplies... continue to run under constrained operations."* |
| **Ukraine Substation** (Industroyer / CrashOverride) | Dec 2016 | Automated attack abusing native grid protocols (`IEC101, IEC104, IEC61850`) | Kyiv transmission substation knocked out ~1 hr *(secondary)* | Protocol allow-listing, segmented OT/IT, manual fallback | **Sourced (opened)** [CISA Alert CrashOverride](https://www.cisa.gov/news-events/alerts/2017/06/12/crashoverride-malware): *"focus on organizations using ICS protocols IEC101, IEC104, and IEC61850... fundamentally abuses the functionality of a targeted ICS system's legitimate control system"* |
| **Colonial Pipeline** (DarkSide ransomware) | May 7, 2021 | IT billing hack forced **entire U.S. East Coast fuel pipeline shut**; **`$4.4M` (`75 BTC`) ransom paid** | Shut ~**5–6 days** *(secondary)*; slow decryption tool | Backups, **separating IT billing from OT pumps**, emergency trucking | **Sourced (opened)** [Wikipedia: Colonial Pipeline](https://en.wikipedia.org/wiki/Colonial_Pipeline_ransomware_attack): *"halted all pipeline operations to contain the attack... paid... (75 bitcoin or $4.4 million USD)... tool required a very long processing time"* |

**How sure:** **High** on CISA alerts & core facts (opened directly); **Medium** on exact recon durations and exact centrifuge/outage-hour counts (secondary).

**What it means for the game `(proposed)`:** A **Quiet Week** style shutdown on Ceres doesn't need killer malware—**freezing the billing/payments IT layer** (Colonial Pipeline!) or corrupting firmware on remote UPS panels forces crews into **hours of manual wrench-turning at the airlocks**.

---

## Questions only Kash can answer

1. **How does space law treat Ceres's founding shares vs. China's Art. VIII claim?**
   - *Recommendation:* Keep the ambiguity live. China still cites **1967 Outer Space Treaty Art. VIII** ("Plant 9 hatches are Chinese territory forever"), while Ceres claims sovereignty by 75 years of occupation and survival. That gives Beijing an endless legal club without forcing a fleet.
2. **What is the settlement currency for interplanetary trade—and can banks fail during a Quiet Week?**
   - *Recommendation:* Use **European clearing credits** as the single hard settlement unit for water, drugs, and ship finance, plus local **Ceres scrip** for wages and rent. Allow rare, sudden banking crises (like FDIC's jump from 2 to 150 failures/yr) triggered by a clearing freeze or water-buyer default.
3. **Is USNA's long-life drug a biologic (slow copycats, 12+ yr lock, sample hoarding) or a small molecule?**
   - *Recommendation:* Make it a **biologic** (living-cell protein/gene therapy, plus Ceres's 1 g centrifuge requirement from [world-bible.md](../world-bible.md)). That cleanly explains **4× American markups**, **10–30 yr European lag**, and **smuggled reference vials** as heist loot.
4. **Do Ceres's critical valves and scrubbers have mandatory manual overrides (the Ukraine 2015 lesson)?**
   - *Recommendation:* **Yes—written into law after the 2105 takeover.** That keeps a cyberattack scary (dark decks, bricked controllers, hours of confusion) without letting one lone hacker kill 1.5 million people with a keystroke—and it keeps **human mechanics** politically irreplaceable.
5. **Should solar-conjunction blackouts (weeks when Earth is behind the Sun) be modeled in Ceres's annual calendar?**
   - *Recommendation:* **Yes.** Even one **2–4 week Earth-blackout season** per synodic cycle (`~15.4 mo`) turns Earth's banks and ministries temporarily deaf—giving Ceres's council, smugglers, and hackers a predictable window to settle scores before the laser comes back up.
