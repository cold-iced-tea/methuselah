# The companies as characters

Index for the 28 company profiles (23 specialists including post-2060s split **East Gate**, plus 5 generalists) derived from [companies.md](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies.md), [history.md](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/history.md), [makers.md](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/makers.md), and [earth-start.json](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/data/makers/earth-start.json).

No engine code was touched. Machine-readable profiles and private AI play briefs live in [company-characters.json](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/data/makers/company-characters.json).

## Secrecy contract (how this plugs into the makers engine)

Each company's JSON object separates public/dossier fields from `private_brief` (`"visibility": "owner_agent_only"`). An engine running [makers.md](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/makers.md) **must**:
1. Pass `private_brief` (including `conflicting_goals`, `hard_rules`, `tender_heuristics`, and `do_not_share`) **only** to the agent playing that company.
2. Strip `private_brief` completely before rendering public news, rival views, buyer screens, or cross-agent prompts.
3. Let rules — not the agent's prose — settle tender wins, test-house failures, cash, debt, strikes, and buyouts.

## The 28 firms

| Product / Role | Firm | HQ | Status (`companies.md`) | Pilot |
|---|---|---|---|---|
| Engines | [Halloran-Reyes](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/halloran-reyes.md) | Houston & Monterrey | Decided by Kash | Yes |
| Engines | [Merritt Aerospace](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/merritt-aerospace.md) | Merritt Island, FL | Proposed | — |
| Hulls, doors, pipe | [Liaodong Heavy](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/liaodong-heavy.md) ("Ninth") | Dalian | Liked by Kash | Yes |
| Hulls, doors, pipe | [Singing River](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/singing-river.md) | Pascagoula, MS | Proposed | — |
| Chips | [Salt River](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/salt-river.md) | Phoenix (one plant) | Decided by Kash | — |
| Chips | [Elbe Electronics](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/elbe-electronics.md) | Dresden | Proposed | — |
| Robot joints | [Kitamura Motion](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/kitamura-motion.md) | Kitakyushu | Decided by Kash (name clash!) | — |
| Robot joints | [Suame](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/suame.md) | Kumasi, Ghana | Proposed | — |
| Reactor fuel | [General Fuel](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/general-fuel.md) | Saskatchewan | Proposed | — |
| Reactor fuel | [Steppe Resources](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/steppe-resources.md) | Kazakhstan | Proposed | — |
| Air scrubbers | [Leadville](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/leadville.md) | Leadville, CO | Proposed | — |
| Air scrubbers | [Groton Marine](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/groton-marine.md) | Groton, CT | Proposed | — |
| Pumps | [Vishwakarma Works](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/vishwakarma-works.md) | Coimbatore | Decided by Kash | Yes |
| Pumps (2060s split) | [East Gate](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/east-gate.md) | Coimbatore | Split firm (proposed details) | — |
| Cranes, clamps | [Kipevu](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/kipevu.md) | Mombasa | Liked by Kash | — |
| Cranes, clamps | [Yeongdo](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/yeongdo.md) | Busan | Proposed | — |
| Diggers | [Copper Cliff](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/copper-cliff.md) | Sudbury, ON | Decided by Kash | — |
| Diggers | [Carajás](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/carajas.md) | Pará, Brazil | Proposed | — |
| Bearings | [Töss](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/toss.md) | Winterthur | Decided by Kash | — |
| Bearings | [Portage Industrial](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/portage-industrial.md) | Akron, OH | Proposed | — |
| Seals | [Novotny](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/novotny.md) | Ostrava | Proposed | — |
| Seals | [Deshpande Group](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/deshpande-group.md) | Pune | Proposed | — |
| Adapters | [Maumee Supply](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/maumee-supply.md) | Toledo (2 people) | Proposed (model decided) | Yes |
| Generalist | [Bhagirath Industries](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/bhagirath-industries.md) | Mumbai / Jamshedpur | Liked by Kash | — |
| Generalist | [Pearl River Holdings](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/pearl-river-holdings.md) | Guangzhou | Proposed | — |
| Generalist | [Great Lakes General](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/great-lakes-general.md) | Chicago & Toronto | Proposed | — |
| Generalist | [Alster](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/alster.md) | Hamburg | Proposed | — |
| Generalist | [Volta Group](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/volta-group.md) | Accra / Tema | Proposed | — |

## Stress test

See [stress-test-bad-year.md](file:///home/ozymandias/orca/workspaces/methuselah/part-cast/docs/companies/stress-test-bad-year.md) — eight very different companies answering the exact same bad year (losing an anchor order to a cheaper, worse rival, plus a strike), with a blunt honesty check on whether the briefs actually produce distinct behavior.

## What still looks wrong & decisions only Kash can make

1. **Name clash on `Kitamura Motion`:** *Kitamura Machinery* is a real Japanese CNC maker (`docs/companies.md` flags this). Kash needs to pick a replacement surname or accept the risk. Every other name also needs a full clash search before anything is public.
2. **Executive names & personal arcs are 2030 fiction (`assumed`):** If history runs from 2030 to 2180, executives turn over every ~25–35 years (longer once longevity treatments take hold). The briefs deliberately anchor *institutional* habits, labor fault lines, and secrets that survive the founder — the engine will need successor generation.
3. **One missing link — pharma/longevity firms:** `docs/economy.md` and `docs/history.md` emphasize that America makes the long-life drug at huge prices and Europe makes basic medicines, yet `docs/companies.md` lists no pharmaceutical maker. Worth deciding whether to add two before expanding past the pilot.
4. **Proposed names awaiting Kash's nod:** 18 of the 28 firms carry proposed names/details from `docs/companies.md` (especially `General Fuel`, `Leadville`, `Novotny`, `Maumee Supply`, `Suame`, `East Gate`, and four of the five generalists).
5. **Pre-2030 `earth-start.json` wage caveats:** Kenya's manufacturing earnings (`131 USD/month`) are 2019 ILO figures, China's (`833`) and Korea's (`3,394`) and Japan's (`2,687`) and Kazakhstan's (`760`) are 2021–2022 figures, and Germany's wage is `49.5 EUR/hour` labor cost rather than monthly earnings — fine for direction, flagged honestly in each file.
