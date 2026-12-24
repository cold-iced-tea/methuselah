# Resident Life Threads (12 Multi-Step Favours & Arcs)

This document designs twelve 3-to-5-step personal arcs growing directly out of
each resident's `life` file. Each starts from a modest Step-1 favour inside
`content/people/<id>.json` (`requests[]`, paying 0–6 scrip net with
`trust_delta` carrying the real weight). **Seventeen of the 29 residents carry
`requests: []`** so most people want nothing from a stranger.

## Engine Gaps (Cannot Run Natively in `methuselah/details_and_requests.py` Yet)

Per the playcheck brief, **no unimplemented JSON fields were written into
`content/people/*.json`**. To run Steps 2–5 natively without stuffing open life
arcs into hidden `content/situations/` (which `tests/unit/test_casting.py` caps
at 3 and `tests/unit/test_sealed_narrator.py` treats as secret IDs), the engine
needs:

1. **Per-request conditions (`when` / `trust_min` / `after_days`)**: currently
   `is_request_active_now` checks only `when_active` (`days`, `from`, `to`,
   `place`).
2. **Thread chaining & mutual exclusion (`requires_request`, `blocks_request`,
   `on_refused`, `on_failed`)**: needed so Step 1 unlocks Step 2, refusal or
   failure routes to a different follow-up, and Ishaan's and Adaeze's
   conflicting requests lock each other out.
3. **Unspoken / noticeable requests (`spoken: false`)**: so a request like
   Jorgen's loose book spine or Emeka's sparking bay four can be noticed in
   `scene` without being pitched aloud.
4. **Non-money rewards & visible world effects**: granting objects,
   introductions, public notices (`emit_trace`), cross-person `adjust_trust`,
   or skill references on request completion.
5. **Answer-based branching**: `person_player_answers` stores replies to
   `ask_player`, but nothing yet reads them to branch follow-up steps.

Until those land, Step 1 runs live via `details_and_requests.py`, and early
trust-gated follow-up lines (`trust_at_least >= 15`) are live on `ishaan-okafor`,
`adaeze-rao`, `jorgen-maki`, and `leocadia-nwosu` in `content/people/*.json`.

---

## Summary Table of All 12 Threads

