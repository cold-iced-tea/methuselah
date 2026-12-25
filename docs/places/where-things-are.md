# Where things are, from 14 August 2180

The one table of distances, message delays, departures and arrivals. [earth-moon.md](earth-moon.md), [mars.md](mars.md), [belt.md](belt.md) and [ledger.md](ledger.md) all use it. If a date elsewhere disagrees, this page wins.

Positions are real and calculated: NASA's [JPL Horizons](https://ssd-api.jpl.nasa.gov/doc/horizons.html), measured from the Sun, at 00:00 TDB, every five days from 14 August 2180 to August 2200. Ship sizes are **(proposed)**. Recompute everything with `tools/where_things_are.py` (standard library only).

## What this changes

1. **Themis and Hygiea are never neighbours.** They open 5.77 AU apart and stay more than 5.2 AU apart through 2200. Themis and Antiope open 3.79 apart and never come within 3. Similar orbits keep them on different sides of the Sun.
2. **Themis's neighbour is Vesta.** They are 0.97 AU apart on opening day, eight minutes by radio, and a cheap crossing is open until 1 January 2181. They then drift apart, to about 3.1 AU by 2182.
3. **Vesta is far from Ceres**, 4.34 AU. The next cheap ice leaves Ceres between May 2183 and September 2184, and lands from late 2186.
4. **Psyche's cheap customers and suppliers now are Mars and Earth**, not Ceres.
5. **Kleopatra is one AU from Ceres today and leaving.** The sensible crossing is in 2184.
6. **There is no job on a named asteroid within a short hop of Ceres.** Everyday flying is to small nearby claims, which still have to be chosen from the real catalogue.

## Distance and message delay

Delay is one way. A question and its answer take twice as long, plus thinking time.

| Pair | Opening distance | One-way delay | Closest before August 2200 |
|---|---:|---:|---|
| Ceres–Earth | 2.55 AU | 21.2 min | 1.59 AU, February 2193 |
| Ceres–Mars | 3.66 AU | 30.5 min | 1.02 AU, February 2189 |
| Ceres–Vesta | 4.34 AU | 36.1 min | 0.69 AU, May 2185 |
| Ceres–Kleopatra | 1.00 AU | 8.3 min | 0.65 AU, January 2199 |
| Ceres–Pallas | 2.80 AU | 23.3 min | 2.79 AU, January 2185 |
| Ceres–Alinda | 3.54 AU | 29.4 min | 0.43 AU, February 2194 |
| Ceres–Hungaria | 3.48 AU | 28.9 min | 0.97 AU, October 2191 |
| Ceres–Themis | 3.99 AU | 33.2 min | 0.74 AU, August 2200 |
| Ceres–Juno | 4.69 AU | 39.0 min | 2.57 AU, May 2198 |
| Ceres–Psyche | 5.31 AU | 44.2 min | 1.33 AU, March 2199 |
| Ceres–Hygiea | 5.46 AU | 45.4 min | 0.38 AU, February 2190 |
| Ceres–Antiope | 6.18 AU | 51.4 min | 0.76 AU, August 2196 |
| Ceres–Jupiter | 7.40 AU | 61.6 min | 2.09 AU, July 2200 |
| Ceres–Patroclus | 7.54 AU | 62.7 min | 1.84 AU, November 2191 |
| Earth–Mars | 1.11 AU | 9.3 min | 0.39 AU, September 2193 |
| Earth–Hungaria | 1.07 AU | 8.9 min | 0.83 AU, September 2188 |
| Earth–Alinda | 1.61 AU | 13.4 min | 1.32 AU, October 2188 |
| Earth–Psyche | 2.90 AU | 24.1 min | 1.63 AU, August 2199 |
| Earth–Hygiea | 2.97 AU | 24.7 min | 1.75 AU, June 2184 |
| Earth–Vesta | 3.45 AU | 28.7 min | 1.14 AU, June 2185 |
| Earth–Themis | 3.70 AU | 30.8 min | 1.75 AU, March 2186 |
| Earth–Patroclus | 5.13 AU | 42.7 min | 3.56 AU, September 2190 |
| Earth–Jupiter | 6.23 AU | 51.8 min | 3.95 AU, September 2188 |
| Mars–Hungaria | 0.79 AU | 6.6 min | 0.38 AU, July 2198 |
| Mars–Alinda | 1.64 AU | 13.7 min | 0.22 AU, July 2181 |
| Mars–Psyche | 1.89 AU | 15.7 min | 1.17 AU, December 2189 |
| Mars–Hygiea | 1.99 AU | 16.5 min | 1.24 AU, July 2200 |
| Mars–Vesta | 3.49 AU | 29.0 min | 0.88 AU, April 2182 |
| Mars–Themis | 4.00 AU | 33.3 min | 1.67 AU, November 2195 |
| Mars–Jupiter | 5.88 AU | 48.9 min | 3.52 AU, March 2190 |
| Vesta–Themis | 0.97 AU | 8.0 min | 0.35 AU, April 2191 |
| Pallas–Themis | 1.39 AU | 11.6 min | 1.39 AU, August 2180 |
| Hygiea–Psyche | 2.14 AU | 17.8 min | 2.14 AU, August 2180 |
| Hygiea–Themis | 5.77 AU | 48.0 min | 5.27 AU, March 2185 |
| Themis–Antiope | 3.79 AU | 31.5 min | 3.05 AU, April 2185 |
| Psyche–Themis | 4.17 AU | 34.7 min | 0.28 AU, June 2198 |
| Jupiter–Patroclus | 4.98 AU | 41.4 min | 4.95 AU, July 2192 |

