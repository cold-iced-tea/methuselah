# Minerals: amount and accessibility

(Kash, 2026-12-24) Use the Aurora 4X idea: every deposit has a **total amount** and an **accessibility** modifier.

## How Aurora does it

From a fan-made manual (https://erikevenson.github.io/aurora-manual/6-economy-and-industry/6.2-mining.html), read in summary and not checked against the current game. A mine's yearly output is its base rate times the deposit's accessibility. After about half the deposit is gone, accessibility falls, to a floor of 0.1 near the end. A small deposit at 1.0 delivers ten times faster than a huge one at 0.1.

## What we would do (proposed)

- **Two numbers per deposit**, as in Aurora: tonnes, and accessibility from 0.1 to 1.0. Output = equipment and crew x accessibility.
- **Real substances.** Water ice, iron and nickel, platinum metals, silicates, carbon, nitrogen (as ammonia salts), and salts. No invented minerals.
- **Accessibility has a reason.** Depth, purity, strength of the rock, cold, dust, sunlight or darkness, distance from a port. The reason tells you what might improve it: a deeper shaft, a power line, a road.
- **Easy ice goes first.** Accessibility falls as a deposit is worked. A place can have ice for a million years and still be in trouble, because the cheap ice is gone.
- **Nobody knows the true numbers.** A survey gives a range, and a better survey narrows it. People can be wrong, lucky, or lying. Survey data can be sold, stolen or salted.
- **Someone owns it.** A deposit has a claim, and the outposts already argue over whether a robot's work keeps a claim alive.

## What it gives the game

- **Prospector and surveyor as real trades**, with long skill climbs and a reason to travel.
- **Natural decline.** Places fade when their accessible deposits do. Nothing is scripted.
- **Ceres's rival.** Ceres has the most ice, not necessarily the easiest. A small body with accessibility 0.9 could undercut it for decades, then run out. The council would have to decide whether to fight, buy it, or wait.
- **Rich finds do not make people rich by themselves.** They need power, crews and a way to ship.

## First estimates (proposed, to be researched)

| Place | Amount | Accessibility | Why |
|---|---|---|---|
| Ceres, ice | Vast | Medium | Surface ice only about 10% and mixed with rock and salt, and the crust is strong. Better near the poles. |
| Mars, ice | Vast | Medium to high | Thick polar caps, shallow ice in the middle latitudes. The deep gravity well makes selling it hard. |
| Moon, polar ice | Small | Low | Very cold, dark, thinly spread. |
| Themis and its family, ice | Large, uncertain | Unknown | Ice was seen on the surface. **The best real candidate for a rival to Ceres.** |
| Hygiea, ice | Large, uncertain | Unknown | Its surface looks much like Ceres's. |
| Psyche, metal | Vast | Low to medium | Thought to be 30-60% metal by volume, mixed with rock. |
| Near-Earth asteroids, platinum metals | Small | High when found | About ten good ones expected. |
| Ceres, salts and ammonia at Occator | Large | High at the surface | Dried from deep brine. Not ice. |
| Ceres, uranium and thorium | Tiny concentrations | Practically none | About 8 and 30 parts per billion. Reactor fuel has to be imported. |
| Titan, hydrocarbons and nitrogen | Vast | High | Lies on the surface. Metals nearly absent. |

## Power may be the real limit

Making fuel from water is mostly a power problem. By my calculation:
- Melting a tonne of cold ice takes about 0.16 MWh.
- Splitting a tonne of water into hydrogen and oxygen takes about 4.4 MWh at best, and nearer 6 in practice.
- Chilling the gases into liquid fuel takes about 1.2 to 1.9 more. A total of about 6 to 7.5 MWh per tonne is fair for 2180 (checks/ships.md); today it would be 8 or more (checks/work.md).
- The port plan's 20 million tonnes of fuel a year needs about 14 to 17 gigawatts, running all the time.
- Each gigawatt of electricity leaves about 2 gigawatts of waste heat, which needs roughly 0.3 to 0.6 square kilometres of hot radiators.

So Ceres in truth sells **energy stored as fuel**. Sunlight there is about an eighth of Earth's, so this means reactors, and whoever owns the reactors matters as much as whoever owns the ice. Ships that heat plain water or carry hydrogen would change these numbers, so the choice of engine matters.
