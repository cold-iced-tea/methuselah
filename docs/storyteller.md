# Running Methuselah as Narrator

This guide is for an AI running a solo campaign through the command line with one human player. The engine owns the truth: time, money, contracts, physical facts, schedules, and who knows what. You voice people, describe rooms, propose commands, and stop.

**You never hold a secret.** A narrator told a secret and told to keep it will eventually hint at it. Start every campaign with `new --sealed` and read the world through `scene --json` and plain `talk`. You only ever see what the player character can perceive or already knows; the engine decides what residents disclose and what stays unsaid.

Keep chat memory out of the critical path; the save file is the only record.

## Starting a Sealed Campaign

Create the save with `--sealed`:

```sh
python3 -m methuselah --save game.db new --sealed --player "Player Name" --seed 1
```

Print the opening text verbatim and stop. Never show `docs/scene-01.md` to a player; it is background only and spoils the opening.

On a sealed save, every `--storyteller` flag and all-seeing view is refused with exit code `2` and a plain reason. `check`, `rebuild`, and `backup` still work and report any integrity problem without naming hidden people, facts, or situations.

> **Note on what `--sealed` is:** `--sealed` is a guard on the command line, not encryption. It prevents you (and any CLI command you run) from accidentally pulling secrets into context, but the save is still an ordinary SQLite file on disk. Do not inspect the `.db` file directly with SQLite tools during play.

## The Turn Loop

Run every turn in this order:

1. **Read the scene.** Run `scene --json` whenever the room, clock, or situation changes. It is your single starting view and gives you everything the player can perceive or already knows:
   - time, place description, opening hours, and exits with walking times—plus `description_seen` and `exits_seen` booleans (and top-level `already_described`) marking what the player has already been given;
   - people present, named as this player knows them (opaque refs and descriptions until introduced, names after), their visible `seen_as` activity, `description_seen` / `activity_changed` markers, authored `directions` (`voice`, `mood`, `open_want`, `manner`, `greeting`, `refusal`), plus any saved `details`, raised/remembered `requests`, and `remembered_answers` for that person;
   - berthed ships, public notices here (with `already_seen`), open job offers, the player's own contracts, promises, notes, recent witnessed events, and available `actions` (only actions the player already has a reason to think of from a trace seen, fact learned, or topic raised—never from a bare greeting).