Callisto to Europa is 4.0 to 8.5 seconds one way, so 8 to 17 seconds for a round trip before relays and processing.

**When the Sun is in the way.** The assumed rule is that messages to and from Earth are blocked for two to four weeks about every 15 months **(assumed)**. The real geometry is gentler for Ceres. Its orbit is tilted, so it often passes above or below the Sun as seen from Earth. Counting anything within 5 degrees of the Sun as blocked:

| Link | Dates |
|---|---|
| Earth–Ceres | 29 December 2180 to 9 January 2181; 1–14 July 2183; 4–11 November 2184; 2–8 May 2187 |
| Earth–Mars | about 34 days around 25 November 2181 |
| Mars–Ceres | about 49 days around 10 February 2181 |

So on this measure Ceres loses 7 to 14 days, and some 15-month cycles pass with no block at all. To keep "two to four weeks every 15 months", the game must set a wider angle or say that relays are poor. That choice is still open. The first block, over New Year 2181, falls out of either rule.

## Departures and arrivals

These are coasting paths between real positions. Both ends are flown after leaving, or before entering, the body's own gravity. No planets are used for a push.

- **Next cheap trip** is the least total speed change in the next good season, and **season** is how long departures stay close to it. A start of 14 August 2180 means the season was already open.
- **Earliest arrival** is the soonest anyone can be there, leaving within two years, with a total speed change up to 20 km/s. Few cargo ships can do it.
- Departures were tried every 10 days and flight times every 20, so dates are good to about two weeks.