| # | Anchor | Thread | Conflict? | Span | Steps (Done / Refused / Failed) | Visible World Outcome |
|---|---|---|---|---|---|---|
| 1 | `ishaan-okafor` | Dry-Filter Choir vs. Night Shift | **Conflicts with #2 (`adaeze-rao`)** | Wed–Thu, ~2 weeks | 4 steps: (1) loft echo clap test (`0` scrip, 20m) → (2) carry clap notes to committee *or* propose wool half-baffle → (3) hang baffle with Petra's scrap *or* lock Thursday choir out → (4) Thursday rehearsal plays (echoing or muffled). Refusal: Ishaan tests solo and resents the crater crew; Fail: fan drowns test, delayed a week. | Inner Rings loft notice flips to *Echo night open*, *Quiet hours*, or *Half-baffle Thursday*; Adaeze/Ishaan trust diverges. |
| 2 | `adaeze-rao` | Crater Crew Quiet Hours | **Conflicts with #1 (`ishaan-okafor`)** | Wed–Thu, ~2 weeks | 4 steps: (1) count night-shift door tags (`0` scrip, 20m) → (2) hand tally to Meera/Kofi's board *or* compromise with Ishaan's baffle → (3) post noon-to-eight quiet placard → (4) crew sleeps or shifts protest. Refusal: her night lead files a harsher complaint; Fail: tags flipped, wait until next Wednesday. | Annex hallway placard changes; night-shift crew mood & Ishaan's loft rehearsal shift publicly. |
| 3 | `wanjiru-lindqvist` | The Thursday Kettle | Independent | ~3 weeks | 4 steps: (1) dock chili (`3`→`6` scrip, 20m) → (2) taste-test two cheaper algae blends during off-shift → (3) cover one busy Thursday kettle hour → (4) recipe note pinned behind rail. Refusal: mild broth week, neutral; Fail: paprika blunder becomes a counter joke for a fortnight. | Counter broth tastes sharper on Thursdays; Wanjiru names your stool openly to regulars. |
| 4 | `emeka-sorensen` | Yellow Bot on Bay Four | Independent | ~2 weeks | 4 steps: (1) clear sparking contacts (`0`→`4` scrip, 20m) → (2) notice bay four freezes on a whistled low C → (3) swap acoustic relay from Petra's scrap bin → (4) bay four runs quiet green on evenings. Refusal: Emeka pulls a midnight double shift; Fail: smeared pin trips fuse next morning. | Deck 1 charger row hums green; Emeka's evening backlog visibly clears. |
| 5 | `jorgen-maki` | The Deck 3 Swap Shelf | Independent | ~3 weeks | 3 steps: (1) swap a paperback (`2`→`4` scrip, 25m) → (2) chase the missing ending page through the plaza stall → (3) bolt a two-shelf book box beside the Deck 3 tea rail. Refusal: Jorgen rereads his glossary; Fail: transit brochure teased on Deck 3. | Physical swap-book box hangs beside Deck 3's tea rail; residents leave notes inside. |
| 6 | `petra-solis` | The Second Welding Cradle | Independent | ~4 weeks | 5 steps: (1) marking chalk (`2`→`6` scrip, 20m) → (2) check used argon gauge price across the concourse → (3) introduce a steady junior hand (Tunde/Noor) *or* a fast talker → (4) clear half a bay bench → (5) second cradle opens. Refusal: Petra stays one-cradle; Fail: kids' chalk melts, she sends you back with soapstone jokes. | Second welding cradle opens in Repair Yard; chosen apprentice stands there on weekday afternoons. |
| 7 | `leocadia-nwosu` | The Second Steep | Independent | ~3 weeks | 4 steps: (1) ginger tea (`2`→`3` scrip, 15m) → (2) carry her clean sample ledger to the plaza tea stall → (3) return with the stall's yes or polite no → (4) weekly bookkeeping seat opens at the corner table. Refusal: she stretches alone, slower start; Fail: mint tea blunder still warms her up slightly less. | Leocadia sits at a small ledger table on Middle Rings Plaza on Tuesdays with free ginger refills. |
| 8 | `sunniva-achebe` | Free Bone-Scan Afternoon | Independent | ~3 weeks | 4 steps: (1) cotton headbands (`2`→`4` scrip, 20m) → (2) carry ward usage tally to Kofi's outer-rings drop-box → (3) help stack chairs for two quiet hours → (4) monthly free inner-deck scan card posted. Refusal: clinic uses gauze; Fail: rubber bands hurt, retry next weekday. | Public clinic notice posts a monthly free inner-deck bone-scan afternoon. |
| 9 | `mariam-abebe` | Cardamom and Tuition | Independent | ~2 weeks | 3 steps: (1) green cardamom (`3`→`6` scrip, 20m) → (2) weigh her brother's Mars textbook pouch before cutoff → (3) confirm the Salt Ledger mail stamp with Helena. Refusal: plain water week; Fail: cinnamon blunder becomes crew banter. | Mariam pins a paid Mars term receipt beside her tea tin; Noor hears the story. |
| 10 | `amara-ndiaye` | The Mouth-Organ Stall | Independent | ~2 weeks | 3 steps: (1) watch her Lift B crate (`0`→`4` scrip, 15m) → (2) carry a bent-reed parcel to Deck 1 locker → (3) sit ten minutes at Saturday's three-chord shaft recital. Refusal: she hauls solo; Fail: empty crate drifts, light ribbing. | Shaft B lift plays a repaired four-chord tune on Saturdays; Amara shares courier lift shortcuts. |
| 11 | `tunde-bhatt` | Twenty-Two Pallets and a Cert | Independent | ~3 weeks | 4 steps: (1) hold his mag-boot heel (`0`→`2` scrip, 10m) → (2) spot him timing the Wednesday concourse race vs. Amara → (3) encourage his rushed leap *or* urge him to save for Chidi's 280 cert → (4) he buys drill gloves or keeps eyeing the ramp. Refusal: asks Amara; Fail: strip curls, laughs it off. | Tunde's concourse gear shows either trainer drill gloves or a taped-up old strap. |
| 12 | `chidi-okonkwo` | The Hiring Hall Kettle | Independent | ~2 weeks | 3 steps: (1) sort route slips (`0`→`5` scrip, 20m) → (2) grab chipped gasket prices from Repair Yard → (3) pick bulk black tea vs. ginger-spiced stock. Refusal: broker sorts solo; Fail: two day shifts misfiled, good chuckle. | Hiring Hall afternoon urn visibly changes smell and stops tasting like boiled washers. |

