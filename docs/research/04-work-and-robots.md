# Work and robots: answers from Gemini Notebook

Pasted by Kash on 2026-12-24. The bracketed numbers are notebook citations. Until the source list arrives, nothing here counts as sourced.

### 1. Industry Staffing Ratios & Changes Since 1950

| Industry | Staffing / Productivity Ratio | Change Since ~1950 & Automation Evidence |
| :--- | :--- | :--- |
| **Coal Mining** | **Output per hour:** **6.8 tons/miner-hr** U.S. avg in 2017 [1]; **10.24 tons/hr** (surface) vs. **3.60 tons/hr** (underground) in 2020 [2, 3].<br>**Regional spread:** **2.4 tons/hr** (Appalachia) vs. **28.8 tons/hr** (Powder River Basin) [4]. | **5× productivity gain** over 60 years [5], driven by large surface equipment in thick Western seams [4]. U.S. coal employment fell from >90,000 in 2011 to ~42,117 in 2020 [3, 6] and **34,000** in 2025 [7]. |
| **Nuclear Power** | **0.58–0.62 workers/MW** (~1,079/plant, 660/reactor) in U.S. EPA data [8]; **0.745 avg** (**0.719 median**) employees/MW in EUCG data [9]; **0.5–0.6/MWe** target for modern medium reactors [10].<br>**Fuel supply:** **11.2 workers per billion kWh** [8, 11]. | **SMRs require more staff/MW** than large plants (e.g., 0.63/MW for 1×262 MWe GT-MHR vs. 0.23/MW for 4×262 MWe) [12, 13]. O&M is **72% of generating cost** (80% labor) [14]; robots are mostly limited to **inspection ROVs and indoor UAVs** rather than physical repair [15]. |
| **Power & Utilities (Non-Nuclear)** | **FTEs per GW-yr (2019 EPA):** Coal **235.1**, NGCC **133.3**, NGCT **109.3**, Wind **212.8**, Solar **285.9**, Geothermal **527.3**, Hydro **2,745.8** [16].<br>**U.S. total (2025):** **1,591,000** utility workers (**0.97%** of U.S. employment; **0.52%** electric power, **0.19%** water/steam, **0.09%** gas, **0.06%** sewage) [17, 18]. | Solar, wind, and battery labor factors per GW are projected to **decline through 2050** alongside capital costs [16]. |
| **Food Production** | **U.S. total (2025):** **2,225,000** in agriculture, forestry, fishing, and hunting (**1.36%** of workforce) + **1,649,000** in food manufacturing (**1.01%**) = **2.37%** combined [18, 19]. | Food & beverage accounted for **\$1,128 million** in U.S. robotic capital spending in 2022 [20]. |
| **Offshore Platforms** | Constrained by **POB (People on Board)**—capped by beds and lifeboat capacity (e.g., 50 POB × 10 hr/day = **500 worker-hrs/day**) across operations, management, and repair crafts [21-23]. | **Normally Unoccupied Installations (NUIs)** operate without permanent crew, relying on daylight helicopter trips (7–8 passengers) for maintenance [23]. |
| **Shipyards & Ports** | **Ship & boat building (2025):** **237,000** U.S. workers (**0.14%** of workforce) [24]. | *Specific tons/TEU-per-worker ratios for ports and shipyards, and 1950s baselines for non-coal sectors, are not detailed in the retrieved passages.* |
| **Semiconductors** | **U.S. total (2025):** **627,000** workers in semiconductors & electronic components (**0.38%** of workforce) [25]. A single 40,000 wafer-starts/month fab requires **~2,400 STEM specialists** [26]. | Semiconductors & electronics accounted for **\$1,032 million** in 2022 U.S. robotic capex [20], with North American robot orders up **97.6%** in Q3 2026 [27]. |

---

### 2. Industrial Robot Costs, Power, Maintenance, and Lifetime

* **Purchase & Integration (Buy):**
  * **Arm only:** **\$25,000–\$180,000** in 2026 (most fall in **\$30,000–\$80,000**; North American orders averaged **~\$65,000** in 2026, with cobots at ~\$33,000 and conventional arms at ~\$68,000) [28, 29]. By payload, Chinese tier-1 arms run ~\$15k–\$180k vs. \$25k–\$280k for Japanese/EU premium arms [30].
  * **Total deployed cell:** **3–4× the arm price** (**\$80,000–\$400,000** typical; up to **\$580,000** for super-heavy cells) [28, 29, 31, 32]. The arm is only **30–40%** of cell cost; positioners/conveyors (**10–25%**), integration labor (**10–20%**), end-of-arm tooling (**5–15%**), process equipment (**5–20%**), and safety (**5–10%**) make up the rest [33].