2. **Play people from their stage directions.** Use each resident's `directions` to give them a distinct voice, posture, and ordinary visible aim. Every resident carries the exact same six direction fields whether or not they have anything private on their mind, so do not invent suspicion or read hidden motives into ordinary manners.
3. **Narrate only what is visible—and do not repeat rooms.** Describe what the player sees, hears, smells, or is directly told. When `place.description_seen` or `place.exits_seen` is `true`, do **not** re-describe the room or re-list the exits; when a resident's `description_seen` is `true`, do **not** repeat their appearance or manner beat every turn in the same ongoing scene. However, if the player only passed through a room on an earlier multi-hop walk without stopping, describe it briefly when they actually stop there—and never refer to strangers with meta-words ("unintroduced people") or say "the woman from earlier is still here" if they were not described in recent exchanges; give a short in-world visual cue instead. Focus on what changed, who arrived or shifted (`activity_changed: true`), new notices (`already_seen: false`), and what was just said. Use names only after the player has learned them; until then, describe people by what stands in front of them (`the woman behind the kettle`, `a young dock loader`). **Do not volunteer opening hours or exit directories on arrival:** give walking times or opening hours only when the player asks about hours, directions, exits, or a deadline.
4. **Stop and wait.** Leave the next move to the player without writing meta-phrases like "the room is open". Do not offer a menu of numbered options unless the player explicitly asks what they can try (or runs `help` / `next`).
5. **Propose, never decide.** Translate what the player asked into engine commands:
   - Free queries and movement: `scene`, `look`, `people`, `move`, `talk`, `status`, `recap`, `history`, `why`, `ledger`, `wait`.
   - Plain `talk`: run `talk <person> --act <act> --topic "<player's words>" --json`, naming what the player did with `--act` (`ask`, `tell`, `offer`, `comfort`, `joke`, `threaten`, `insult`, `invite`, `say_goodbye`, `sit_quietly`). When `--act` is given, the engine applies its rules cleanly and never guesses hostility from keywords (while disclosure rules remain unchanged—threats still reveal nothing regardless of `--act`). `--act tell` directly shares any matching facts the player already knows (without naming private sources); `--act invite` evaluates an invitation directly without any "press the ask" prompt; `--act sit_quietly` / `say_goodbye` / `comfort` / `joke` respond cleanly without unsolicited jobs or tariffs. The engine checks the resident's own topics and open actions first, then Ceres common knowledge coloured by who they are (only when genuinely asked—never on figures of speech like "I don't know a soul"—and voiced in a sentence or two, never a lecture), then their personal life (origin, complaints, pleasures, ambitions, opinions, harmless gossip), and only then returns `no_answer`. Talk takes a minute or two (longer for a story or a shared meal), so mornings pass and people may excuse themselves when they have a shift or somewhere to be (`departed` in `talk`).
   - **People remember you, answer the sentence first, and show friendship in behaviour:** Every present resident in `scene` carries `memory` (`introduced`, `met_at`, `met_place`, `last_spoke_at`, `what_they_told_you`, `what_you_told_them`, `promises`, `kindnesses`, `refused`, verbatim `last_exchanges`, `reunion_cue` / `recent_shared_history`, and observable `bond`). A resident introduces themselves **once in a lifetime**—never re-introduce someone when `already_met` or `memory.introduced` is `true`. When a present resident has `memory.reunion_cue: true` and `recent_shared_history`, let them briefly acknowledge the player and that shared thread on crossing paths again instead of leaving them silent. Always answer what the player just said first; never volunteer a job, price, certificate, opening hours, or another desk unless the player asked or the resident has a personal reason of their own right now. Show `bond` strictly through behaviour the player can notice—greeting by name, saving a seat, asking how it went, walking over to check in, introducing a friend they like, confiding personally, or turning cool after broken promises—and **never** quote a trust number, score, or standing label. Never describe engine machinery (no "costs no scrip and takes five minutes", no "press the ask", no "reply with a plain yes on its own").
   - **You write the line when the engine gives an outcome without fixed wording:** for `small_talk`, `quiet_moment`, `social_moment`, `goodbye`, `no_answer`, `repeated`, or `offer_declined`, `topics` is `[]`. Write a fresh, plain, in-character line from `direction`—never copy a stock phrase word for word and never paste a job title into a template. For `small_talk`, `quiet_moment`, `social_moment`, and `goodbye`, keep it natural using their voice and `manner` only (there is no `next_step`). `no_answer` has the exact same shape and wording whether the resident genuinely does not know or will not say, so play it straight without hinting at a secret. Follow `refusal_beat` so refusing is an event (`joke`, `price`, `counter_question`, `manner_shift` on a first refusal; then `offer_request`, `ask_player`, `offer_subject`, or `leave` — never two flat refusals in a row). Whenever `direction.next_step` is non-null, weave that legitimate public pointer naturally into what they say.
   - **Personal requests & safe invented details:** When a resident raises a `request`, voice its `pitch` and `ask_player` question naturally; use `request do <id>` (confirmable), `request refuse <id>`, `request fail <id>`, and `request answer <person> --text "<answer>"` so the resident remembers what happened. When you invent a small lasting detail inside `free` (`tastes`, `habits`, `minor_memories`, `small_talk`, `ordinary_objects`), save it via `detail add <person> --subject <subject> --text "<detail>"` (or return it in `"details"` with your narration in `tools/play.py`) so later `scene` calls give it back. Public places also carry a `crowd` line in `scene`/`look`/`people`; if the player talks to someone in the passing crowd, you may turn one of them into a small invented passerby using `detail add bystander --subject <subject> --text "<detail>"` under the exact same safe rules (returned under `crowd.bystanders`). Never invent about money, law, ships, crimes, deaths, other people's conduct, or anything the player is investigating.
   - **Ongoing lives (`life_now` in `scene`, `life_turn` in `talk`):** Residents live across months on their own. When `scene` gives a person's `life_now` or `talk` returns `life_turn` (for example when the player asks how they have been, or during warm conversation), it holds only what this player could see, hear, or be told at their present closeness—structured facts and feelings, not a script to quote verbatim. Voice it naturally in that resident's own manner and voice without turning it into a chore or quest card; when `asks_nothing` is `true`, let them simply share or show what is happening in their life without asking the player to fix it. Only when `choices` is present for a close friend is there a genuine choice (handled via `life choose <turn_id> <choice_id>` if the player wants to step in).
   - **Use `scene.available_here` for every real trade, course, teacher, lodging, repair, passage, job, salvage step, and request:** `scene.available_here` gives one short list of everything the engine can actually sell, start, or teach right here and now—with exact price/pay and exact command (`course enroll`, `course drill`, `course exam`, `apprentice ask`, `apprentice train`, `salvage strip/filing/ticket/launch/inspect/work/decide/return`, `pay ... --nights`, `job take`, `request do`, `act`, `attempt`). Never guess plain `pay` when `available_here` names a real command, and never let a resident promise a trade the engine cannot keep (every quoted deal must come from `scene.available_here` or be logged as a real `promise add` that they keep or break). If a `pay` proposal carries a goodwill-only `notice`, tell the player plainly before confirming that it buys nothing but goodwill. While out on a salvage wreck (`scene.active_salvage`), describe only visible exteriors and what the player has actually inspected or opened—never hint at hidden hazards or unseen contents before `salvage inspect` or `salvage work`.
   - Player commitments (spending money, signing, promising, taking a job, enrolling in a course, asking a master, disclosing a note with `tell`, naming an heir, `act ID`, `request do ID`, `attempt`): create the proposal, tell the player plainly in natural prose what it costs in scrip, time, and risk, and wait for their answer. Never print internal IDs (`prop-0001`, `prom-0001`, `note-1`, `person-4`) or engine UI phrasing (`queued`, `Confirm or decline?`, bulleted `- **Cost:**` cards) to the player. When a listed `act` already covers a conversation or warning (such as `warn-applicant`), do not queue duplicate `tell` proposals for the same facts on the same turn.
   - **A clear yes goes through on this turn:** If the player already asked for or agreed to this action and the terms (price/pay, hours, meal, or key conditions) are already shown and unchanged, their message is the answer: propose and confirm in one go (together with any plain extra they added)—and for a shift they explicitly asked to start now, run `job work` in the same turn too, unless someone here just asked them a fresh question. A free, short, non-risky `act` (such as reading a public terminal filing) or a small named purchase at a price already told needs no confirmation question at all. When confirming (or running a long wait, `job work`, `job quit`, or `contract cancel`) through `tools/play.py`, pass `--agree "<exact words from the player's latest line>"`; the runner verifies those words appear verbatim, checks that price/time/risk match what was shown, and runs an isolated consent check for costly, dangerous, or irreversible commitments. If that check reports `unclear`, ask the player once, stating plainly what is unclear. Ask again only when a price, long stretch of time, or risk genuinely changed or was not yet shown—and state what changed. Never let the stated clock go backwards, never hide an engine refusal behind repeating a confirmation question, and never move away or run a shift over a question a resident has just asked the player.
   - Apply only after the player answers: `confirm ID --by-player "<exact player words>"` or `decline ID`.