---

## Three Threads Written Out as Played

### Thread 1 & 2 (Conflicting): Dry-Filter Choir vs. Crater Crew Quiet Hours (`ishaan-okafor` / `adaeze-rao`)
- **Day 2 (Wed, 10:15, Air Plant Annex):** Ishaan tilts his left ear off the duct wall. *"The Thursday choir wants to keep the dry-filter loft echo alive, and half the night shift wants foam panels slapped over the grates. Listen from the far railing while I clap once."* No scrip offered — twenty minutes of your morning.
  - **Path A (help Ishaan):** The clap rings four full seconds and drifts straight down the shaft toward deck 4. Next Thursday, the loft committee meets; if you carry Ishaan's note straight through, **Choir Night stays echoing** — and Adaeze refuses your next request at the tram gate, posting a sharp glare over her clipboard.
  - **Path B (side with Adaeze):** Walk to the Occator Tram Gate on Thursday morning. Adaeze asks for a plain door-tag count — eleven night-shift tags hanging outside thin walls. Backing her posts a **Noon-to-Eight Quiet Placard** on the annex corridor. Ishaan's headphones stay on around you for a week.
  - **Path C (compromise, lower reward to both):** After seeing *both* numbers, ask Petra for scrap acoustic wool and suggest a half-baffle over grate three. Neither side gets exactly what they wanted — the choir loses two seconds of echo, the crew still hears a soft hum — and both give you a wry half-nod whenever you pass.
  - **Refusal / Failure:** Say no, and Ishaan props a broom on the rail himself; come during an intake surge and the fan swallows the clap, kicking the whole question forward to next Wednesday.

### Thread 7: The Second Steep (`leocadia-nwosu`)
- **Day 3 (Thu, 14:10, Middle Rings Plaza):** Leocadia sits beneath the warm strip lamp rubbing her knee. *"Two scrip at the stall gets ginger tea; I'll give you 3 back and save you the corner seat."* (Net: **1 scrip** and a warm seat.)
- **Day 6 (Sun, 15:00):** Trust now open, she hands over two neatly folded sample sheets in crisp black ink. *"The middle tea stall keeps a wet sugar ledger nobody can read. Ask if they'd trade one free refill a week for clean columns — don't push if they laugh."*
- **Branch:**
  - *Stall agrees:* Return Monday. On **Tuesday afternoon (Day 13)**, Leocadia is no longer empty-handed on the bench — she sits behind a small folded ledger box at the stall's corner table, pouring hot ginger tea for regulars who finally call her by name.
  - *Stall refuses / you mess up the pitch:* She folds the sample sheets back without bitterness. *"Honest answer's worth more than a polite delay."* A week later she asks if you know anyone down at the Hiring Hall who hates arithmetic.
  - *Fail Step 1 (wrong tea):* She sips the lukewarm mint politely and still thanks you — unlocking the ledger ask one week later instead of three days.

### Thread 4: The Yellow Bot on Bay Four (`emeka-sorensen`)
- **Day 4 (Fri, 19:20, Old Company Decks, Deck 1):** Bay four spits tiny blue sparks against the metal rail. *"Give me twenty minutes holding the alcohol pads while I scrub the back pins — 4 scrip and a warm word."*
- **Day 8 (Tue, 19:00):** Cleaning the contacts uncovered the quirk — whenever someone whistles a low C near the door, bay four slams its dead-man brake. Emeka grins tiredly: *"Acoustic relay's shot. If you check Petra's scrap bin before she melts it, grab any brass spring clip."*
- **Branch:**
  - *Bring the clip & tune it:* Bay four stops stuttering and runs quiet green for the entire evening shift. Deck 1 notices — Amara mentions the bot stopped barking at her satchel, and Emeka's evening queue drops by half.
  - *Leave it alone (refuse Step 2):* Two weeks later bay four is taped shut with yellow caution cloth; Emeka pulls an extra midnight shift and greets you briskly instead of smiling.
  - *Fail Step 1 (smeared pin):* Fuse pops the next morning; Emeka laughs darkly and asks you back with dry cloths two evenings later.