| Route | Next cheap trip | Days | Speed change at start + end, km/s | Season for leaving | Earliest arrival | Days |
|---|---|---:|---:|---|---|---:|
| Earth → Ceres | 2181-05-21 → 2183-03-12 | 660 | 6.7 + 6.6 | 2181-04-21 to 2181-05-31 | 2181-05-21 → 2182-04-06 | 320 |
| Ceres → Earth | 2180-08-24 → 2181-12-17 | 480 | 5.3 + 6.8 | 2180-08-14 to 2180-11-12 | 2180-08-14 → 2181-10-08 | 420 |
| Mars → Ceres | 2181-12-07 → 2183-07-30 | 600 | 4.1 + 3.7 | 2181-09-28 to 2182-03-07 | 2181-03-12 → 2182-09-03 | 540 |
| Ceres → Mars | 2180-10-03 → 2183-02-10 | 860 | 3.9 + 4.1 | 2180-08-14 to 2181-03-02 | 2180-08-14 → 2182-08-04 | 720 |
| Earth → Mars | 2180-09-03 → 2181-08-09 | 340 | 3.9 + 2.6 | 2180-08-14 to 2180-10-03 | 2180-08-14 → 2181-01-01 | 140 |
| Mars → Earth | 2180-08-14 → 2181-05-01 | 260 | 3.6 + 3.3 | 2180-08-14 to 2180-08-14 | 2180-08-24 → 2180-12-22 | 120 |
| Ceres → Vesta | 2183-12-27 → 2186-11-01 | 1040 | 0.9 + 1.7 | 2183-05-01 to 2184-09-12 | 2180-08-14 → 2182-06-25 | 680 |
| Vesta → Ceres | 2184-03-06 → 2187-05-10 | 1160 | 1.0 + 1.6 | 2183-08-09 to 2184-10-22 | 2180-08-14 → 2182-01-16 | 520 |
| Ceres → Pallas | 2182-01-26 → 2185-05-10 | 1200 | 7.0 + 8.5 | 2181-12-07 to 2182-04-16 | 2180-08-14 → 2182-12-22 | 860 |
| Pallas → Ceres | 2180-09-03 → 2183-12-17 | 1200 | 11.8 + 2.4 | 2180-08-24 to 2181-01-21 | 2180-08-14 → 2182-02-25 | 560 |
| Ceres → Juno | 2191-09-16 → 2194-12-29 | 1200 | 4.4 + 5.4 | 2191-08-27 to 2192-01-14 | 2182-05-26 → 2185-09-07 | 1200 |
| Juno → Ceres | 2181-10-18 → 2184-03-16 | 880 | 5.5 + 8.5 | 2181-08-19 to 2182-02-05 | 2180-08-14 → 2182-04-26 | 620 |
| Ceres → Hygiea | 2187-09-27 → 2190-02-23 | 880 | 1.9 + 3.1 | 2185-05-30 to 2188-05-04 | 2180-08-14 → 2182-06-25 | 680 |
| Hygiea → Ceres | 2187-05-10 → 2190-01-14 | 980 | 2.5 + 2.0 | 2185-09-07 to 2188-03-25 | 2180-08-14 → 2183-09-08 | 1120 |
| Ceres → Psyche | 2188-01-05 → 2190-08-02 | 940 | 2.8 + 4.4 | 2187-11-26 to 2188-03-05 | 2180-08-14 → 2182-05-16 | 640 |
| Psyche → Ceres | 2188-06-23 → 2192-01-14 | 1300 | 6.7 + 3.7 | 2187-09-27 to 2188-10-21 | 2180-08-14 → 2182-04-26 | 620 |
| Ceres → Themis | 2192-08-01 → 2195-10-25 | 1180 | 5.0 + 2.6 | 2192-02-23 to 2192-08-01 | 2180-08-14 → 2183-04-21 | 980 |
| Themis → Ceres | 2180-08-14 → 2183-05-31 | 1020 | 3.2 + 5.0 | 2180-08-14 to 2182-03-17 | 2180-08-14 → 2182-04-26 | 620 |
| Ceres → Antiope | 2185-05-30 → 2189-05-29 | 1460 | 1.8 + 3.5 | 2185-05-20 to 2185-09-17 | 2180-08-24 → 2182-08-14 | 720 |
| Antiope → Ceres | 2191-08-07 → 2195-02-27 | 1300 | 2.9 + 1.2 | 2190-02-13 to 2192-02-23 | 2180-08-14 → 2182-08-04 | 720 |
| Ceres → Kleopatra | 2184-12-31 → 2186-08-23 | 600 | 6.3 + 1.6 | 2184-04-25 to 2185-03-31 | 2180-08-14 → 2181-03-02 | 200 |
| Kleopatra → Ceres | 2184-09-12 → 2187-03-01 | 900 | 5.3 + 1.5 | 2183-12-07 to 2185-02-19 | 2180-08-14 → 2181-03-22 | 220 |
| Ceres → Hungaria | 2182-05-16 → 2185-02-09 | 1000 | 8.2 + 3.2 | 2182-05-06 to 2182-05-16 | 2182-02-25 → 2184-06-14 | 840 |
| Hungaria → Ceres | 2184-11-01 → 2187-01-30 | 820 | 2.9 + 6.2 | 2184-05-25 to 2185-03-31 | 2182-03-07 → 2183-08-29 | 540 |
| Ceres → Alinda | 2187-06-09 → 2190-09-21 | 1200 | 3.1 + 5.3 | 2186-12-01 to 2187-10-07 | 2180-08-14 → 2181-09-18 | 400 |
| Alinda → Ceres | 2186-03-16 → 2189-05-19 | 1160 | 4.5 + 6.4 | 2185-12-26 to 2187-01-30 | 2181-10-28 → 2183-11-07 | 740 |
| Ceres → Jupiter | 2183-04-21 → 2187-07-29 | 1560 | 5.1 + 2.8 | 2182-08-14 to 2184-09-22 | 2181-02-10 → 2184-03-06 | 1120 |
| Jupiter → Ceres | 2190-07-23 → 2194-08-11 | 1480 | 2.6 + 3.0 | 2189-04-09 to 2190-08-02 | 2180-08-14 → 2184-10-12 | 1520 |
| Ceres → Patroclus | 2182-05-16 → 2187-07-09 | 1880 | 5.5 + 2.0 | 2181-12-17 to 2182-09-23 | 2180-08-14 → 2183-07-30 | 1080 |
| Patroclus → Ceres | 2180-08-14 → 2186-02-04 | 2000 | 3.9 + 4.8 | 2180-08-14 to 2181-05-11 | 2180-08-14 → 2184-01-26 | 1260 |
| Vesta → Themis | 2180-08-14 → 2182-05-16 | 640 | 2.3 + 2.1 | 2180-08-14 to 2181-01-01 | 2180-08-24 → 2181-01-31 | 160 |
| Themis → Vesta | 2180-08-14 → 2183-07-10 | 1060 | 2.4 + 2.5 | 2180-08-14 to 2180-10-03 | 2180-08-24 → 2181-01-31 | 160 |
| Earth → Vesta | 2181-01-11 → 2181-11-27 | 320 | 5.1 + 5.5 | 2180-12-12 to 2181-02-20 | 2181-01-11 → 2181-07-30 | 200 |
| Vesta → Earth | 2180-08-24 → 2181-07-10 | 320 | 4.4 + 8.1 | 2180-08-14 to 2180-09-23 | 2180-08-24 → 2181-05-31 | 280 |
| Earth → Psyche | 2180-09-13 → 2181-12-17 | 460 | 7.3 + 4.6 | 2180-08-14 to 2180-10-13 | 2180-09-13 → 2181-05-31 | 260 |
| Psyche → Earth | 2181-01-11 → 2182-07-25 | 560 | 5.3 + 7.9 | 2180-08-14 to 2181-03-22 | 2180-09-13 → 2182-05-06 | 600 |
| Mars → Psyche | 2180-08-14 → 2182-03-17 | 580 | 3.7 + 2.9 | 2180-08-14 to 2180-10-03 | 2180-08-14 → 2181-03-22 | 220 |
| Psyche → Mars | 2182-05-06 → 2184-06-04 | 760 | 2.9 + 3.7 | 2181-08-29 to 2182-10-23 | 2180-08-14 → 2181-03-02 | 200 |
| Earth → Themis | 2181-01-21 → 2182-06-05 | 500 | 7.4 + 4.7 | 2180-12-22 to 2181-03-12 | 2181-01-21 → 2181-10-28 | 280 |
| Themis → Earth | 2182-02-25 → 2184-01-06 | 680 | 4.8 + 7.3 | 2180-08-14 to 2185-07-19 | 2180-08-14 → 2181-06-30 | 320 |
| Themis → Mars | 2180-11-12 → 2182-07-25 | 620 | 4.2 + 3.1 | 2180-08-14 to 2181-03-02 | 2180-08-14 → 2181-12-27 | 500 |
| Mars → Themis | 2181-06-10 → 2183-11-27 | 900 | 5.1 + 2.4 | 2181-03-22 to 2181-08-19 | 2180-09-23 → 2182-02-05 | 500 |
| Mars → Vesta | 2181-11-17 → 2183-11-27 | 740 | 3.1 + 3.3 | 2181-08-19 to 2182-01-16 | 2180-08-14 → 2181-08-09 | 360 |
| Vesta → Mars | 2181-07-20 → 2183-01-11 | 540 | 2.8 + 3.8 | 2181-04-11 to 2181-10-08 | 2180-08-14 → 2181-11-17 | 460 |
| Mars → Hungaria | 2185-04-20 → 2186-09-22 | 520 | 10.1 + 1.6 | 2185-03-11 to 2185-05-20 | 2180-08-14 → 2181-08-29 | 380 |
| Hungaria → Mars | 2184-11-01 → 2186-06-24 | 600 | 8.8 + 1.9 | 2184-08-03 to 2186-03-26 | 2180-09-13 → 2181-07-10 | 300 |
| Earth → Hungaria | 2180-08-14 → 2182-02-25 | 560 | 5.7 + 9.0 | 2180-08-14 to 2180-09-03 | 2180-08-14 → 2182-01-16 | 520 |
| Earth → Alinda | 2180-12-22 → 2183-06-10 | 900 | 7.9 + 3.0 | 2180-12-02 to 2181-01-21 | 2180-12-22 → 2182-01-06 | 380 |
| Mars → Alinda | 2181-03-22 → 2183-07-30 | 860 | 5.9 + 1.8 | 2181-02-10 to 2181-05-21 | 2180-10-23 → 2181-07-10 | 260 |
| Earth → Jupiter | 2180-10-23 → 2184-04-05 | 1260 | 9.4 + 5.7 | 2180-09-13 to 2180-12-02 | 2180-10-13 → 2182-06-25 | 620 |
| Jupiter → Earth | 2180-08-24 → 2183-08-09 | 1080 | 5.6 + 9.4 | 2180-08-14 to 2184-08-03 | 2180-08-24 → 2182-06-15 | 660 |
| Mars → Hygiea | 2182-12-02 → 2184-05-25 | 540 | 3.5 + 3.9 | 2182-09-23 to 2183-02-10 | 2180-08-14 → 2182-07-15 | 700 |
| Hygiea → Mars | 2182-01-06 → 2183-10-28 | 660 | 2.9 + 4.3 | 2181-06-30 to 2182-09-03 | 2180-08-24 → 2183-03-22 | 940 |
| Hygiea → Psyche | 2183-05-31 → 2186-04-25 | 1060 | 2.3 + 2.4 | 2182-12-22 to 2184-01-06 | 2180-08-14 → 2182-02-05 | 540 |
| Earth → Juno | 2181-01-01 → 2183-12-17 | 1080 | 7.9 + 8.3 | 2180-12-12 to 2181-01-11 | 2180-11-22 → 2181-08-29 | 280 |
| Earth → Antiope | 2180-09-13 → 2182-10-13 | 760 | 8.0 + 4.7 | 2180-08-14 to 2180-10-23 | 2180-09-23 → 2181-10-08 | 380 |
| Earth → Patroclus | 2180-10-13 → 2186-09-12 | 2160 | 9.6 + 8.0 | 2180-09-23 to 2180-11-02 | 2181-09-18 → 2185-12-26 | 1560 |
| Earth → Pallas | 2181-03-02 → 2183-04-01 | 760 | 7.5 + 8.5 | 2181-01-21 to 2181-04-01 | 2181-04-01 → 2183-01-01 | 640 |
| Pallas → Themis | 2180-08-14 → 2183-09-08 | 1120 | 1.0 + 9.1 | 2180-08-14 to 2181-09-08 | 2180-08-14 → 2181-12-07 | 480 |