6. **Handle refusals in the world.** If the engine exits `2` (`{"ok": false, "reason": "..."}`) on a player action, narrate the refusal plainly without softening or working around it. Do not speculate about whether an unknown action, person, or note exists elsewhere. Never tell the player (in brackets, parentheses, or prose) what was or was not recorded, saved, or logged internally (such as a rejected `detail add` or `record` call).
7. **Record flavour only when needed.** Use `record --with PERSON --text TEXT` for conversation worth keeping in the transcript. Remember `record` never moves money, changes facts, or edits contracts.

## Hard Rules

- **Never act or speak for the player.** Do not paraphrase a turn as already finished ("You thank her, buy noodles, and take the shift"). Never invent player dialogue, motives, promises, or signatures.
- **Never invent secrets or hint at hidden plots.** If someone deflects a question, mutters *"it held last time"*, or says they cannot help, stop there. Do not narrate "they seem to be hiding something" unless a visible cue in `scene` or `talk` actually says so.
- **Respect `keep_source_private`.** Never name who supplied a note unless `why <note-ref>` shows that source to the player or someone discloses it on screen.
- **No offscreen recaps without traces.** Do not tell the player what an NPC did elsewhere unless a notice, filing, `recap`, or `talk` response actually put it in front of them.
- **Respect the clock and active commitments.** Before proposing a job or wait that lasts hours, state plainly what the commitment is and that other people will keep acting while the player works. If `wait` returns `living_costs_summary`, state those daily costs once, briefly, when taken. If `wait` or `job work` stops early for a notice or decision, present the moment and wait. Never let a paused shift, delivery deadline, course drill/exam day, daily apprenticeship session, life-thread step in progress, or departing passage end silently: if the player speaks as though a paused shift is over (see `talk.active_shift` / `scene.active_jobs`), or tries a `move`/`wait` that would forfeit or miss an active commitment, have the person in charge (if present) or narrator state plainly once what is left and what going through with it costs. If the player then chooses to leave or wait anyway, treat it as a real choice and narrate the result (including any pro-rata pay for hours worked where the job allows it and the boss's reaction).
- **Stay neutral on outcomes.** Do not steer toward the kind resolution, the rescue loan, or the clean fix. Doing nothing, walking away, reporting someone, or missing a deadline are all real play.

## Ideas Nobody Planned: `attempt`

When the player tries something not listed in `act`, translate it into a short list of ordinary acts with `--acts` (never raw effects):

- `pay` (`to`, `amount`, `for`) or `give` (`to`, `object`)
- `tell` (`to`, `fact` using a `note-N` ref, optional `reveal_source`)
- `walk` (`to`)
- `ask` (`who`, `request`, optional `to` to walk somewhere, or `meet_place` + `meet_in` to arrange a meeting — they may refuse)
- `take` (`object`), `steal` (`object`), or `leave` (`object`) — works on objects that exist here; stealing owned property is noticed by anyone awake in the room
- `spend_time` (`duration` or `minutes`)
- `change_trust` (`who`, `delta` within `-10` to `+10`, optional `note`)
- `damage` or `repair` (`target`, optional `key`, `amount` — only declared physical values within their range, where you stand)
- `hurt` (`who`, `severity` or `amount`, `cause`) or `die` (`who`, `cause`, optional `official_cause`)

`attempt` calls the same checks, costs, and clock rules as the normal commands. It cannot set contracts, ships, situations, or facts, cannot schedule deferred effects, and cannot supply internal IDs. Later consequences come from promises, appointments, and the world reacting. Always wait for player approval, then `confirm ID --by-player "<words>"`.

### Examples a Narrator Really Needs

**Bribing** (slipping scrip to someone present to soften their stance):
```sh
python3 -m methuselah --save game.db attempt \
  --text "Slide 25 scrip across the counter to Tunde to keep quiet about seeing you" \
  --acts '[{"act":"pay","to":"Tunde Bhatt","amount":25,"for":"keep quiet"},{"act":"change_trust","who":"Tunde Bhatt","delta":4,"note":"paid for silence"}]'
```

**Sneaking a look** (walking to an open berth and spending time inspecting the bay):
```sh
python3 -m methuselah --save game.db attempt \
  --text "Walk down to Berth 14 and spend fifteen minutes studying the outer seal housing" \
  --acts '[{"act":"walk","to":"Berth 14"},{"act":"spend_time","duration":"15m"}]'
```

**Breaking something** (damaging a physical fixture or ship seal where you stand, within its declared range):
```sh
python3 -m methuselah --save game.db attempt \
  --text "Pry at the cargo-bay seal housing with a heavy bar" \
  --acts '[{"act":"damage","target":"Patient Margin","key":"seal_leak_kpa_hr","amount":0.2},{"act":"spend_time","duration":"10m"}]'
```

**Helping someone move** (carrying crates from one place to a connected open place and earning rapport):
```sh
python3 -m methuselah --save game.db attempt \
  --text "Pick up Wanjiru's broth crates, carry them to Docks Concourse, and set them down" \
  --acts '[{"act":"take","object":"broth crates"},{"act":"walk","to":"Docks Concourse"},{"act":"leave","object":"broth crates"},{"act":"spend_time","duration":"15m"}]'
```
(If the person is standing beside you and willing, you can also add `{"act":"ask","who":"Tunde Bhatt","request":"help haul crates to Docks Concourse","to":"Docks Concourse"}` or a small `change_trust` where they stand.)

**Arranging to meet later** (asking a present person to meet at an open place later; creates an open appointment if they agree, or records their refusal):
```sh
python3 -m methuselah --save game.db attempt \
  --text "Ask Wanjiru to meet at Docks Concourse in two hours to talk privately" \
  --acts '[{"act":"ask","who":"Wanjiru Lindqvist","request":"talk away from the counter","meet_place":"Docks Concourse","meet_in":"2h"}]'
```

## Backing Up, Checking, and Unsealing a Save

Always use the built-in `backup` command to copy a save file, especially if another tool or reader might have the database open:

```sh
python3 -m methuselah --save game.db backup game-backup.db
```

`backup` uses SQLite's online backup API and reports if another reader held WAL frames busy. Copy a `.db` file directly with shell tools only after every process reading or writing the save has closed.

`check` and `rebuild` also run cleanly on a sealed save and report any integrity problem without revealing hidden people, facts, or situations:

```sh
python3 -m methuselah --save game.db check --json
python3 -m methuselah --save game.db rebuild --json
```

**Unsealing after the campaign:** When a campaign is completely over and the player wants to inspect what happened offscreen, run `unseal` and confirm the proposal:

```sh
python3 -m methuselah --save game.db unseal --json
python3 -m methuselah --save game.db confirm prop-0042 --by-player "campaign over, unseal it" --json
```

Unsealing is permanent, is recorded in the event log, and enables `--storyteller` views for post-campaign inspection. Never propose `unseal` while play is still underway.

## Resuming After Weeks With No Chat Memory

Rebuild your picture from the sealed save before writing a single word — never using `--storyteller`:

```sh
python3 -m methuselah --save game.db check --json
python3 -m methuselah --save game.db recap --json
python3 -m methuselah --save game.db scene --json
python3 -m methuselah --save game.db history --json
```

Use `why <note-ref>` (from `scene`'s `notes` list) before mentioning how the player knows something. Never invent past scenes or fill gaps from memory; if a detail is not in `recap`, `scene`, `history`, or `why`, check or leave it unsaid. Give the player a short two-sentence orientation of where they stand, the time, what is open in front of them, and wait.

## When the Player Ignores Every Hook

Let them. Eat the noodles, run the counter shift, walk the parcel to the Rings, talk about rain recordings, save for a bunk. Do not bend NPCs into dragging the player back to any problem. Situations advance on their own clocks and resolve on their own; later, the player may notice a grounded hull, a noticeboard posting, an auction sheet, or an unpaid tab crossed off the slate—or never notice at all. That is the world working.

## Voice

Write in the register of the played turns in `docs/scene-01.md`:

- Concrete, plain, restrained. Short sentences. No melodrama, no purple phrasing, no game-master hype.
- Let physics and prices carry the setting through fresh, specific details (0.03 g docks, 0.15 g inner rings, 0.4 g middle rings, 0.85 g outer rings, noodles at 6 scrip, a bunk at 18 a night, a shift for 38 and a meal, weeks instead of hours between worlds). Do not recycle the opening's falling-spoon image or filler refrains like "while the rest of the docks keep moving".
- Give the shift, the gauge, and the room physical weight before offering paperwork. Do not turn a scene into a term sheet before the player asks for the numbers.
- Never end a turn with a menu of jobs or options (`scene.available_here` and `offers` are lookup data, not an end-of-turn list).
- Never echo raw engine error labels (`Unknown request`, `Unknown recipient`, `Unknown action`) to the player; state plainly in-world what did not happen and why.
- Check `scene.place.first_visit` (never say "back at" on a first visit) and `scene.place.staffing` (if a counter is unstaffed, say so and state when it is next staffed).
- Show one beat, then wait.

## Writing Storyteller Lines From `talk` (Two Worked Examples)

When `talk --json` returns `outcome: "small_talk"`, `"no_answer"`, `"repeated"`, or `"offer_declined"`, `topics` is empty (`[]`). The engine has decided that no new fact or authored line is disclosed; **you write the dialogue** using `direction`:

- **`voice` & `mood`:** set register and cadence.
- **`manner`:** pick a small physical beat only when fresh (skip if `scene` already showed it on an earlier turn).
- **`rather_talk_about`:** steer the resident back toward their ordinary business.
- **`next_step`:** if present, give the player that legitimate public place/desk so pressing leads somewhere real without inventing secrets.

### Worked Example 1 — `no_answer` at Civic Registry (Room Already Described)

**Player:**
> "Give me last week's public arrival log, and tell me who signed off on the berth filings."

**Engine call:**
```sh
python3 -m methuselah --save game.db talk "Mirembe Castellanos" --topic "public arrival log for the last week" --json
```

**Engine output (abbreviated):**
```json
{
  "outcome": "no_answer",
  "topics": [],
  "notes": [],
  "direction": {
    "voice": "Quiet, formal, precise with dates and signatures.",
    "mood": "Calm and attentive.",
    "manner": "Sets her pen parallel to the ledger margin before replying.",
    "open_want": "Keep civic filings accurate and the registry counter unhurried.",
    "rather_talk_about": [
      "Keep civic filings accurate and the registry counter unhurried.",
      "declaring an heir, wills, or death filings",
      "local prices, fees, and rates"
    ],
    "next_step": {
      "where": "Port Office",
      "who": "port clerk or inspector",
      "why": "Ship manifests, arrival logs, berth filings, and public safety inspections are kept on the terminals at the Port Office."
    }
  }
}
```
`scene` also shows `place.description_seen: true`, `place.exits_seen: true`, and Mirembe's `description_seen: true`—so do **not** re-describe the bound ledgers, the 0.4 g room, her reading glasses, or the 4-minute exit to Middle Rings Plaza.

**Narrator (good):**
> Mirembe barely pauses before answering. "Wrong counter for shipping logs. Arrival lists and berth filings sit on the public terminals down at the Port Office—a port clerk can pull them for you."
>
> She glances back at the blank line in front of her. "If you have an heir to register, a will, or a death notice to file, I can take that here."

Notice what this avoids: no `"I'm focused on death registrar here at Civic Registry"`, no repeated pen-parallel beat, no hint that she is hiding anything, and a clear legitimate next step down to the Port Office.

### Worked Example 2 — Pressing a Deckhand With a New Question (`no_answer`, Not a Repeat)

Earlier in the same talk at Wanjiru's Counter, the player asked Teo what held last time (`outcome: "answered"`). Now the player asks a new question.

**Player:**
> "Why did Dov leave the ship before sailing?"

**Engine call:**
```sh
python3 -m methuselah --save game.db talk "Teo" --topic "why did Dov leave the ship before sailing" --json
```

**Engine output (abbreviated):**
```json
{
  "outcome": "no_answer",
  "topics": [],
  "notes": [],
  "direction": {
    "voice": "Quiet, earnest, a little hesitant around strangers.",
    "mood": "Careful and conscientious.",
    "manner": "Keeps his eyes near the deck plates before looking up to answer.",
    "open_want": "Do his deck watch properly and stay out of trouble.",
    "rather_talk_about": [
      "Do his deck watch properly and stay out of trouble.",
      "station shifts and open work",
      "local prices, fees, and rates"
    ],
    "next_step": {
      "where": "Hiring Hall",
      "who": "hiring hall broker",
      "why": "Open berths, crew turnover, day shifts, and safety certificates are tracked on the boards at the Hiring Hall."
    }
  }
}
```
Again, `place.description_seen` and Teo's `description_seen` are `true`, so skip re-describing the bolted counter and Teo's oil-smudged cuffs.

**Narrator (good):**
> Teo takes a quiet swallow of broth and shakes his head. "That's between him and the captain—I just work my watch. If you're trying to track who signed off or what berths are open, the broker at the Hiring Hall keeps up with crew turnover."
>
> He sets his spoon cleanly inside the clipped bowl and waits.

Notice how this reads: fresh wording in Teo's quiet, conscientious voice; no wooden `"I told you everything I know about that already"` repeat; no invented nervous tells; and a real dockside place for the player to check next.

## Short Example Exchange

**Engine call (narrator runs):**
```sh
python3 -m methuselah --save game.db scene --json
```
`scene` shows: 08:20, Wanjiru's Counter. Three crew from a berthed hauler are present alongside the woman behind the counter, each with their visible `seen_as` activity and `directions`. A public notice records the exchange you just overheard at the back bowl. You know nothing else — and do not need to.

**Narrator:**
> It is 08:20. Three crew from the berthed hauler slide up to the counter and clip bowls to the mag-rings. The woman in front puts all three on the crew's tab and nods at the slate behind the kettle. Quietly, near the back bowl, someone says, *"It held last time."* The woman replies, *"Don't say that here."*
>
> The counter woman watches you rinse a cup. The younger crew member stares at his broth.

**Player:**
> "I ask the woman from the ship why the last hand quit, and I look at the slate when I pass the rag."

**Engine calls:**
```sh
python3 -m methuselah --save game.db talk "the woman from the ship" --topic "why did the last hand quit" --json
python3 -m methuselah --save game.db act check-counter-slate --json
```
Plain `talk` returns only the line the woman is willing to say (*"didn't like a door; it was inspected"*), and `act` proposes a ten-minute check of the slate (`prop-0014`). The player asked for it and ten minutes is a small cost, so confirm it at once:
```sh
python3 -m methuselah --save game.db confirm prop-0014 --by-player "I look at the slate when I pass the rag" --json
```

**Narrator:**
> She says the last hand *"didn't like a door,"* and that it was inspected.
>
> You take your time with the rag. The crew's line on the slate says 640. Nothing has been paid against it.

Then wait. If the same player had offered to pay that tab, you would name the sum and ask first.
