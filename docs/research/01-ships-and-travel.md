# Ships and travel: answers from Gemini Notebook

Pasted by Kash on 2026-12-24. The bracketed numbers are notebook citations; the source list did not come with them, so nothing here counts as sourced yet.

### 1. Routes: Delta-V, Trip Times, and Launch Windows

| Route | Slow Cargo (Delta-V & Trip Time) | Fast Crew (Delta-V & Trip Time) | Launch Windows & Notes |
| :--- | :--- | :--- | :--- |
| **Earth – Moon** | **SEP Cargo:** ≤180 days with 500–600 kWe SEP (saves ~50% launch mass) [1]; 210-day baseline in mixed chemical-SEP trades (SEP Δv: 900–6,010 m/s; chemical boost/landing Δv: 3,600–5,100 m/s) [2, 3]. | **Chemical:** A few days [3]; SEP saves ~30% launch mass on crewed missions when crew rides separately in a CEV [1]. | Frequent (lunar orbit). |
| **Earth – Mars** | **Conjunction-Class Chemical:** 201–268 days outbound; TMI 3.557–3.739 km/s, Mars capture 0.923–1.585 km/s, Mars orbit ops 0.719 km/s [4, 5].<br>**MTAS Cargo:** 2.5 yr (NTP) to 3.0 yr (Chemical) campaign delivery [6]. | **MTAS Opposition (2039):** 690 days round-trip (NTP + Venus gravity assist) or 760 days (NEP/Chem), 30 sols on surface [7, 8].<br>**Direct / Aerocapture (one-way):** 150 d (3.1 + 4.4 km/s), 120 d (3.8 + 6.5 km/s), 90 d (5.4 + 9.3 km/s), 60 d (9.1 + 13.8 km/s), 30 d (20.9 + 24.5 km/s) [9].<br>**Fusion (FDR):** 90-day transit (or 30 days at up to 45 km/s Δv) [10, 11]. | Synodic opportunities every ~26 months (e.g., 2001, 2003, 2004, 2006, 2009) [4, 5, 12]; alignment energy varies across the synodic cycle [13]. |
| **Earth – Mercury** | **SEP (BepiColombo):** Uses QinetiQ T6 xenon ion thrusters (launched 2018) [14, 15]. | *Not covered in sources.* | *Specific Δv tables, trip times, and launch windows are not in the sources.* |
| **Earth – Vesta & Ceres** | **SEP (Dawn):** 11-year total voyage (launched 2007; Vesta 2011–2012, Ceres 2015–2018) achieving ~11.5 km/s (41,400 kph) propulsive Δv [16-18]. | *Not covered in sources.* | *Specific crewed/cargo Δv tables and launch windows are not in the sources.* |
| **Earth – Jupiter** | **All-Propulsive (one-way):** 1,000 days (9.1 km/s Earth + 5.9 km/s Jupiter); 750 days (8.9 + 7.3 km/s) [19].<br>**FFRE (1,000 MW):** 5,849 days (~15 yr) round-trip [20, 21]. | **Fast Transfers (one-way):** 500 days (10.6 + 13.6 km/s), 250 days (20.9 + 32.8 km/s), 100 days (65.5 + 83.5 km/s) [19]. Magnetoshell aerocapture cuts a 1,000-day Δv budget down to a 300-day trip [19]. | *Jupiter launch windows are not specified in the sources.* |

---

### 2. Propulsion Systems: Specs, Radiators, and Test Status

*(Note: Exhaust velocity \\(v_e \approx I_{sp} \times 9.8067\text{ m/s}^2\\) [22].)*