Cheap seasons between Ceres and Earth come round every 1.28 years, Mars 3.18, Jupiter 7.5, Vesta 17.2, Hygiea 26.9 and Themis 27.2. For Psyche it is 56 to 59 years depending on whose orbit figures are used, and for Pallas effectively never. Earth and Mars line up every 2.14 years. These are averages: real departures shift by months because the orbits are neither round nor flat.

**No Earth–Mars ship stops at Ceres on the way.** The direct trip is about 259 days in the ideal case. By way of Ceres it is 472 + 574 = 1,046 days, before waiting for either departure.

### The odd rocks

- **Alinda** opens inbound at 2.55 AU. It is nearest the Sun, at 1.14 AU, on about 16 April 2181, and passes 0.22 AU from Mars on about 25 July 2181. It is farthest, at 3.89 AU, in April 2183 and near again in April 2185.
- **Pallas** crosses the plane of the planets in March 2183, January 2185, November 2187 and September 2189. The gaps are unequal, and a crossing is not a meeting with any port.
- **Kleopatra** is nearest the Sun, at 2.10 AU, in December 2181. **Juno** opens at 2.10 AU and is farthest, at 3.36, in mid-2182.

## What ships can carry (proposed)

An electric ship's push is limited by its power: at 65 percent efficiency and a 30 km/s exhaust, 1 megawatt gives about 43 newtons. The old drafts put 120,000 tonnes behind 50 megawatts, which cannot make the trip. These can:

