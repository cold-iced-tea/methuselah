# Travel recheck · Voyages 65e00bb and Claims 0ce7a2c

**Keep the burn records. Block automatic arrivals and sales.** The new solver both approves flights that miss by millions of kilometres and rejects a crossing its own physics permits. The [first review](travel-claims-yard-astra.md) still applies where noted below.

## 1. The solver and checker make the same integration error

**All seven quotes passed their checker.** I independently replayed `evaluate_transfer` ledgers with SciPy DOP853 (rtol 1e−12), matching ephemerides, Hermite knots and gravity switches. Use solar tide and tangential ±F/m in spirals, inertial or rotating RTN commands elsewhere and `dm/dt = −m |a_thrust| / ve`. Mass and thrust checked out. Distances are from target centre.

| Route | Ship | Day out + days flying | Water t | Independent arrival |
|---|---|---|---:|---|
| Mars → Ceres | X | 563 + 433 | 148.991 | 34,891,362 km, expected 569.7 |
| Ceres → Vesta | X | 421 + 620 | 131.797 | 131,611 km, expected 361.385 |
| Earth–Moon L1 → Ceres | Y | 189 + 632 | 983.681 | 578.48 km, radial +13.75 m/s instead of zero |
| Ceres → A | Z | 107 + 208 | 18.631 | 2,940,225 km, 215 m/s |
| A → Ceres, conditional on reaching A | Z | 335 + 219 | 20.884 | 562.40 km, radial −2.37 m/s |
| A → B | Z | 127 + 113 | 11.365 | 0.168 m |
| B → A | Z | 260 + 109 | 11.340 | 0.123 m |

Day 0 is 2180-08-14. A copies the test 402735 elements, B adds 0.53° mean anomaly, both massless. Returns carry remaining water and endurance after 20 days on site. Five crew, one electric gear, efficiency 0.65. In dry/water/cargo/stores tonnes, exhaust km/s, N, MW and endurance days, X = 305/520/62/13, 65, 8500, 430, 950. Y = 480/1250/550/20, 32, 1625, 40, 650. Z = 255/112/23/10, 30, 126, 3, 700.

* `finite_burn.py:179` and `checker.py:164,519` both take 24 RK4 steps per orbit. At Mars spiral exit I measure **639.44 m/s** velocity error. Halve the steps twice and it falls to 22.27 then 0.85. Capture checks tolerate 200 km or more and 35 m/s in speed alone. Require convergence, reshoot through capture and check both vectors or all required orbit elements. Reject terrain intersections.
* The original 157/192/120-day outbounds miss by **2.62/3.41/1.93 million km** despite plausible fuel. The 90 N, 346 t ship's 800 h local flight misses its assigned point by **259,664 km** even under Ceres gravity alone. `solve_local_ceres_finite_burn` also picks a convenient target phase. Require a dated target.
* `trajectories.py:_cislunar_quote` bills the Apollo fixture 3.164 km/s while applying a **7.833 km/s** vector. Propagating that burn crosses Earth radius 6,378.137 km after **131 s**. Even their checker fails. Solve departure geometry and bill the executed burns. Gate booking on verification.

## 2. Pausing changes the trajectory. Empty tanks still provide thrust

On X from Mars, advance once to arrival, then repeat via departure +123,457 s and JSON round-trip `FlightState`. JSON is lossless. Splitting the spiral changes arrival by **14,543 km and 331.7 m/s**. Resume from a canonical integration checkpoint and interpolate for reads.

At that split remove all 503.856 t of water from tank and mass. Before and after reload, `advance_flight` clamps the tank to zero and arrives at **299.905 t**, below even 305 t dry. An empty rejected day-zero L1 ledger “arrives” without moving. `plan_abort` on the original quote recommends 15 days back to Mars, drops the 13 t stores mass and supplies no executable burns. Exhaustion forecasts solar drift even inside the Mars spiral. Neither changes the flight. In `flight.py` and `events.py`, reject invalid starts, stop at depletion, replan from live tanks and local gravity, persist the replacement schedule and verify arrival.

## 3. “No solution” is a search limit

**Day-zero NEP freighter, Earth–Moon L1 → Ceres, 650 days.** I found a longer angular path with 12 inertial arcs and six days of capture. From 2,510 t including the idle 160 t kick tank, **18.758 km/s uses 1,113.325 t water**, leaving 136.675 t and zero spare days. Peak 1,625 N needs 40 MW. Forward replay closes within 1 m and 0.001 m/s. The 120-day wait is avoidable in their model. It omits Earth and Moon gravity on departure. Verify escape before offering a ticket.

<details><summary>Replay the crossing</summary>

Start at the package L1 state. Apply each J2000 ecliptic acceleration in µm/s² for 4,636,800 s under solar gravity, throttling with mass at 32 km/s exhaust. On day 644 switch to Ceres gravity plus solar tide and full retrograde thrust relative to Ceres. Target 569.7 km circular along their equatorial E1 with velocity along E2.

