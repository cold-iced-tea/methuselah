# Who really calls at Ceres

A count of the port's customers from the bottom up. Everything is **(proposed)** unless marked **(Kash)**. Almost every count here is a guess, and the guesses are marked G. The sums are in `tools/port_ledger.py`; change a guess there and everything below moves.

Money is in **yard shifts** of 275 scrip, the station prototype's port-yard pay, unless a line says town shifts (130 scrip). The two pay figures are not yet reconciled.

## The answers

1. **Water and fuel.** Ceres can honestly sell ships about **0.33 million tonnes a year at the low end, 0.88 in the middle and 2.4 at the high end**. The prototype sells 45. About a fifth of the middle figure is split into fuel.
2. **Can 1.5 million people live on it?** Not in the middle case. The port, the workshop and the city's other sales bring in about 4.6 billion scrip a year. Paying for imports takes about 7.2 billion (G: 15% of all pay). That carries about 960,000 people. Low carries 380,000 and high about 2 million.
3. **Water's share of outside income is about 1%.** With berths, repairs and lodging it is 4 to 6%.
4. **Kash's decisions hold.** Old families cannot live off water sold to ships. They live off the city's own water bill **(Kash, 2026-12-25)**. See the end.

## The ships

| Class (middle case) | Ships | Crew each | People | Owned by | Engine | Calls a year | Why they come |
|---|---:|---:|---:|---|---|---:|---|
| Mars freighters | 23 | 20 G | 460 | Leasing companies, Mars traders | Electric, 200 MW | 5.7 (18 every 3.18 years) | The trade in [ledger.md](ledger.md) |
| Earth freighters | 6 G | 20 G | 120 | American and European lines | Electric, with a tug's push | 1.6 | 40,000 t a year of drugs, chips and machines G |
| Passenger ships | 144 G | 25 G | 3,600 | American, Indian and African lines | Electric, about 100 MW G | 38 | 15,000 arrivals a year G, 400 to a ship |
| Fast ships | 24 G | 30 G | 720 | American firms, great houses | Fusion, burning hydrogen | 12 | People in a hurry, mail, drugs |
| Large family ships | 150 | 60 | 9,000, already counted | The families aboard | Electric, 40 MW | 225 G | Small freight, tows, refits |
| Outer-system ships | 10 G | 25 G | 250 | Employers at Callisto, sleepers' trusts | Electric | 2 | Stores, relief crews |
| Roads boats, like *Good Measure* | 100 G | 8 | 800 | Families, crews, a few lenders | Steam, 2 MW | 6,000 jobs | Repair and serve ships that are waiting |
| **New people for the census** | | | **5,950** | | | | |

About **284 large ships call in a year, fewer than one a day**. The prototype has 63 a day, eighty times as many. At 20 days a stay they fill about 16 berths, not 243.

- Passenger and Earth freighter numbers are calls a year times 3.84 years, three Earth seasons, for a round trip.
- About 27,000 passengers are under way at any time. They sit inside the ledger's unlisted 60,000.
- Vesta's ice needs 48 loads once in 17 years. Those hulls are chartered, and are not a standing fleet.
- Port tugs and lighters have local crews who already live on Ceres.

**A Roads boat is not a customer in its own right.** It lives off the ship it repairs. Yard's own model (`part-yard` at 9ad12e6) finds that an old refitted boat breaks even at about 58 jobs a year on the near anchorage, a new one never does, and nobody profits on the far one. At 58 jobs, 6,000 a year feed about 100 boats; the low case feeds 34 and the high one 400. Even 6,000 is 21 jobs, large and small, for every big ship that calls, which is generous. If each ship gives only five, the Roads feed about 25 boats. The prototype's 2,712 prospectors would need 157,000 jobs. Mining nearby rocks will not feed them: claims (`part-claims` at 0ce7a2c) puts hauling ore to Ceres at about 1,126 scrip a tonne, seventy times the price of water.

## What they buy