* **Operating & Energy Cost (Run):**
  * An average industrial robot draws **~3 kW** (**21,915 kWh/year** at 20 hr/day) [34].
  * A medium 100-kg payload robot draws **7.35 kW**, costing **~\$0.75/hour** in electricity at \$0.10/kWh [35]. Even at the same 700-kg payload, a 4-axis palletizer averages **1 kW** vs. **5 kW** for a 6-axis arm [36].
* **Maintenance & Repair (Repair):**
  * **Annual opex** (maintenance, spares, consumables) runs **7–12% of initial cell capex per year** (e.g., \$9,000–\$17,000/yr on a \$100,000 cell, including Year 3 gearbox service and Year 7 major overhaul/cable replacement) [37].
  * **7-year Total Cost of Ownership (TCO)** is **1.8–2.5× initial capex** [28, 37]. After early years requiring only oil/grease, internal cables wear out and a **full refurbishment** is typically needed at **10–12 years** [38].
* **Service Life:**
  * The IFR uses a conservative **12-year** operational lifespan, while a UNECE/IFR manufacturer study found actual average life is **closer to 15 years** [39].
  * **Low-cost robots** have an expected service life of **under 5 years** [40].

---

### 3. Workforce Share in an Isolated City of 1.5 Million

In an open, industrialized economy (using 2025 U.S. BLS shares as a baseline), the employed workforce (**~47–50%** of total residents, or ~700,000–750,000 workers in a 1.5M city) distributes across these sectors as follows:

* **Food Production (Agriculture + Food Mfg):** **2.37%** (**1.36%** ag/forestry/fishing + **1.01%** food manufacturing) [18, 19].
* **Utilities:** **0.97%** (**0.52%** electric power, **0.19%** water/steam/AC, **0.09%** natural gas, **0.06%** sewage) [17, 18]. If powered by **~1–2 GW of nuclear**, that requires **~580–1,240 workers** (at 0.58–0.62/MW) [8], or higher per-MW staffing if using smaller SMRs [12].
* **Mining, Quarrying, Oil & Gas:** **0.32%** [7, 18].
* **Manufacturing (Total):** **9.26%**—including **0.38%** in semiconductors/electronics and **0.14%** in ship/boat building [18, 24, 25, 41].
* **Construction:** **7.41%** [18, 41].

*(Note: Because U.S. shares assume global trade, an **isolated** 1.5M city would have to shift a larger share of workers into agriculture, mining, and basic manufacturing to replace imports, while sectors like commercial ports would shrink.)*

---

### 4. What an Isolated City of 1.5 Million Cannot Make—and Why

1. **Modern Semiconductors:**
   * **Capital & Infrastructure Scale:** A single advanced fab costs **\$20–30 billion**, takes years to build, consumes up to **15 million liters of ultra-pure water per day**, and requires up to **100 MW** of continuous power [42].
   * **Talent Density:** A 40,000 wafer-starts/month fab needs **~2,400 specialized STEM degree-holders** [26], and chipmaking expertise requires a decade of hands-on experience concentrated in massive clusters (Taiwan, South Korea, Silicon Valley) [42].
   * **Global Chokepoints:** Even major nations cannot replicate the full stack: **ASML** holds **100% of EUV lithography** [43], three U.S. firms (**Synopsys, Cadence, Siemens EDA**) control **~74% of EDA design software** [43], and **40% of demand** still requires separate legacy-node supply chains [42]. Full national self-sufficiency would raise chip prices **35–65%** due to suboptimal scale [44].
2. **Complex Heavy Machinery & Nuclear/Subsea Systems:**
   * Remote or isolated industrial sites (such as isolated nuclear stations like Bilibino) lack the local training pipelines and OEM manufacturing ecosystems to build or overhaul specialized turbines, reactor components, and precision robotics, forcing reliance on external manufacturers and specialist contractors [45-47].

---

## Added by Ozymandias

- **Checked:** the U.S. Bureau of Labor Statistics 2025 table gives about 7.5% in construction and 1.0% in utilities, as shares of nonagricultural jobs. That agrees with the notebook. The other figures are unchecked.
- **Biggest finding:** a normal population has about 47 to 50% of all residents in work. The simulation opens with 1,335,000 jobs for 1,500,000 residents, or 89%. It has almost no children, retired people or carers.
- **Mining check:** U.S. underground coal at 3.6 tons an hour is about 29 tons in an 8-hour shift, and the average mine about 54. The proposed 36 tonnes for Ceres's ice workers is a fair guess. The old figure of about 5 was far too low.
- **Farming limit:** U.S. farm shares come from open fields. Indoor farms on Ceres would need more people, so 2.4% of workers is a floor.
- **Robot cost, worked out for a 250,000-dollar installed cell:** replacement over 12 to 15 years plus 7 to 12% upkeep comes to about 34,000 to 51,000 dollars a year before power. Run 20 hours a day, it covers 2.5 eight-hour shifts, every day.
- **Missing:** staffing for air, water recovery and ports, all service sectors, and any comparison with Singapore, Iceland, Hong Kong or company towns.