| Engine Type | Thrust | Exhaust Velocity / \\(I_{sp}\\) | Power | System / Vehicle Mass | Radiator Area | Tested? |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Nuclear Thermal (NTP / NTR)** | 25,000 lbf (~111 kN) per engine (4 engines on MTAS) [7, 8] | ~8.8 km/s (~900 s \\(I_{sp}\\)) [7, 8] | 530 MWth per engine (at 2,700 K) [8] | 934 MT vehicle in aggregation orbit (~850 MT LH2) [8] | N/A (open-cycle LH2 cools reactor) [23] | **Heritage only:** Project Rover/NERVA tested in 1960s; modern HALEU NTRs not yet full-scale ground-tested [24, 25]. |
| **Nuclear Electric (NEP)** | Twenty 100 kWe Xe Hall thrusters (+ three 25 klbf LOX-CH4) [7, 8] | ~25.5 km/s (2,600 s \\(I_{sp}\\)) [7, 8] | 1.9 MWe (10 MWth reactor, 1,200 K Brayton) [8] | 678 MT vehicle in aggregation orbit (~256 MT Xe + ~252 MT LOX-CH4) [8] | **2,500 m²** modular deployable radiators [26] | **Partial:** 100 kWe Hall thrusters (NASA 457M, X3) ground-tested [26, 27]; integrated MWe space NEP not yet tested [25, 28]. |
| **Solar Electric (SEP – Flight)** | **NSTAR:** 20.7–92.7 mN [29]<br>**NEXT-C:** 25.5–235 mN [30]<br>**T6:** 76–148 mN [31]<br>**PPS-1350:** ≤70 mN [32]<br>**µ10:** 8–12 mN [14, 15] | **NSTAR:** 19–31 km/s (1,979–3,196 s) [29]<br>**NEXT-C:** 14–41 km/s (1,400–4,190 s) [30]<br>**T6:** 36–39 km/s (3,720–3,980 s) [31] | **NSTAR:** 0.52–2.33 kW [29]<br>**NEXT-C:** 0.55–6.9 kW [30]<br>**T6:** 2.52–4.62 kW [31]<br>**µ10:** 0.4 kW [15] | Ion system specific mass scales with \\(I_{sp}\\) (e.g., \\(\alpha = 2.66 + 1.42\times10^{-4}I_{sp} + 4.26\times10^7/I_{sp}^2\\) kg/kWe) [33] | *Exact m² not tabulated* (PPU is 90–92% efficient, requiring thermal rejection) [33]. | **Flight-proven:** Deep Space 1, Dawn, DART, BepiColombo, SMART-1, Hayabusa 1 & 2 [14]. |
| **Water Hall Thrusters** | **TMU-034 TAL:** 16.3 mN [34]<br>**2 kW HET:** ~14.5 mN [35] | **TMU-034:** ~5.2 km/s (529 s) [34]<br>**2 kW HET:** ~9.4 km/s (~960 s) [35] | **TMU-034:** 1,079 W [34]<br>**2 kW HET:** ~1,070 W [35] | *Thruster-only lab prototypes* [34, 35] | *Not specified* | **Lab-tested:** 70 s stable plasma firing on TMU-034 [34]; Imperial/ESA 2 kW HET characterized on water vapor [35]. |
| **Fusion Driven Rocket (FDR)** | *Not explicitly tabulated in N* | >30 km/s [36]; 1,606–5,722 s \\(I_{sp}\\) (2,435 s at Gain 40) [37] | ~1 kW/kg specific power; 188–1,019 kW solar input (546 kW at Gain 40) [36, 37] | 90–184 MT initial mass (130 MT at Gain 40) [37] | Minimal (energy absorbed directly into lithium blanket, eliminating large radiators) [36, 38] | **Not yet:** Phase I modeling complete; ~0.5 MJ liner compression test facility planned for Phase II [39]. |
| **Fission Fragment (FFRE / AFFRE)** | **FFRE:** 43 N (10 lbf)<br>**AFFRE:** 4,651 N (1,046 lbf) [20, 21] | **FFRE:** 527,000 s \\(I_{sp}\\)<br>**AFFRE:** 32,000 s \\(I_{sp}\\) [20, 21] | **FFRE:** 1,000 MW<br>**AFFRE:** 2,500 MW [20, 21] | **FFRE:** 303 MT wet<br>**AFFRE:** 1,082 MT wet [20, 21] | **FFRE:** 6,076 m²<br>**AFFRE:** 22,791 m² [20, 21] | **Conceptual:** NIAC/CIF design study only [20, 21]. |

---

### 3. Mass Shares of a Loaded Ship

Mass breakdowns vary strongly by propulsion type and mission destination:

* **Chemical Lunar Transfer Vehicle (128,943 kg):** **62.7%** propellant (80,859 kg), **27.0%** payload/piloted vehicle (34,840 kg), and **10.3%** structure, tanks, aerobrake, engines, and equipment (13,244 kg) [40].
* **Chemical Lunar Cargo Lander (34,287 kg):** **51.0%** user cargo (17,500 kg), **37.2%** propellant (12,768 kg), and **11.7%** structure, tanks, engines, and gear (4,019 kg) [40].
* **Chemical Crewed Mars Vehicle (1,124.32 t IMLEO):** **~82.1%** propellant (~923.5 t across all burns), **0.18%** radiation shelter shielding (2.00 t—representing 3.1% of the 64.85 t habitat module), with the remainder in dry stages, aerobrake, habitat, and consumables [41].
* **MTAS Crewed Mars (2039):**
  * **NEP/Chem (678 MT):** **~74.9%** propellant (~256 MT Xe + ~252 MT LOX-LCH4), with ~25% in dry nuclear/propulsion systems, tankage, logistics, and habitat [8, 42].
  * **NTP (934 MT):** Propellant dominates (~850 MT LH2 cited in summary [8]; in the campaign breakdown, LH2 tankage alone is >200 MT—7× heavier than NEP/Chem tankage [43]).