Tonnes of water a year, or its equivalent.

| Buyer | Low | Middle | High | The sum |
|---|---:|---:|---:|---|
| Mars freighters, own burn | 26,000 | 52,000 | 62,400 | (425,484 t cargo + 18 × 6,000 t ship) × (e^(8.1/30) − 1) ÷ 3.18. Low: half filled elsewhere |
| Mars orbit depot | 0 | 10,500 | 10,500 | Lost if Mars lifts its own |
| Vesta's store | 34,900 | 69,800 | 69,800 | 1.2 million t ÷ 17.2 years. Low: Themis wins half |
| Vesta tankers, own burn | 4,500 | 9,100 | 9,100 | 3 km/s |
| Earth freighters | 5,000 | 10,100 | 20,200 | 13.6 km/s on 11,000 t, going home light |
| Passenger ships | 68,800 | 129,000 | 286,800 | 13.6 km/s on 6,000 t; 20, 38 and 63 calls |
| Fast ships | 15,800 | 47,500 | 95,000 | 443 t of hydrogen a call, 8.94 t of water for each |
| Large family ships | 13,700 | 34,200 | 82,000 | 10, 25 and 40% of the year under thrust; half to three quarters bought here |
| Outer-system ships | 3,000 | 6,000 | 12,000 | 3,000 t each G |
| Roads boats | 84,000 | 367,200 | 1,407,600 | 2,000, 6,000 and 23,000 trips. Middle trip 61 t |
| Lighters lifting all this and the cargo | 71,500 | 144,200 | 346,600 | 15% of what they move, burned as fuel |
| **Total** | **327,000** | **880,000** | **2,402,000** | |

- **The Roads boats decide the answer**, and are the biggest guess. If all 23,000 trips went the full 400,000 km out they alone would drink 3.9 million t. That is a ceiling, not a forecast.
- **Fuel** is 87,000, 192,000 and 442,000 t of the total. Splitting it takes about 65, 140 and 330 megawatts. The prototype sets aside power for 20 million.
- **To reach 20 million tonnes** electric ships would need 439 gigawatts of engines firing all year. Keep it as a stress test, not a starting account.

## What they pay

A bill for one call, without water:

| Class | Port's bill G | Crew ashore, one shift a head a day G |
|---|---:|---:|
| Freighter | 3,381 | 120 |
| Passenger or fast ship | 2,401 | 150 |
| Large family ship | 1,241 | 360 |
| Outer-system ship | 4,615 | 300 |
| Roads boat, a job | 49 | – |

The bills come from the older port check: berth, repair hours, parts, storage and cargo handling. Water is the small line. Filling a passenger ship costs 55,000 scrip, a third of one percent of the fares it carries.

**Money from outside, million scrip a year**

| | Low | Middle | High |
|---|---:|---:|---:|
| Water and fuel, at 16 and 145 a tonne | 16 | 39 | 95 |
| Berths, repairs, cargo, stores, lodging | 97 | 164 | 284 |
| Machines to Mars: 31,080 t at 20, 40 or 80 scrip a kilo | 622 | 1,243 | 2,486 |
| Plastics, fertilizer and alloys to Mars | 111 | 222 | 333 |
| Machines to Vesta and the small places G | 100 | 400 | 800 |
| New hulls: 4, 12 or 24 a year at 70 million G | 280 | 840 | 1,680 |
| Overhauls: 1, 2 or 4% of the value of about 370 hulls | 259 | 518 | 1,036 |
| Ceres's shares in ships G | 50 | 200 | 500 |
| Credit, insurance, courts, designs G | 300 | 1,000 | 2,500 |
| **Total** | **1,835** | **4,626** | **9,715** |
| Needed for imports, at 8, 15 or 25% of pay | 3,839 | 7,198 | 11,997 |

Pay is the prototype's: 816,800 jobs, 250 shifts, 235 scrip, about 48 billion a year. The prototype balances because a placeholder workshop sells 42.5 billion a year to nobody in particular. Even there, water and fuel were 3.3 billion, about 7%.