```
-123.334637832 -269.417289237 -52.508545401
-0.0781838758837 -0.475267250629 0.345929370435
-32.1412013484 -53.2272304941 48.3828002634
19.0633592103 -665.916478285 8.34859523042
402.431355899 -455.556817837 -411.011007514
420.896893473 -137.170337831 -685.578496252
0.197367027626 0.0665132395718 -0.555230642552
0.0497452250885 0.227562629072 -0.545343433724
-0.177105755417 0.403506012666 -0.396831486091
-0.374391230393 0.447893491041 -0.104314071251
-264.512684492 223.584562399 60.4593139607
-766.088969988 489.433894901 327.434437269
```
</details>

**Dawn** also has room to improve. I kept 912 days, 897 kg, 92 mN, 30.4 km/s exhaust and 710/971 h spirals, with free phase. Minimizing integrated thrust acceleration over 32 equal inertial cruise arcs by multiple shooting gave **3.698 km/s**, 102.75 kg spent, under 5 m mismatch at capture entry. Their 4.824 misses Ceres by 32 million km and the benchmark defaults to five crew with 180 days of stores. Use an uncrewed fixture. [Garner et al., tables 2–3](https://electricrocket.org/IEPC/IEPC-2015-88_ISTS-2015-b-88.pdf#page=7) give 3.56 through cruise and 3.85 through RC3. 3.705 is a midpoint. Mission endpoints and power histories differ. Search more arcs and revolutions, report “no verified route found in this search” unless a physical bound rules it out.

## 4. Claims still settles work immediately and trusts forged evidence

* Seed 2180, register Juling as a company, forge a landing estimate for water ice, empty the wallet and request a haul road. With ice I get “Insufficient funds”, with deposits removed “not viable”. Public input checks improved. Require genuine observations in `engine.py:522,1589`. Day-zero landing at infeasible 2175 AR1 also returns a 620-day survey immediately.
* Earlier §§1–2, 7 remain open. Two bookings can reuse a hull and ignore quoted arrival time. Exact retries work in memory, but all three dispatchers still return cached data on changed actor/content. Bind receipts to actor and request. Buyer consent, one ruling per sale, atomic payment and persistent jobs remain missing. Keep Claims' rejected/partial ore lots and power/plant/haul caps. Verify equipment ownership, uniqueness and location, reserve capacity and settle only on delivery.

## 5. Bulk loses. Platinum can pay under specific conditions

Claims limits its warning to bulk cargo. Day-zero 2043 AV1 costs `floor(1.2 × (ceil(723.317 × 16) + 260 × 2192)) = 697,792`, rounded up over 620 t to **1,126/t**. Crew and markup alone cost 1,103/t. Even 160/t ore needs 4,275 t at that crew cost before fuel or mining. Seek a local buyer or cheaper transport. Dated elements and sequential loaded-return mass replace the 62-day shortcut, but `orbits.py:398–467` tests burn duration against Lambert legs, omits kick and stores, and `engine.py:1438` assumes full loads. Charge a real manifest or require booked co-freight.

**One dedicated trip.** Seed 2180, demo later prices, 2175 AR1, day 11,170. My NEP trip takes 170 + 50 + 170 days with 480 t dry, 160 t idle kick, 20 t stores, 121 t crew kit and 609 t water. At day 11,340 register and work platinum for 50 days as a skill-70 crew. All 34 t sell at 42,000/t. Burning 572.895 t at 48/t gives **1,058,854** for the whole voyage by the same rule. After 55,240 operations and 750 registration, **313,156** remains for survey, equipment and other costs. Break-even requires 27 t at fixed costs and a working substitute for the kit's Ceres grid connection.

To reproduce, propagate Claims' elements with Sun and Ceres gravity on the ship, negligible rock gravity. Shoot from 569.7 km circular (+X, +Y velocity) at both ends, backwards from day 11,560 at 851.104781 t for the return. Use the 1,625 N, 32 km/s main drive. Apply six days full tangential thrust (retrograde on capture), then solve for two 82-day inertial accelerations matching rock position and velocity. Masses at the rock are 1,069.333 and 1,103.333 t. Juling stays profitable locally. Six runs less full rent and upfront earn 42,053, stopping after four earns **52,253**.

## Other first-review fixes

Keep custom Hill lookups, power caps, sequential wet mass, endurance gates, circular speed and zero-phase cost. L4–L5 in one hour and the family 62-day flight now fail. Hybrid kick sequencing remains absent. Yard was outside the two pinned fixes. At 9ad12e6 Roads estimates replace the 48-day contract. Export, engine compatibility, draining, duplicate removals, co-location and stripped slots improved. Field bypass still lacks custody checks and repairs still skip straight to completion.
