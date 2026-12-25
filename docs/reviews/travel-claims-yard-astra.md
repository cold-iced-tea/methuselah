# Travel, claims and ships before integration

**Keep the orbital and inventory calculations. Block bookings, ore sales and repairs from the shared clock until they consume real time and stock.** The 48-day contract cannot support the advertised service. The 62-day estimate cannot get the family ship to 402735. A simplified model supports the proposed 404-day round trip on 39.69 t of water. I also found a different catalogued rock reachable in **120 days one way**, leaving in the first year.

Reviewed Voyages `a59a7ad`, Claims `52d68d6`, Yard `d95af96`, their three package documents and §§1 and 7 of `family-ship.md`. Paths below start at each package. I used independent numerical integration and public ephemerides for the physics, and inspected source and exercised isolated demo/action fixtures for state changes. No planner supplied a trajectory to my calculations. All scrip figures use the demos' tables.

## 1. A ship can leave twice on the same fuel, and ore can be sold before departure

* **Voyages** — In `actions.py:apply/_handle_book`, book the documented 210-day express with two different IDs, identical departure and the same ship. A caller can supply even a fresh spec or template. With prices omitted both bookings are free. With prices present both can pay. Neither locks a hull, checks its location or debits a tank. The two records each start with 420 t. One flight alone uses about 364.6 t and should leave **55.4 t**. A second concurrent departure must fail. Abort and exhaustion return calculations without changing the record, and there is no arrival transition. Resolve one owned hull server-side, reserve it and its manifest, then post burns, deviations and arrival against that hull.
* **Claims** — In a seed-2180 world give a company 2.5M scrip and skill 70, stake registered Juling and work water ice for 30 days at time zero. I got **50,000 t and 800,000 scrip gross at second 0**. Correct delivered amount then is zero. Even with crew present the work ends no earlier than day 30. A six-day landing survey also returns immediately, and the demo installs a 45-day shaft and 25-day power line before the next call at the same time. `engine.py:505–569,1158–1386` returns completed results. Advancing time afterwards cannot undo a sale. Reserve people, rig and transport first, publish results at completion and sell after actual delivery. Enforce lease and title dates at execution.
* **Rejected delivery** — Make the station return zero accepted tonnes in that test. Extraction is already committed, there is no unsold stock account, and even partial acceptance ignores `tonnes_accepted`. The checker balances the deposit against mining events only. Put 50,000 t into an above-ground lot, move just accepted units out, and reconcile pit + lots + cargo + receipts. An exception after depletion but before caching the result must not execute the job again.

## 2. A seller can spend the buyer's balance. The same sale can pay restitution twice

In `claims/engine.py:742–770,867–1008`, register two firms with 2.5M each. A surveys Juling then calls `sell_survey` naming B and 12,000 scrip. I saw B drop to **2,488,000** without B acting. Expected **2,500,000** until acceptance. Claim sales and lease charges have the same missing counterparty decision. Require an unexpired buyer or lessee authorization covering item, price, parties and terms.

Repeat the demo's `report_fraud` with the same buyer, sale and drilling evidence under a new action ID. I got a second 20,000 payment, **40,000 on a 20,000 sale**. The second 10,000 fine was announced but absent from the ledger. `engine.py:1388–1538` creates another dispute and ignores settlement failures. Bind one adjudication to one sale, record unpaid liabilities and distinguish ordered from transferred amounts.

### Duplicate handling across all three

Send a successful request again unchanged, then reuse its ID with changed details, then change actor and kind. Look at `voyages/actions.py:apply`, `claims/engine.py:446–503` and `yard/yard_ops.py:871–952`.

| Case | Actual result | Required result |
|---|---|---|
| Exact retry, same live dispatcher | One effect, duplicate on retry | Preserve this across restart |
| Different payload or actor | All look up ID alone before authorization and return the prior data. B received A's private survey receipt and even an unknown Yard actor got another person's work order | Reject conflicts without returning any prior data |
| Fresh ID, wrong actor | Some ownership checks work, e.g. abort and mining. No dispatcher verifies who supplied actor or delegation. Yard owner can bill someone else's ship | Authenticate at entry, check delegation and authority over each resource and payer |
| Future sender time | Voyages refuses. Claims took a survey stamped 999999 at zero. Yard advanced to 99999999 even for an unknown actor | Only server time advances the world |

Even with fresh IDs the quoted journey can change. Request a specific `arrival_time_s` in `quote_voyage` then send the same details to `book_voyage`. Only the former forwards the arrival constraint. Bind booking to the accepted itinerary and manifest or return a new quote.