* **Fusion Driven Rocket (90-day Mars, Gain 40, 130 MT):** **45.4%** solid lithium propellant (59 MT), **47%** payload mass fraction (ranging from 33% at Gain 20 to 68% at Gain 200), and **~7.6%** structure/power/engine [37].
* **AFFRE Mars (1,082 MT):** **32.5%** propellant and nuclear fuel (351.5 MT), **15.7%** payload (170 MT), and **~51.8%** dry structure, radiators, and engine [20].

*(Note on launch costs: CSIS/Our World in Data tracks historical LEO launch costs per kg in constant 2021 USD across small, medium, and heavy vehicles, though specific per-rocket dollar figures are plotted interactively in the chart rather than listed in the text excerpts [44, 45].)*

---

### 4. What Wears Out First & Maintenance Crew Hours

**What wears out first:**
* **Life Support (ISS ECLSS):** New, mass-reduced components with limited ground testing—specifically **water pumps**—have suffered unexpectedly high failure rates on the ISS [46]. More broadly, most operational ISS failures are caused by systems-level issues, interfaces, environmental problems, and intermittent faults rather than simple single-component wear-out [46].
* **Propulsion & Spacecraft Hardware:**
  * **Ion Thrusters:** **Accelerator grid erosion** from charge-exchange ion sputtering (penetrating the NSTAR grid at 30,352 hours) [47] and hollow cathode insert depletion [48].
  * **Hall Thrusters:** **Discharge channel wall erosion** (<10,000 hr for unshielded ceramic walls; magnetic shielding extends life past 50,000 hr, though front pole sputtering occurs) [49-51]. In water-propelled Hall thrusters, **reactive oxygen atoms/ions** accelerate ceramic erosion [52].
  * **Nuclear Thermal (NTR):** **High-temperature hydrogen corrosion** of fuel elements and coatings limits full-thrust core life to ~4 hours [7, 53].
  * **NEP Systems:** **Turbomachinery creep** in high-temperature Brayton converters, **micrometeoroid/debris leaks** in large radiators, and **thruster erosion** [54].
  * **Attitude Control:** **Reaction wheels** failed on Dawn (in 2010, 2012, and 2017), forcing reliance on finite hydrazine [18].

**Maintenance crew hours:**
* **ISS Empirical Data:** NASA's analysis of over a decade of ISS OPTimIS 24/7 crew schedules (4,000+ spreadsheets back to 2012) and failure logs built a component-level repair-time database, concluding that **crew time for ECLSS troubleshooting and repair has been much higher than initially estimated** [46, 55, 56]. *(Note: The retrieved ISS excerpts do not report a specific aggregate number of crew hours per week or year.)*
* **Orbital Vehicle Turnaround:** For an orbital manned vehicle checkout/maintenance/refuel cycle, the Exploration Studies breakdown budgets **82:40 to 118:40 total crew hours**—including **12:00** for unscheduled maintenance, **24:00** for contingency maintenance, **4:00–8:00** to remove and replace 2 engines/avionics boxes, **7:00** for tank conditioning, **42:00** for propellant transfer, **2:00** for docking, and **2:00–16:00** for prelaunch/securing [57].

---

## Added by Ozymandias: cheapest routes, calculated

The notebook had no figures for Mercury, Vesta or Ceres. These are minimum-energy (Hohmann) transfers between circular, flat orbits. Real trips cost more, because Mercury, Vesta and Ceres have tilted orbits. Planet escape and capture are not included. Speeds are leaving plus arriving, in km/s.

| Route | Speed change | One way | Time between windows |
|---|---|---|---|
| Earth to Mercury | 7.5 + 9.6 | 105 days | 0.3 years |
| Earth to Venus | 2.5 + 2.7 | 146 days | 1.6 years |
| Earth to Mars | 2.9 + 2.6 | 259 days | 2.1 years |
| Earth to Vesta | 5.5 + 4.4 | 398 days | 1.4 years |
| Earth to Ceres | 6.3 + 4.9 | 472 days | 1.3 years |
| Earth to Jupiter | 8.8 + 5.6 | 997 days | 1.1 years |
| Mars to Vesta | 2.5 + 2.2 | 494 days | 3.9 years |
| Mars to Ceres | 3.3 + 2.8 | 574 days | 3.2 years |
| Vesta to Ceres | 0.7 + 0.7 | 750 days | 17.2 years |
| Ceres to Jupiter | 2.6 + 2.2 | 1,452 days | 7.5 years |

## Checks

- The nuclear thermal Mars ship is listed at 934 t in total, with about 850 t of hydrogen and more than 200 t of tanks. Those cannot all be true. Do not use its propellant share.
- Dawn's 11 years include years in orbit at Vesta and Ceres, so it is not a travel time.
- The simulation assumes about 205 days from America to Ceres. That is far faster than the cheapest route and needs a powerful engine.
- No total for maintenance hours was found. That stays a guess.
