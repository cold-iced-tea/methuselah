# The companies as characters

Index for the 28 company profiles (23 specialists including **East Gate**, which begins at its 2060 founding, plus 5 generalists) derived from [companies.md](../companies.md), [history.md](../history.md), [makers.md](../makers.md), and [earth-start.json](../../data/makers/earth-start.json).

No engine code was touched. Machine-readable profiles and private AI play briefs live in [company-characters.json](../../data/makers/company-characters.json).

## Secrecy and timeline contract (how this plugs into the makers engine)

Each company's JSON object separates three visibility tiers:
1. **Public fields** (`origins_summary`, `proud_of`, `bad_at`, `worker_treatment`, `hates_to_do`, `how_it_decides`, `rivals`, `hardware_look`, `mechanic_quotes`): safe to show **in or after `valid_for_year`** (`2030` for 27 firms; `2060` for `east-gate`).
2. **`private_brief`** (`"visibility": "owner_agent_only"`, tagged with `valid_for_year`): send **only** to the agent playing that company. Strip `private_brief` completely before rendering public news, rival views, buyer screens, or cross-agent prompts. Cultural habits live in `lines_it_hates_to_cross` (with cost and breaking pressure); only physics and law belong in `physical_or_legal_limits`.
3. **`later_history`** (`"visibility": "history_engine_only_never_send_to_player"`): canon context about post-2030 (or post-2060) history. Never send it to a player or company agent of `valid_for_year`.

Let rules — not the agent's prose — settle tender wins, test-house failures, cash, debt, strikes, and buyouts.

## Request for the makers engine: labor-shock types

A generic "factory strike" does not fit every company. In the simulation, a work stoppage must hit **where a company's labor really is**:
- **Micro-shops** (e.g., two-person [Maumee Supply](maumee-supply.md)): key-person illness, burnout refusal, or an upstream freight/heat-treat stoppage — not a picket line outside a factory gate.
- **Lights-out / highly automated firms** (e.g., [Kitamura Motion](kitamura-motion.md)): burnout, slowdown, or resignation of a handful of irreplaceable senior artisans (*shokunin*), not hundreds of assembly-line workers.
- **Two-tier and subcontracted yards** (e.g., [Liaodong Heavy](liaodong-heavy.md), [Yeongdo](yeongdo.md), [Alster](alster.md)): slowdowns, work-to-rule, or brokered/migrant contractor stoppages leaving core salaried staff at their desks.

## The 28 firms

| Product / Role | Firm | HQ | Valid from | Status (`companies.md`) | Pilot |
|---|---|---|---|---|---|
| Engines | [Halloran-Reyes](halloran-reyes.md) | Houston & Monterrey | 2030 | Decided by Kash | Yes |
| Engines | [Merritt Aerospace](merritt-aerospace.md) | Merritt Island, FL | 2030 | Proposed | — |
| Hulls, doors, pipe | [Liaodong Heavy](liaodong-heavy.md) ("Ninth") | Dalian | 2030 | Liked by Kash | Yes |
| Hulls, doors, pipe | [Singing River](singing-river.md) | Pascagoula, MS | 2030 | Proposed | — |
| Chips | [Salt River](salt-river.md) | Phoenix (one plant) | 2030 | Decided by Kash | — |
| Chips | [Elbe Electronics](elbe-electronics.md) | Dresden | 2030 | Proposed | — |
| Robot joints | [Kitamura Motion](kitamura-motion.md) | Kitakyushu | 2030 | Decided by Kash (name clash!) | — |
| Robot joints | [Suame](suame.md) | Kumasi, Ghana | 2030 | Proposed | — |
| Reactor fuel | [General Fuel](general-fuel.md) | Saskatchewan | 2030 | Proposed | — |
| Reactor fuel | [Steppe Resources](steppe-resources.md) | Kazakhstan | 2030 | Proposed | — |
| Air scrubbers | [Leadville](leadville.md) | Leadville, CO | 2030 | Proposed | — |
| Air scrubbers | [Groton Marine](groton-marine.md) | Groton, CT | 2030 | Proposed | — |
| Pumps | [Vishwakarma Works](vishwakarma-works.md) | Coimbatore | 2030 | Decided by Kash | Yes |
| Pumps (split firm) | [East Gate](east-gate.md) | Coimbatore | 2060 | Split firm (proposed details) | — |
| Cranes, clamps | [Kipevu](kipevu.md) | Mombasa | 2030 | Liked by Kash | — |
| Cranes, clamps | [Yeongdo](yeongdo.md) | Busan | 2030 | Proposed | — |
| Diggers | [Copper Cliff](copper-cliff.md) | Sudbury, ON | 2030 | Decided by Kash | — |
| Diggers | [Carajás](carajas.md) | Pará, Brazil | 2030 | Proposed | — |
| Bearings | [Töss](toss.md) | Winterthur | 2030 | Decided by Kash | — |
| Bearings | [Portage Industrial](portage-industrial.md) | Akron, OH | 2030 | Proposed | — |
| Seals | [Novotny](novotny.md) | Ostrava | 2030 | Proposed | — |
| Seals | [Deshpande Group](deshpande-group.md) | Pune | 2030 | Proposed | — |
| Adapters | [Maumee Supply](maumee-supply.md) | Toledo (2 people) | 2030 | Proposed (model decided) | Yes |
| Generalist | [Bhagirath Industries](bhagirath-industries.md) | Mumbai / Jamshedpur | 2030 | Liked by Kash | — |
| Generalist | [Pearl River Holdings](pearl-river-holdings.md) | Guangzhou | 2030 | Proposed | — |
| Generalist | [Great Lakes General](great-lakes-general.md) | Chicago & Toronto | 2030 | Proposed | — |
| Generalist | [Alster](alster.md) | Hamburg | 2030 | Proposed | — |
| Generalist | [Volta Group](volta-group.md) | Accra / Tema | 2030 | Proposed | — |

## Stress test & validation

- [stress-test-bad-year.md](stress-test-bad-year.md) — author walkthrough of the same bad year across eight briefs (intent check, not independent proof; real proof comes from separate agents in the pilot).
- Automated check: `python3 -m unittest tests.unit.test_company_characters` verifies no future years in `private_brief`, no `do_not_share` wording leaking into public fields, and no broken or absolute links inside `docs/companies/`.

## What still looks wrong & decisions only Kash can make

1. **Name clash on `Kitamura Motion`:** *Kitamura Machinery* is a real Japanese CNC maker (`docs/companies.md` flags this). Kash needs to pick a replacement surname or accept the risk. Every other name also needs a full clash search before anything is public.
2. **Executive names & personal arcs are founding-year fiction (`assumed`):** If history runs from 2030 to 2180, executives turn over every ~25–35 years (longer once longevity treatments take hold). The engine will need successor generation; institutional habits and labor fault lines are designed to outlast founders.
3. **One missing link — pharma/longevity firms:** [economy.md](../economy.md) and [history.md](../history.md) emphasize that America makes the long-life drug at huge prices and Europe makes basic medicines, yet [companies.md](../companies.md) lists no pharmaceutical maker.
4. **Proposed names awaiting Kash's nod:** 18 of the 28 firms carry proposed names/details from [companies.md](../companies.md).
5. **Pre-2030 `earth-start.json` wage caveats:** Kenya's manufacturing earnings (`131 USD/month`) are 2019 ILO figures; China's (`833`), Korea's (`3,394`), Japan's (`2,687`), and Kazakhstan's (`760`) are 2021–2022 figures; Germany's wage is `49.5 EUR/hour` labor cost rather than monthly earnings.