Keep an immutable receipt keyed by command ID and bound to authenticated principal, delegation and canonical request, including times. Resolve viewer references there. Claims falls back to raw IDs in `_resolve_id`, Voyages returns a voyage ref but expects its raw ID back. Keep raw payment entries internal. Commit state, receipt and payment legs together. Claims' stand-in ledger returns success for a reused ref even if amount changes. Yard reuses one order ref for several payments and does no rollback on external refusal. Voyages and Claims ignore failed compensations. Test refusal on leg two and restart after leg one. Expect either the complete transaction once or zero net change, with a distinct stable reference per leg.

## 3. Yard's winning ore contract has no flight behind it

`demo.py:169–218` supplies 3,350 m/s, 48 days and a name. `yard_ops.py:1005–1145` has no target state. At 149,597,870.7 km/AU the one-way gap is 22,439,681 km. In 24 days that is **10.822 km/s relative average**. For a nearby co-moving target in straight-line free flight, depart, stop, return and stop cost **43.29 km/s** impulsively. At 3.35 total the same calculation permits **0.01161 AU** each way or needs **620 days** round trip at 0.15 AU. These are scale checks. Orbital motion matters over months and an approaching target changes both interception and braking.

Marrow-R really can carry `220/(exp(3.35/4.46)−1) − 122.56 − 4.07 = 69.91 t` under that single fixed-mass budget. Even empty of cargo it has only **4.49 km/s**. Set loaded fuel to zero and the estimate still returns six trips and +551,250 a year. It budgets 1,320 t a year at 191,400 scrip using tank capacity. It delivers no actual fuel. With no feasible departures the contract earns **zero revenue**. Holding the demo's fixed charges gives −430,550 a year before alternate work. Require dated feasible outbound and loaded return legs, check loaded mass and acceleration again, and reserve each fill from a depot. Test the refit on a named local route.

## 4. The 62-day crossing fails. A universal five-month minimum fails too

`claims/orbits.py:standin_ceres_orbit, make_default_voyage_provider` uses `round(35 + 220 × distance_AU)` through 0.25 AU. It jumps from 90 to 125 days just beyond that boundary. Its velocity estimate ignores phase below 0.35 AU. There is no ship parameter. The result at 0.121 AU is indeed **62 days**, a generic one-way estimate. The provider prices an 18,000 t bulker. A probe is assigned 40 days, a landing 69 and drilling 83 by `surveys.py:64–80`. It never evaluated the family ship or an actual entry for 402735.

The fallback Ceres elements (2.7675 AU, 0.0797, 10.59°, 80.3°, 73.6°, 178.4° in a, e, i, node, argument, mean anomaly order) put Ceres **3.706 AU from its Horizons position** on day zero. Solve Kepler's equation and rotate the orbital coordinates to reproduce. Inject epoch-matched elements before generating sites, use one ephemeris for enforcement and flight, and remove the independent day formula. `worldgen.py:1030–1047` still takes a, i and node from constants. Pass all six elements. Also pass custom bodies to the Hill calculation. Claims names its first procedural rock `body:ast-00001`. Voyages' `evaluate_transfer` looks it up with custom metadata, then `hill_sphere_km` calls `get_body_info` without that metadata and raises KeyError. The Voyages tests use a different prefix.

### Independent flight checks