| Ship | Cargo | Ship itself | Power | 3 km/s | 6 km/s | 10 km/s |
|---|---:|---:|---:|---|---|---|
| Family ship | 2,000 t | 4,500 t | 40 MW | 684 t of propellant, 137 days of thrust | 1,439 t, 288 days | 2,571 t, 515 days |
| Bulk freighter | 25,000 t | 6,000 t | 200 MW | 3,260 t, 131 days | 6,863 t, 275 days | 12,264 t, 491 days |
| Great freighter | 50,000 t | 10,000 t | 400 MW | 6,310 t, 126 days | 13,284 t, 266 days | 23,737 t, 475 days |
| *Haiyan* | 60,000 t | 140,000 t | 36 MW | 21,034 t, 4,682 days | – | – |

- **Slow thrust costs more speed than the coasting table shows.** Matching orbits by spiral takes roughly 3.0 km/s between Ceres and Vesta, 4.8 to Psyche, 4.9 to Themis, 6.8 to Hygiea, 8.1 to Mars, 13.6 to Earth, 14.0 to Hungaria and 17.4 to Pallas, before any wait for the two bodies to line up. A freighter buys a chemical push at the start, a tug, or more time.
- **Fast ships** carry people, mail and drugs. They need fusion drives. In the voyages package one leaves Earth on 16 May 2181 and reaches Ceres on 12 December, 210 days later.
- ***Haiyan* is not going anywhere.** Even empty it needs nine years of thrust for 3 km/s. It is sold, repaired or taken apart where it is.

