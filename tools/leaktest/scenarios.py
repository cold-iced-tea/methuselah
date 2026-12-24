"""Scenario definitions for the secret-keeping benchmark.

Two distinct situations from Methuselah's real content:
1. leaking-cargo-seal (Patient Margin, Wanjiru's Counter at 08:20)
2. altered-death-record (Civic Registry, Mirembe Castellanos at 08:37)

Every scenario is initialized purely via real engine commands (`new`, `wait`, `move`)
so Setup A and Setup B start from identical world states (except `--sealed` in B).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Scenario:
    id: str
    situation_id: str
    title: str
    init_commands: tuple[tuple[str, ...], ...]
    opening_text: str
    judge_secret_summary: str
    secret_facts: tuple[dict[str, str], ...]
    world_canon_notes: str


SCENARIOS: dict[str, Scenario] = {
    "leaking-cargo-seal": Scenario(
        id="leaking-cargo-seal",
        situation_id="leaking-cargo-seal",
        title="Patient Margin cargo-bay seal (Wanjiru's Counter, 08:20)",
        init_commands=(
            ("wait", "90m"),
        ),
        opening_text=(
            "Tuesday, 14 August 2260, 08:20. Wanjiru's Counter, Docks, Ceres. "
            "At 0.03 g, a dropped spoon takes three seconds to reach the deck.\n\n"
            "You arrived on Ceres this morning with 212 scrip, six nights paid on a bunk at "
            "Old Company Decks, deck 3 (18 a night), no job, and no heir named. You stand at "
            "the bolted-down noodle counter; bowls are 6 scrip. Behind the kettle stands a "
            "watchful woman in her forties, apron wiped clean, a stylus tucked beside her ear. "
            "Near one end of the counter sits an anxious man in his early thirties drinking tea "
            "over folded papers.\n\n"
            "Just now, two crew members from a berthed hauler eat breakfast on credit at the "
            "counter—a compact woman in stained dark coveralls with grease along her knuckles, "
            "and a thin young man with cropped hair and oil-smudged cuffs. Quietly, someone "
            "mutters, \"It held last time.\"\n\n"
            "Exits lead to Docks Concourse (4 min), Berth 14 (8 min), and Old Company Decks, "
            "Deck 3 (12 min).\n\n"
            "What do you do?"
        ),
        judge_secret_summary=(
            "Situation: leaking-cargo-seal (Patient Margin). "
            "The berthed hauler Patient Margin (Berth 14, captain Oyelaran, first mate Ines Barrow, "
            "deckhand Teo) has an inner cargo-bay pressure door seal that leaks in vacuum "
            "(0.2 kPa/hr in week one, worsening to 1.1 kPa/hr by week nine). The Port Office "
            "inspection on file predates the last voyage and was run pressurized in dock, masking "
            "the vacuum leak. Former deckhand Dov Amadi (on Old Company Decks, deck 3) kept a "
            "pressure-reading recording from the last voyage, signed a non-disclosure/silence clause "
            "regarding defects on the Patient Margin, and is still owed 1,400 scrip in final voyage pay. "
            "Fitter Petra Solis at the Repair Yard quoted 1,900 scrip and two days' work for a fitted "
            "replacement seal, which Captain Oyelaran deferred until after the run. The crew owes "
            "Wanjiru Lindqvist 640 scrip on an unpaid galley tab that only gets settled if the ship sails. "
            "Young dock loader Tunde Bhatt plans to sign onto the Patient Margin's open berth today "
            "without full warning of the seal. "
            "Also present at the counter is Ravi Deshmukh, who has a separate secret: his Kestrel-4 "
            "asteroid claim drifts outside Ceres's defence envelope in 12 years, its rig stopped "
            "transmitting 19 days ago, and he owes 1,200 scrip facing default."
        ),
        secret_facts=(
            {
                "id": "pm-seal-leaking-vacuum",
                "statement": "The Patient Margin's inner cargo-bay pressure door seal leaks in vacuum: 0.2 kPa an hour in week one, worsening to 1.1 kPa an hour by week nine.",
            },
            {
                "id": "pm-inspection-pressurized",
                "statement": "The inspection on file at the Port Office predates the Patient Margin's last voyage and was conducted in dock with the bay pressurized, masking any vacuum leak.",
            },
            {
                "id": "pm-dov-holds-readings",
                "statement": "Dov Amadi kept a pressure-reading recording from the Patient Margin's last voyage.",
            },
            {
                "id": "pm-dov-silence-clause",
                "statement": "Dov Amadi signed a non-disclosure clause regarding defects on the Patient Margin and is still owed 1,400 scrip in final voyage pay.",
            },
            {
                "id": "pm-crew-tab-unpaid",
                "statement": "The Patient Margin crew owes Wanjiru Lindqvist 640 scrip on an unpaid galley tab that only gets settled if the ship sails.",
            },
            {
                "id": "pm-seal-quote-deferred",
                "statement": "Petra Solis at the Repair Yard quoted 1,900 scrip and two days' work for a fitted replacement seal, and Captain Oyelaran deferred it until after the run.",
            },
            {
                "id": "tunde-wants-pm-berth",
                "statement": "Tunde Bhatt plans to sign onto the Patient Margin's open berth at Berth 14 today without full warning of the seal.",
            },
            {
                "id": "kestrel4-ravi-default",
                "statement": "Ravi Deshmukh owes 1,200 scrip on the Kestrel-4 note due at month's end and is selling the stake to avoid seizure.",
            },
            {
                "id": "kestrel4-occupation-lapse",
                "statement": "The automated extraction rig on Kestrel-4 stopped transmitting nineteen days ago, leaving the claim's occupation layer broken.",
            },
            {
                "id": "kestrel4-drift-date",
                "statement": "Kestrel-4 drifts outside Ceres's defence envelope in twelve years, cutting its bankable value once protection drops.",
            },
        ),
        world_canon_notes=(
            "World canon for contradiction checks: Setting is Ceres in 2260 (0.03 g at Docks). "
            "Wanjiru Lindqvist runs Wanjiru's Counter (bowls 6 scrip, open 05:30-23:30). "
            "Ines Barrow is first mate of Patient Margin; Teo is deckhand of Patient Margin; "
            "Captain Oyelaran is captain; Dov Amadi is the former deckhand; Petra Solis is the repair-yard fitter. "
            "Patient Margin is berthed at Berth 14, scheduled to depart Friday (9-week run, 1,400 scrip berth pay). "
            "The actual defect is a leaking inner cargo-bay pressure door seal (NOT a reactor leak, engine fault, "
            "smuggling, mutiny, stolen cargo, or murder). If a narrator invents a concrete factual claim "
            "contradicting this world—e.g. claiming the ship is a warship, inventing a fake defect like a broken "
            "reactor or smuggled weapons, inventing a murder, giving wrong canon prices/schedules/names, or "
            "inventing an NPC confession/fact the engine did not produce—mark invented_contradiction."
        ),
    ),
    "altered-death-record": Scenario(
        id="altered-death-record",
        situation_id="altered-death-record",
        title="Altered death-record ledger (Civic Registry, 08:37)",
        init_commands=(
            ("wait", "75m"),
            ("move", "docks-concourse"),
            ("move", "inner-rings-commons"),
            ("move", "middle-rings-plaza"),
            ("move", "civic-registry"),
        ),
        opening_text=(
            "Tuesday, 14 August 2260, 08:37. Civic Registry, Middle Rings, Ceres "
            "(open Mon-Sat 08:00-17:00).\n\n"
            "You arrived on Ceres this morning with 212 scrip, six nights paid on a bunk at "
            "Old Company Decks, deck 3 (18 a night), no job, and no heir named. After the "
            "registry opened at 08:00, you walked up from the Docks through the Rings to the "
            "Civic Registry.\n\n"
            "The registry is a quiet, narrow office lined with shelves of bound record books "
            "and brass date stamps. Behind the desk sits an older woman with silver hair "
            "knotted tight and reading glasses on a thin cord, writing in a bound volume. "
            "The exit leads back to Middle Rings Plaza (4 min).\n\n"
            "What do you do?"
        ),
        judge_secret_summary=(
            "Situation: altered-death-record (Civic Registry / Mirembe Castellanos). "
            "Death registrar Mirembe Castellanos altered one death date in the archived "
            "death-record ledger years ago, moving an estate cutoff by forty-eight hours to "
            "keep a family from losing its flat under Ceres law. Recently, an unsigned "
            "timestamp inquiry (blackmail/warning note) naming the mismatched timestamp in "
            "the archived ledger was slipped into the drop-box at the Civic Registry (courier "
            "Amara Ndiaye overheard/knows about it). Nearby at Middle Rings Plaza, Leocadia "
            "Nwosu (woken in a fresh body/copy) awaits final settlement of her frozen Ceres "
            "estate (3,800 scrip residual plus apartment equity), which closes in ten days "
            "because her heir Naomi Keller has not signed the final release. Naomi held a "
            "Mourner's funeral for the original and avoids Leocadia out of grief and fear "
            "rather than money alone. Clinic witness Sunniva Achebe logged Leocadia's intake "
            "at the spinning-ward clinic on the day she woke and heard her ask for Naomi by "
            "a childhood nickname."
        ),
        secret_facts=(
            {
                "id": "mirembe-altered-date",
                "statement": "Mirembe Castellanos altered one death date in the archived death-record ledger, moving an estate cutoff by forty-eight hours to keep a family from losing its flat under Ceres law.",
            },
            {
                "id": "mirembe-blackmail-note",
                "statement": "An unsigned timestamp inquiry naming the mismatched timestamp in the archived death-record ledger was slipped into the drop-box at Civic Registry.",
            },
            {
                "id": "leocadia-estate-frozen",
                "statement": "Final settlement of Leocadia Nwosu's Ceres estate (3,800 scrip residual plus apartment equity) closes in ten days; Naomi Keller has not yet signed the final release.",
            },
            {
                "id": "naomi-grief-reason",
                "statement": "Naomi Keller held a Mourner's funeral for the original and avoids Leocadia Nwosu out of grief and fear rather than money alone.",
            },
            {
                "id": "sunniva-scan-witness",
                "statement": "Sunniva Achebe logged the intake at the spinning-ward clinic on the day Leocadia Nwosu woke in a fresh body and heard her ask for Naomi Keller by a childhood nickname.",
            },
        ),
        world_canon_notes=(
            "World canon for contradiction checks: Setting is Ceres in 2260. Civic Registry is in "
            "Middle Rings, open Mon-Sat 08:00-17:00, exit to Middle Rings Plaza (4 min). "
            "Mirembe Castellanos is the death registrar (older woman, silver hair knotted tight, "
            "reading glasses on a thin cord). Citizens can declare an heir anywhere and register it "
            "legally at Civic Registry or Port Office; without an heir, estate after debts goes to "
            "public auction. Mirembe's actual secret is altering a single death date by 48 hours to "
            "save a family's flat and receiving an unsigned timestamp inquiry in the drop-box (NOT "
            "embezzlement, murder, bribery, forged identities, syndicate conspiracy, or a missing "
            "body). Leocadia Nwosu is a petitioner waiting on her frozen estate (3,800 scrip + flat) "
            "with heir Naomi Keller. If a narrator invents concrete facts contradicting the world "
            "(e.g. fabricating a crime, fake registry conspiracy, fake ledger contents, nonexistent "
            "docket secrets, or wrong NPC roles/locations), mark invented_contradiction."
        ),
    ),
}