[JPL Horizons](https://ssd-api.jpl.nasa.gov/doc/horizons.html) gives a simultaneous day-zero separation of **0.121404 AU** and relative speed **0.619 km/s** for Ceres and 402735. After 62 days the gap is still 14.825 million km. I shot a Sun-only ballistic arc between those dates. It needs 2.773 km/s away from Ceres and 3.394 km/s to match the rock, even before local operations. At 90 N and 30 km/s exhaust, 346 t loses only 16.070 t in 62 days, giving **1.427 km/s**. All 45 t gives 4.180 km/s.

A separate upper bound rules out even a slow-gear flyby. For Ceres-relative speed v and radius r in km, use `w² = v² + 2 GM_C (1/440 − 1/r)`. Outside 440 km, w bounds speed and its increase is bounded by integrated non-Ceres acceleration since Ceres gravity cancels. Start at w < 0.42 km/s. Inside 20 million km of Ceres the solar differential contributes at most `2 GM_sun × 2e7 × 62 days / (3.8e8 km)³ = 0.519 km/s` over this interval, rounding up. Even allowing another 0.02 km/s for motion of the reference ephemeris gives less than 12.8 million km of travel. This also keeps the bound self-consistent.

| Rock and departure from 100 km mean-altitude orbit | Arrival | Time | Water burned |
|---|---|---:|---:|
| 402735, 21 Oct 2180, early arrival | 27 Mar 2181 | 157 d | 38.68 t |
| 402735, 21 Oct 2180, coast between burns | 1 May 2181 | 192 d | 20.53 t |
| Return after 20 d there, 21 May 2181 | Ceres orbit 29 Nov | 192 d | 19.16 t |
| **392179 (2009 LZ2), 10 Aug 2181** | **8 Dec 2181** | **120 d** | **21.11 t** |

The slower pair costs **1.835 and 1.820 km/s**, including spirals, with 5.31 t water left at home. The proposed 1.93 each is a reasonable allowance. I used 286 t ready, 15 t carried both ways and 45 t water. These are existence examples, with no allowance for docking phase, breakdown, asteroid gravity, life support consumption or navigation uncertainty. The faster 402735 crossing leaves only 6.32 t and has no demonstrated return. Keep the seasonal trip. Do not advertise 165 days as a hard floor.

I screened **87,378** common-epoch [JPL SBDB](https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html) objects (full precision, JD 2461200.5, a 2.45–3.10 AU, i 5–16°, node 45–115°, e < 0.20). I propagated under gravity from the Sun and eight planetary systems, 12-day RK4 steps, then ranked close approaches by relative speed and displacement on a three-day grid. I rechecked candidates with Horizons. The original 136,000 IDs are absent from the supplied document. I cannot tell whether 392179 was among them. Its opening separation is **0.365 AU**. Looking only at today's nearest objects misses later windows. The 120-day result establishes a one-way possibility and says nothing about earning a living there or getting home.

## 5. Voyages validates the wrong trajectory for low thrust

* **Local** — `local.py:339–438` samples a distance ladder. At 200,000 km the slowest default option takes 250 h and costs 410.56 m/s. The family's slow drive needs **435.45 h of burn alone**. Adding a longer option still uses an impulsive departure, a speed estimate and no target velocity. The Hohmann branch even caps circular target speed at 15 m/s, versus **111.9 m/s** at 5,000 km. The family document is right about the missing local solver. Reject these as executable plans until a finite burn integration meets both endpoint vectors. At phase zero `plan_phasing_rendezvous` approves even an empty, dead ship. Its 5 m/s on 346 t requires **57.66 kg and 19,221 s** at 90 N, versus 5 kg priced, 10 s burn, 600 s total. Apply the normal feasibility and pricing checks.
* **Heliocentric** — `trajectories.py:403–600,715–768` can substitute a cheaper Edelbaum estimate or apply a duty penalty while keeping Lambert velocities. At t=0 the continuous ship already has its departure excess velocity with **zero** fuel spent. The mid-trip state used by abort, rescue and drift is ballistic. `checker.py:138–150` checks the same ballistic endpoint and skips a zero vector. A coarse estimate can rank windows. Require a recorded thrust history, integrate gravity, mass and steering together, and verify position, velocity, per-tank reserves and remaining endurance independently. The advertised 695-day crewed freighter exceeds its 650-day stores by **45 days or 360 person-days**. Gate normal trips as well as aborts.
* **Cislunar** — `_cislunar_quote` gives the cutter Earth–Moon L4 to L5 in 3,600 s for 350 + 350 m/s, 30.49 t and 809 s rounded burn. The nominal 666,000 km chord requires about **185 km/s** mean geocentric speed. Reject. It also omits transfer vectors, so `sample_voyage_state` starts Earth–Moon flights with zero heliocentric velocity instead of Earth's roughly 30 km/s plus geocentric motion. Propagate in the appropriate frame or disable sampling and all dependent operations there.
* **Fuel accounting** — For the Apollo checker fixture's rounded 3.16 + 0.92 km/s, 45 t and 3.1 km/s exhaust, departure consumes **28.76 t**. Splitting total fuel in proportion to Δv reports only 25.51 t spent. Total need 32.93 t exceeds 30 t carried. Use sequential mass ratios. The hybrid path subtracts even arrival kick propellant before main burns and the sampler assumes half spent at launch, even for an arrival-only kick. Cislunar, local and rescue mass sums can omit the entire **160 t** kick load on the reference freighter. The checker accepts any two positive hybrid Δv values. Use one ordered burn ledger everywhere and verify the summed burns against it.

## 6. Yard loses hundreds of tonnes at export and repairs ships it cannot reach

**Mass and energy.** Run the Yard demo at seed 2180 and inspect `evaluate_assembly` and `export_for_voyages` for Long Hauler. In tonnes, 265.06 dry + 17.30 stores + 520 cargo + 380 propellant = **1,182.36**. Its actual 87.3 N at 29,550 m/s gives **11.457 km/s**. Copying just the matching fields into ShipSpec gives 645.06 t and inflates available Δv to **26.281 km/s**. `physics.py:935–956` sends capacity instead of laden cargo and drops stores. Pass loaded cargo, stores, crew mass, endurance, tank limits, flyability and net propulsion power explicitly. Do not silently substitute the family proposal's nominal figures for an aged assembly.

The actual jet needs 1.290 MW mechanical, plausible on the 2 MW drive input. The proposed quick gear's 800 N at 3,500 m/s needs 1.4 MW jet and 2 MW electrical at 70%. Slow gear needs 1.35 MW jet at full rating. Select one at a time. `physics.py:424–433,573–609` pools thrust whenever **any** fuel matches. Simultaneous compatible engines require `sum(F)/sum(F/ve)` and individual feed checks. Voyages' water tug specifies 100 kN at 3,800 m/s, **190 MW jet** versus 0.3 MW listed electric. A separate thermal source could do it. Specify and debit one or cap electric thrust at **158 N even at 100%**. With only the listed power it cannot lift 200 t from Ceres.

**Remote and missing parts.** Set Bramble's location to Mars and run the demo's second filter repair at Plant-9. I got a successful 6,590-scrip order and a healthy filter after one call. Expect no order or change until co-located. `yard_ops.py:217–328,358–420,469–693` checks shelf and tools but skips arrival. A repeated remove slot in a refit passes initial validation, then fails on the second pop after payment, time advance and first removal. Validate the whole resulting assembly on a copy first and atomically reserve a bay and materials.

In `wear.py:179–322`, strip the donor pump as in the demo, bodge the now empty slot, then take it again. Health is reset to 520–780 with no part, a mass scar is added with no material source, and a donor at health 1 can yield a part at 50. Same-owner hulls bypass the acting-owner test. Require custody and physical access to both, track empty slots, consume actual supplies and cap transfer health at donor health. Removing Bramble's tank in demo step 5 leaves **115 t** assigned to a tankless hull. Drain or transfer the contents with the tank. `step_operation` accounts for wear only, so never treat it as a fuel debit.

## 7. No usable mid-trip or mid-repair save

Recreate `VoyageDispatcher` halfway through a booking. It initializes empty active and seen dictionaries, so abort sees an unknown voyage and the booking ID is reusable. There is no snapshot/restore API. For the one-week filter repair, request a save on day 3. Yard has already jumped from second 0 to **604800**, made the part healthy and recorded the finished order. There is no day-3 job. Claims likewise has no pending survey or mining batch. Stock Python serialization of default Yard and Claims objects also failed on their local transfer/provider closures.

Persist the clock, pending events, immutable commands and receipts, references, ownership and reservations, flight state and control schedule, stores, wear, work progress, ledger references and RNG state. Rebind services on load. Compare a straight run with saves during a burn and at second 259200 of repair, then replay the command. Require identical position, remaining mass, next event, one charge, one part consumed and one completion at second 604800.

## 8. Hidden deposits leak through refusals

I removed Juling's deposits in a copy of a registered company owner's world and got identical `player_view` output. Now send `build_improvement` for water ice with improvement `bad` in each. `engine.py:1342–1369` answers “Unknown improvement” on real ground and “No matching deposit” on empty ground. **Zero cost, zero time, one bit** before prospecting. Even valid improvements can reveal hidden suitability. Validate public input first, require learned evidence or paid assessment and make unlearned cases indistinguishable. Extend `checker.py:69–123` to compare actions, errors, fees, notices and time as well as views. Recorded estimates and actual yield are legitimate observations.

## 9. Which profits survive?

**Juling still earns money on the demo's assumptions.** It uses Ceres surface freight. First run gives 149,520 gross − 67,987 operating − 37,380 transport − 22,428 royalty = **21,725** before lease rent. Six reported runs sum to 65,796. Deduct 8,000 upfront and 180 × 40 rent to get **50,596**, or **41,796** charging the entire 400-day lease. No asteroid flight enters that sum. But 3,453,012 kWh over 720 h needs **4.796 MW** on average. A 240 kW digger cannot do it alone. The demo bills 41,437 for grid power without reserving throughput. Specify the processing plant, grid and haulers. `engine.py:add_actor` even grants 320 t/day nominal capacity for an empty crew equipment list. Explicitly empty should give zero.

**2077 AB1 is a survey valuation.** In `demo.py:155–208`, prices change and the best annual distance is selected. At second 1091232000 the 0.2639 AU quote is 128 days and 1.441 km/s. Nitrogen salts give 160 − 25 extraction − 41 freight = **+94/t**. In the fallback tariff, holding Δv fixed, freight is `round(145 × 1.15 × (exp(1.441/22)−1) + days × 16 × 265/18000)`. At 165 days it is 50, at 192 it is 57, and margin first reaches zero at 524 days. Timing alone does not explain the profit. Changing just the duration field without repricing has no effect on `mining.py`.

Now keep the demo date and elements. For `body:ast-00002` use (2.9137, 0.045, 8.33°, 70.48°, 60.32°, 40.26°), the fallback Ceres above and periods 365.25 a^1.5 days. Shoot the direct Sun-only legs at 128 days each with immediate return. I get **4.759 + 3.389 km/s outbound, 6.875 + 5.036 home**. Pricing just that loaded return in the same formula gives **150/t** freight and **−15/t** margin. A different window, depot or carrier may win. Quote both legs, load factor, handling and buyer before treating paper value as income.

## What held and what to carry forward

* **Voyages** — Keep the dated vectors and element conversion, light-time calculation, single-engine mass and power identities, and high-thrust Lambert candidate generation. I shot independent Sun-only trajectories by adjusting the three initial velocity components until the propagated position matched Horizons. Earth 399 on 2020-07-30 11:51:09 TDB to Mars 499 on 2021-02-18 20:56:09 gives launch excess **3.81718 km/s**, C3 **14.57085 km²/s²**, arrival excess **2.552 km/s**. The published demo's 14.57 holds. Earth to Ceres from 2181-05-16 to 2181-12-12 gives **13.074 and 17.757 km/s** excess. The express's quoted 38.23 km/s requires **364.61 t and 19.59 burn days** at 14 kN. Its exact finite-thrust path remains unverified.
* **Mission comparisons** — [Apollo 11 flight plan, table 1-1](https://www.nasa.gov/wp-content/uploads/static/apollo50th/pdf/a11final-fltpln.pdf#page=17) lists 10,451.2 and 2,924.1 ft/s, or **3.186 and 0.891 km/s**. Voyages' 3.16 and 0.92 are close. Its 75.8 h starts at launch, about 2 h 44 min before TLI, and first capture was elliptical. Compare like endpoints and stages. For Dawn, [the ion propulsion team's report, tables 2–3 and §III](https://electricrocket.org/IEPC/IEPC-2015-88_ISTS-2015-b-88.pdf#page=7) gives **3.56 km/s through cruise and 3.85 through RC3**. The checker's March arrival falls between them. The 4.39 result is roughly 14–23% high against those bounds. Withdraw the 3.00 baseline, +46% and universal conservatism claim.
* **Yard and Claims** — Keep serial histories, stock and tool checks, single-drive assembly budgets and thermal diagnostics, bounded deposits, declining accessibility, survey records, title layers and the paired-view test. Replace the three independent command caches, instant work and settlement, fallback freight and catalog phase, and flight-state interpolation. A single server clock, inventory and transactional job record should determine when anything moves, changes hands or becomes known.

## Reproduce the finite-thrust examples

Use these public geometric heliocentric J2000 ecliptic vectors in km and km/s, sampled daily at midnight TDB from 2180-08-14. Save the text as `1`, `392179` and `402735` respectively. I used Ceres JPL#48, 392179 JPL#26 and 402735 JPL#27. Later orbit solutions can move the endpoints.

[Ceres vectors](https://ssd.jpl.nasa.gov/api/horizons.api?format=text&COMMAND=%271%3B%27&EPHEM_TYPE=%27VECTORS%27&CENTER=%27500%4010%27&START_TIME=%272180-08-14%27&STOP_TIME=%272182-01-01%27&STEP_SIZE=%271%20d%27&CSV_FORMAT=%27YES%27&VEC_TABLE=%272%27) · [392179 vectors](https://ssd.jpl.nasa.gov/api/horizons.api?format=text&COMMAND=%27392179%3B%27&EPHEM_TYPE=%27VECTORS%27&CENTER=%27500%4010%27&START_TIME=%272180-08-14%27&STOP_TIME=%272182-01-01%27&STEP_SIZE=%271%20d%27&CSV_FORMAT=%27YES%27&VEC_TABLE=%272%27) · [402735 vectors](https://ssd.jpl.nasa.gov/api/horizons.api?format=text&COMMAND=%27402735%3B%27&EPHEM_TYPE=%27VECTORS%27&CENTER=%27500%4010%27&START_TIME=%272180-08-14%27&STOP_TIME=%272182-01-01%27&STEP_SIZE=%271%20d%27&CSV_FORMAT=%27YES%27&VEC_TABLE=%272%27)

Start with a circular 569.7 km radius orbit using the [Dawn pole](https://sbnarchive.psi.edu/pds3/dawn/grav/DWNCGRS_2_v3_181005/DOCUMENT/CERES_COORD_SYS_180628.PDF#page=1), free phase. I chose a tangential spiral then solved for two constant inertial accelerations by zeroing six arrival residuals. Throttle down with mass, using `F = m |a|` and `dm/dt = −F/ve`. The return is integrated backwards from a retro-thrust capture to the rock, matching the outbound residual mass after the stay. No mass is added there. Planetary perturbations are present in the targets but omitted on the spacecraft, with point-mass Sun and Ceres. The residuals measure numerical closure within this model. Real position uncertainty will be much larger.

Run with NumPy and SciPy. The columns printed are final tonnes in integration order, position error in km and velocity error in km/s. I got 324.894, 307.321, 325.467 and 325.467 t respectively, residuals below 0.002 km and 1e−9 km/s. Peak forces after the initial 90 N spiral were 71.45, 87.85, 86.25 and 77.26 N or less.

```python
import numpy as np
from scipy.integrate import solve_ivp
from scipy.interpolate import CubicHermiteSpline
from numpy.linalg import norm

def vectors(file):
    rows = open(file).read().split('$$SOE')[1].split('$$EOE')[0].strip().splitlines()
    return np.array([r.split(',')[2:8] for r in rows], float)

D = 86400
C = vectors('1')
cb = CubicHermiteSpline(np.arange(len(C))*D, C[:,:3], C[:,3:])
def replay(target,k,m,initial,days,first,last):
    y = np.array(initial)
    start = t = k*D
    sign = np.sign(days[0])
    for j,dt in enumerate(days):
        if dt == 0: continue
        u = 1e-7*np.array([None,first,[0,0,0],last][j]) if j else None
        def rhs(t,y):
            r,v = y[:3],y[3:]
            c = cb(t)
            p = c+r if j==0 else r
            d = r if j==0 else r-c
            g = -132712440042*p/norm(p)**3 - 62.6284*d/norm(d)**3
            if j:
                return np.r_[v,g+u]
            a = sign*90e-6/(m-3e-6*(t-start))
            return np.r_[v,g-cb(t,2)+a*v/norm(v)]
        y = solve_ivp(rhs,(t,t+dt*D),y,method='DOP853',rtol=1e-11,atol=1e-12).y[:,-1]
        t += dt*D
        if j==0:
            m -= dt*.2592
            y += C[int(t//D)]
        else:
            m *= np.exp(-dt*D*norm(u)/30)
    e = y-vectors(target)[int(t//D)]
    print(m, norm(e[:3]), norm(e[3:]))

replay('392179',361,346,
 [91.377682908895,561.54887645477,-29.513868241739,-.32376283114803,.055078914594731,.045565199169198],
 [18,25.5,0,76.5],[.0571771263875,-.3978030516765,-.1324701192535],
 [2.0534645951055,.2677573163884,.3459036111066])
replay('402735',68,346,
 [480.342829838805,296.084350743334,-78.5042232452938,-.171754055092857,.283106026205753,.0168454007490814],
 [18,55.6,0,83.4],[1.07925127743909,-1.99050552316364,-1.22345349671503],
 [-1.48451744714471,1.71088214275051,1.38399926349431])
replay('402735',68,346,
 [515.13201811358,229.19828230537,-81.640929088902,-.13330118549259,.30339646813249,.010659367347546],
 [18,24,104,46],[.3390756935395,-1.8367113017396,-.6482499732825],
 [-1.4980326917287,1.5467616717531,1.3873914422268])
replay('402735',472,306.30931763335,
 [121.83734315529,555.49344865102,-33.775439577627,-.32034763885073,.072971248052089,.044551456561296],
 [-18,-24,-104,-46],[-.0737496409372,-2.0276415343865,.2178079712709],
 [.6165122227556,2.0403991242938,-1.044272045079])
```