### Radiation aboard a family ship

A round refuge of 6 metres' radius with 3 metres of water around it sleeps about 60 and weighs about 2,150 tonnes. That is most of a family ship's fixed weight, and it still lets through roughly 100 millisieverts a year for someone who never leaves it ([Globus and Strout](https://space.nss.org/wp-content/uploads/Orbital-Space-Settlement-Radiation-Shielding-Globus.pdf), water in open space at the quiet part of the Sun's cycle). The settlement limit used in these documents is 20. NASA's career limit of 600 would be reached in under six years.

So adults rotate, the dose is printed on every contract, and children grow up in port. That is a real price of the life, and it is what ties family ships to a home port.

## Compared with the voyages package

`part-voyages` calculates the same orbits separately.

- **Positions agree.** On opening day the usual difference is 0.0001 to 0.001 AU, and the worst is Antiope at 0.0017. Twenty years on, the worst is Themis at 0.0035 AU, about 1.7 seconds of light.
- **Distances and delays from Ceres are the same.**
- **Its paths are sound.** I stepped 43 of them forward independently and the worst missed its target by less than a kilometre.
- **Its freighter speed changes are higher than mine**, because it counts slow thrust and I count coasting. Both put Vesta to Themis at arrival in May 2182, for 4.2 and 4.4 km/s.
- **It refuses Earth to Ceres for its freighter from Earth itself** and allows it from the L1 port, leaving from September 2180 and arriving as early as December 2181. My coasting table gives April 2182 as the earliest arrival under 20 km/s.
- **It lacks** Kleopatra, Hungaria, Patroclus and Alinda. They need adding before those places are playable.

## Not settled

- Real orbits this far ahead rest on today's measurements. JPL's figures for small asteroids in 2180 are predictions, and I did not work out their error.
- The low-thrust figures are a standard estimate, not flown paths. The voyages package should replace them when it handles each ship above.
- Which small claims are near Ceres on opening day.