**What Ceres would have to do.** The middle case is 2.6 billion short. It closes if the city makes so much for itself that imports fall to about 10% of pay. Or it can sell more:

- ships: build 24 hulls a year and win most of the Belt's overhauls (adds about 1.4 billion);
- machines worth 80 scrip a kilo where it now sells at 40 (1.2 billion);
- credit, insurance, arbitration and design for the whole Belt (up to 1.5 billion).

Two of the three would do it. Clinics and schooling for the small places would help and are not counted. **Ceres is a workshop and a bank with a port attached (proposed; Kash has not answered this).** That fits Kash's workshop decision and the Venice it is modelled on.

## What this does to Kash's decisions

**The old families own all the water on Ceres, and the city's water bill, about 100 scrip a tonne, is how they collect their income (Kash, 2026-12-25).** It is a mild grievance, and nobody is hurting for water **(Kash)**. The sums show why it must be the city. If ships were the only customers, a founding share would earn half a town shift a year. But the city itself is the big customer. The prototype's households lose 3.65 million tonnes a year, so ships take only 19% of the water sold.

Ships still pay 16, and the basic ration stays free (both proposed).

| City price, scrip a tonne | A share earns, town shifts a year | A resident pays, town shifts a year | Shares that make a year's pay |
|---:|---:|---:|---:|
| 16 | 2.3 | 0.3 | 103 |
| 50 | 18 | 0.9 | 13 |
| **100** | **42** | **1.9** | **6** |
| 200 | 88 | 3.7 | 3 |

(G: water costs 12 scrip a tonne to make, and all the margin is paid out.) One share is then two months' pay a year. Six are a living, before staff and custom. How the shares are spread, and why some families are going broke, is in [old-money.md](old-money.md). It only works if homes lose water as the prototype says, 2% of 333 litres a day. On this ledger's essential use alone, 75,000 t a year, it does not, and the shares would have to be paid from rents or port dues.

**New money, new families and cadet branches of old ones are in the port (Kash): holds**, if "the port" means yards, overhauls, cargo, credit and insurance. Berths and repairs alone would support about 34,000 people. Some old families work the port too. Most do not, because of their own idea of proper work **(Kash)**.

**America's first call on water (Kash): holds, and it is about order, not tonnes.** Ships bound for Earth draw about 187,000 t a year, a fifth of all sales to ships, and cost about 3 million scrip at the plain water price. But they load in one season. Squeezed into 90 days, with lighter fuel, that is about 2,650 t a day, more than the plant's average sales of 2,400. In those weeks first call decides who sails and who misses the window. That is worth fighting over in 2181. An American owner can use the right by refuelling here. No water has to go to Earth.

**Water built it (Kash agreed): holds.** Water is a small business that everything else stands on. Without a cheap full tank the ships would not wait here, and without waiting ships there are no yards, lodgings or lenders.

**Themis: a real threat, for a different reason.** All 300 megawatts could make at most about 400,000 t of fuel a year, twice what Ceres sells in the middle case. A small port really can take the fuel trade. It cannot take the workshop.

## Weakest guesses, worst first

1. How many jobs the Roads really offer. This sets the boats, their crews and two fifths of the water. Yard's boat also burns 18 to 27 t a job on chemical engines, where *Good Measure* boils off 42 to 75.
2. Credit, insurance and design income. I found no way to count it from below.
3. The value of a kilo of machinery, and how much the city must import.
4. 15,000 arrivals a year, which sets the passenger fleet.
5. Whether the Belt can order 12 hulls a year. The ships above, replaced every 30 years, need about 12. Every one would have to be built on Ceres.
6. Each electric ship is assumed to use plain water. If engines need hydrogen, each tonne burned takes about nine tonnes of water, and the port must sell or dump the oxygen.

The next test is one continuous run through a Mars season and a Vesta refill, with every draw given a ship, owner, engine, destination and price.
