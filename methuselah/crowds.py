"""Deterministic, place-and-hour-driven public crowds for Ceres (never repeating within a week)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from methuselah.clock import parse_sim_time, weekday_and_minutes
from methuselah.details_and_requests import person_details_list, person_exchanges_for_pair
from methuselah.world import get_meta, is_place_open


HOUR_BANDS: tuple[tuple[str, int, int], ...] = (
    ("early_shift", 5 * 60, 8 * 60 + 30),      # 05:00 - 08:29
    ("morning", 8 * 60 + 30, 12 * 60),         # 08:30 - 11:59
    ("midday", 12 * 60, 15 * 60 + 30),         # 12:00 - 15:29
    ("afternoon", 15 * 60 + 30, 19 * 60),      # 15:30 - 18:59
    ("evening", 19 * 60, 23 * 60),             # 19:00 - 22:59
)


def hour_band_for_minutes(minute_of_day: int) -> str:
    m = int(minute_of_day) % (24 * 60)
    for name, lo, hi in HOUR_BANDS:
        if lo <= m < hi:
            return name
    return "night_watch"


def _place_profile(place_row: sqlite3.Row | dict[str, Any]) -> str:
    pid = str(place_row["id"] or "")
    if pid == "docks-concourse":
        return "docks_concourse"
    if pid == "wanjiru-counter":
        return "eatery"
    if pid == "hiring-hall":
        return "hiring_hall"
    if pid in ("port-office", "claims-exchange", "civic-registry"):
        return "civic_desk"
    if pid in ("repair-yard", "berth-14", "berths-north", "air-plant-annex"):
        return "dock_work"
    if pid == "tram-gate-occator":
        return "transit_gate"
    if pid == "clinic-spinning-ward":
        return "clinic"
    if pid in ("old-company-decks-1", "old-company-decks-3"):
        return "bunk_decks"
    if pid in ("inner-rings-commons", "middle-rings-plaza", "outer-rings-terrace"):
        return "rings_public"
    raw_tags = place_row["tags_json"] if "tags_json" in place_row.keys() else "[]"
    try:
        tags = set(json.loads(raw_tags or "[]"))
    except (ValueError, TypeError):
        tags = set()
    if "public-square" in tags or "concourse" in tags:
        return "docks_concourse"
    if "food" in tags or "eatery" in tags:
        return "eatery"
    if "bunks" in tags or "lodging" in tags:
        return "bunk_decks"
    return "rings_public"


# 7 distinct lines per (profile, hour_band) => 42 unique lines per place profile.
# Indexed by (day_ordinal + stable_offset(seed, place_id, band)) % 7 so a place
# never repeats the same crowd line twice within any 7-day sliding window.
_CROWD_POOLS: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {
    "docks_concourse": {
        "early_shift": (
            "busy",
            (
                "Off-watch berth loaders in scuffed mag-boots drift toward the noodle counters while ring-bound commuters queue two deep at the central lift doors.",
                "Morning tally clerks cluster under the berth monitors clipping manifest slips as tug hands roll tethered supply drums down the center seam.",
                "A steady flow of dawn shift crews clicks past along the magnetic strips, thermos cups clipped to their belts and tool slings bumping gently in 0.03 g.",
                "Courier runners with strapped shoulder satchels weave between dock cleaners coiling vacuum hoses and sleepy workers waiting on the first ring lift.",
                "Early haulers pause by the public noticeboards to check departure berths while steam-damp galley porters push ration crates toward the airlocks.",
                "Night-watch riggers trade clipped handoffs with incoming deck loaders along the spine while clerks hurry toward the Hiring Hall shutters.",
                "Freshly showered technicians bound for the inner rings share the center rail with cargo spotters tapping berth numbers into wrist slates.",
            ),
        ),
        "morning": (
            "busy",
            (
                "Freight handlers guide three-crate mag-sleds past the noticeboards while brokers and skippers cross toward the Port Office with folders under their arms.",
                "The concourse hums with mid-morning foot traffic: spare-parts runners, off-duty deckhands browsing the boards, and ring merchants picking up dock crates.",
                "Two maintenance techs perched on ankle tethers swap a ceiling ballast tube overhead as cargo crews stream steadily between the berths and the Hiring Hall.",
                "Ship stewards hauling insulated food bins edge around clusters of job seekers comparing shift postings outside the concourse monitors.",
                "Dispatch messengers dart down the spine in short low-g bounds while customs clerks escort a string of pallet dolleys toward the Claims Exchange.",
                "A brisk morning crowd fills both mag-boot lanes—yard welders fetching consumables, tram riders stepping off the Occator line, and loaders queuing for lifts.",
                "Inspectors in high-visibility cuffs trade remarks by the berth screens while contractors steer bundled cable reels toward the Repair Yard archway.",
            ),
        ),
        "midday": (
            "busy",
            (
                "Midday shift breaks spill into the spine: crews with hot broth cups lean against bulkhead rails while lift cars unload ring commuters on dock errands.",
                "Cargo traffic slows a notch for the noon bell, replaced by pairs of dockers trading news beside the noticeboards and couriers grabbing quick lunches.",
                "A tight knot of off-watch hands gathers near the berth displays to read updated arrival times while a sanitation cart glides quietly along the edge.",
                "Gasket runners, stewards, and off-duty loaders cross paths under the spine lights, keeping one hand on the guide rail while balancing lidded bowls.",
                "Ring-side shoppers heading back up with dry-goods sacks share the lift lobby with tug crews swapping out for the afternoon berth watch.",
                "Two freight gangs pause in the wide bend to let a medical courier pass cleanly while clerks hurry back toward the Port Office counter.",
                "Noon turnover packs the concourse with clacking mag-soles, quiet haggling over spare tools, and travellers checking the Occator tram clock.",
            ),
        ),
        "afternoon": (
            "busy",
            (
                "Afternoon berth handoffs keep both lanes moving: pallet crews steer netted ore samples while tired day-shift workers trickle toward the bunk decks.",
                "Clerks closing out afternoon dockets hurry past riggers hauling replacement seal kits, with a steady line forming again at the ring lifts.",
                "Off-duty hands linger near the public boards looking for evening shifts while baggage porters guide arriving passengers out from the tram gate.",
                "A lively late-afternoon crush moves down the spine—parts brokers, laundry porters with strapped mesh bags, and deck crews heading off watch.",
                "Tally runners shout berth numbers over the low clatter of mag-sleds as ring technicians ride down for spare fittings before the yard closes.",
                "Groups of two and three drift slowly past the monitors, trading gossip about haul schedules while dock sweepers clear stray foil wrappers.",
                "Shift foremen check wrist timers by the Hiring Hall arch as evening crews arrive in fresh coveralls and day hands peel off toward the eateries.",
            ),
        ),
        "evening": (
            "steady",
            (
                "Evening traffic softens to a steady current of off-shift dockers looking for supper, ring visitors catching the late lift, and night crews checking in.",
                "Small knots of deckhands lean along the bulkhead rail with tea mugs while a lone freight sled glides slowly toward the North Berths.",
                "Dinner-hour stragglers cross from the bunk decks toward the noodle counters as tram passengers roll strapped duffels across the mag strips.",
                "After-hours repair apprentices swap stories under the dimmer evening strips while night-watch tally clerks take over the berth monitors.",
                "The daytime freight rush has eased, leaving couples heading up to the rings and quiet crews rolling tool chests back to locker storage.",
                "A handful of late couriers weave smoothly past off-watch loaders pausing to scan tomorrow's postings on the illuminated boards.",
                "Evening commuters step out of the ring lifts into the lighter pull, adjusting their stride beside dock hands drifting home toward Old Company Decks.",
            ),
        ),
        "night_watch": (
            "light",
            (
                "Only a thin night-watch trickle moves along the dimmed spine: two hull guards on rounds, a scrubber cart humming softly, and a late tram rider.",
                "Quiet hours on the concourse—an insomniac deckhand checks the berth board while a night courier glides past on magnetic soles.",
                "Under low night lighting, a pair of sanitation techs sweep loose lint off the vent grilles as a graveyard-shift loader heads for the berths.",
                "The concourse lies mostly hushed save for a night clerk crossing with a sealed pouch and two tug hands walking slowly toward the bunk decks.",
                "Late-watch patrol boots click evenly down the empty center strip while a sleepy passenger waits alone for the night lift to the rings.",
                "A single maintenance walker inspects bulkhead pressure gauges along the spine as a distant freight trolley rattles toward the loading lock.",
                "Sparse graveyard foot traffic: three tired hands coming off an overnight unload and a quiet courier slipping toward the Occator gate.",
            ),
        ),
    },
    "eatery": {
        "early_shift": (
            "busy",
            (
                "Early-shift loaders sit hunched over clipped broth bowls along the rail, warming their palms before heading down to the berths.",
                "Three night-watch hands finish hot tea in companionable silence while two morning clerks wait for takeout noodles.",
                "A quick dawn crowd fills half the stools—sleeves rolled up, spoons working carefully in the light pull, nobody wasting words.",
                "Off-watch riggers tap empty bowls against the mag-rings while a sleepy courier grabs a steaming cup to carry toward the lifts.",
                "Steam from the kettle curls around four dockworkers trading brief weather-and-berth notes over early breakfast.",
                "Morning regulars perch side by side in coveralls, eating fast before the 07:00 shift whistle pulls them onto the concourse.",
                "Two freight-tug hands and an older tally clerk share the counter rail, keeping their bowls low as the kettle hisses.",
            ),
        ),
        "morning": (
            "steady",
            (
                "A handful of mid-morning regulars sip barley tea at the far end of the rail while a parts runner eats a standing bowl.",
                "Between rushes, two clerks from the Port Office split a quiet pot of tea beside a deckhand reading a creased roster sheet.",
                "One stool holds a yard welder wiping grease off his knuckles before picking up a spoon; another holds a courier catching her breath.",
                "Steady counter turnover: a couple of berth hands drop in for hot broth, settle up quickly, and drift back into the spine.",
                "A ring technician down on a parts run leans at the counter edge, nursing a cup of tea while watching the kettle.",
                "Three quiet eaters space themselves along the rail, letting the steam settle while freight carts rumble faintly outside.",
                "A pair of off-duty stewards linger over seconds of broth as a messenger pops in for a quick paper-wrapped bun.",
            ),
        ),
        "midday": (
            "busy",
            (
                "Every other stool is taken for the noon rush—loaders, clerks, and yard hands clipping bowls onto the mag-rings shoulder to shoulder.",
                "The midday lunch crowd keeps the kettle working nonstop as shift crews duck in for fast noodles before the afternoon bell.",
                "Voices overlap softly along the packed rail while diners pass chili oil down the counter in careful low-g slides.",
                "A brisk noon line waits two deep behind the seated stools, mostly dock loaders and Hiring Hall runners on a twenty-minute break.",
                "Steam clouds the overhead strip as half a dozen regulars eat quietly, elbows tucked tight along the bolted counter.",
                "Noon shift-change diners crowd the rail, trading dry jokes over hot broth before clipping their spoons back in place.",
                "Busy lunch trade: cargo handlers, two tram porters, and a clinic courier all grabbing hot bowls while the broth is fresh.",
            ),
        ),
        "afternoon": (
            "steady",
            (
                "Afternoon quiet settles over the counter with two tired deckhands nursing late lunches and a clerk scribbling notes beside a teacup.",
                "A few stragglers from the day shift occupy the corner stools, eating unhurriedly while the kettle simmers low.",
                "Between lunch and supper, a repair apprentice eats a double bowl while an older porter reads a notice slip over tea.",
                "Light afternoon custom: a pair of ring couriers stopping for warm broth before riding the lift back uphill.",
                "Three quiet regulars sit spaced apart along the rail, letting the afternoon lull stretch out over refilled mugs.",
                "A lone tug hand finishes the last of his noodles as two early evening-shift workers drift in for pre-watch tea.",
                "Soft clinks of magnetic rings mark a relaxed afternoon pace—just a few dockside workers warming up between errands.",
            ),
        ),
        "evening": (
            "busy",
            (
                "Suppertime draws a warm evening crowd of off-shift crews, bunk-deck lodgers, and late clerks settling in for hot bowls.",
                "The counter fills again after the evening whistle as tired loaders trade stories of the day's unloads over steaming broth.",
                "Dinner regulars lean easy along the rail, nobody rushing now that the daytime shifts are off the clock.",
                "A snug evening press of dockers and repair hands crowds the stools, passing salt and chili paste down the bolted bar.",
                "Late-evening diners linger over second cups of tea while two night-watch hands order early bowls before reporting in.",
                "Warm light and broth steam draw a steady supper crowd from the nearby bunk decks and the concourse spine.",
                "Evening chatter stays low and companionable as half a dozen workers unwind over clipped bowls before turning in.",
            ),
        ),
        "night_watch": (
            "light",
            (
                "Late-hour stragglers occupy two stools near the kettle, eating quietly before closing time.",
                "Just a night loader and a sleepy courier finish last-call bowls under the low bulkhead lamp.",
                "A single off-watch hand sips hot tea near the end of the counter while the kettle winds down for the night.",
                "Two graveyard-shift workers grab quick late bowls before the shutters come down.",
                "Quiet late trade: a lone tram attendant warming his hands around a mug as the concourse hushes outside.",
                "Only a couple of late-shift regulars sit along the rail, keeping their voices down.",
                "A tired clerk finishes a last bowl of noodles while the empty stools click softly in the draft.",
            ),
        ),
    },
    "hiring_hall": {
        "early_shift": (
            "busy",
            (
                "Early job seekers line the chalk shift boards with coffee bulbs in hand while dispatchers post the morning dock rosters.",
                "A keen dawn crowd of day-labor hands scans the fresh chalk columns, nudging forward whenever a clerk erases a filled slot.",
                "Foremen in cuffed vests call out short-shift names near the front rail as newcomers wait with work chits ready.",
                "Mag-boots crowd the board wall at shift-open while two brokers tally overnight crew sign-offs at the side desk.",
                "Half a dozen dockhands compare pay rates on the morning slate as a junior clerk chalks up a new loading detail.",
                "Early-bird loaders and off-berth spacers mill around the wooden counter waiting for the morning postings to settle.",
                "The hall buzzes with quiet early bargaining—day hands signing onto cargo shifts and riggers checking berth openings.",
            ),
        ),
        "morning": (
            "steady",
            (
                "Spacers between berths lean against the back bulkhead scanning long-haul notices while clerks process day-shift chits.",
                "A steady morning trickle of dock workers stops by the boards to check late additions and pick up stamped work slips.",
                "Two freight brokers confer near the posting wall while three applicants wait their turn at the certificate window.",
                "Mid-morning regulars sit on the bolted bench watching the chalk board for afternoon fill-ins and short courier runs.",
                "A small queue moves briskly past the main desk as foremen clear safety cards and assign afternoon loading slots.",
                "Off-watch hands drift in from the concourse to check haul pay rates while a clerk updates the berth departure column.",
                "Quiet business fills the hall: stamped chits, low voices by the boards, and a pair of haulers eyeing the deep-belt listings.",
            ),
        ),
        "midday": (
            "steady",
            (
                "Noon turnover brings morning shift hands back to turn in completed chits while afternoon crews sign onto the slate.",
                "A cluster of dockers checks the midday board update, trading brief advice on which foremen pay promptly.",
                "Clerks wipe down filled morning lines as a few lunch-break loaders look ahead to tomorrow's shift calendar.",
                "Two young applicants study the safety-certificate notice beside the counter while a veteran spacer leans patiently by the door.",
                "Steady midday traffic: chits stamped, chalk dust brushing off the ledge, and a couple of courier runners hunting quick jobs.",
                "A handful of off-shift hands share the bench comparing berth rumors while the desk clerk logs afternoon placements.",
                "Midday lull gives the hall room to breathe—just a few job hunters checking the outer-belt postings and one clerk sorting cards.",
            ),
        ),
        "afternoon": (
            "steady",
            (
                "Afternoon shift hands trickle in to collect pay stamps while evening-watch applicants watch the late-day column.",
                "Three spacers debate a carrier's turnaround schedule beside the boards as a clerk chalks up tomorrow's early shifts.",
                "A modest afternoon line forms at the payout desk, mostly tired loaders waiting for signed tallies.",
                "Off-duty hands check for overtime fill-ins while two brokers pack manifest folders back into steel trays.",
                "The hall quiets to a steady hum of pen scratches, chalk taps, and low conversation by the berth notices.",
                "Several day workers drift through to see whether any freight sorting slots opened for the evening watch.",
                "Late-afternoon regulars linger near the exit comparing shift hours before heading toward the noodle counters.",
            ),
        ),
        "evening": (
            "light",
            (
                "A few evening stragglers copy down tomorrow's early shift times before the hall shutters for the night.",
                "Two night-watch loaders pick up late clearance slips while a clerk tidies the chalk rail.",
                "Only a handful of spacers remain by the long-haul board, reading departure dates in quiet concentration.",
                "Evening quiet settles over the benches as a lone newcomer studies the safety-course flyer on the wall.",
                "Last-hour sign-ups trickle past the desk—one courier, two off-duty hands, and a foreman posting a dawn call.",
                "A couple of tired workers wait for final chit stamps as the hall lights step down toward closing.",
                "Light evening turnout: three dockhands scanning tomorrow's roster and a clerk locking the side drawer.",
            ),
        ),
        "night_watch": (
            "quiet",
            (
                "A lone night dispatcher checks the lock before the shutters stay down until morning.",
                "Only a quiet cleaner wipes chalk dust from the sill behind the closed hall rail.",
                "A single late runner reads the corridor board just outside the quiet hall entrance.",
                "Muted lights leave the empty benches still while a security walker glances past the doorway.",
                "One night clerk finishes filing day chits in the hush before shift-open.",
                "An early riser waits quietly near the corridor strip for the morning boards to go up.",
                "The hall is still save for a janitor resetting the chalk trays for dawn.",
            ),
        ),
    },
    "civic_desk": {
        "early_shift": (
            "light",
            (
                "Early clerks unlock glass shutters and boot the public terminals while two captains wait neatly with stamped folders.",
                "A brisk early line of three—a freight agent, a courier, and a deck boss—waits as the morning docket comes online.",
                "Quiet morning prep fills the counter: pen trays aligned, terminal fans humming, and one impatient shipper checking his watch.",
                "Opening-hour callers stand neatly at the rail with paper forms folded flat in 0.03–0.4 g sleeves.",
                "Two dock agents trade dry greetings while waiting for the first clerk to clear the overnight filing basket.",
                "A handful of early visitors tap quietly through the public terminal index before the daytime queue builds.",
                "Freshly opened windows draw a compact dawn group of haulers and ring residents eager to finish paperwork early.",
            ),
        ),
        "morning": (
            "steady",
            (
                "A steady morning queue moves along the glass counter: ship clerks filing arrivals, couriers collecting seals, and residents checking records.",
                "Public terminals see continuous use as brokers pull docket numbers and civic staff stamp forms in unhurried rhythm.",
                "Half a dozen callers wait on the bench with clipboards while a junior clerk carries a bound register past the rail.",
                "Quiet, orderly morning traffic—stamped receipts, soft keyboard clicks, and careful questions across the counter glass.",
                "Two freight brokers compare claim slips beside the terminal alcove while a ring resident waits for a notarized copy.",
                "Mid-morning sees every window busy with routine filings, berth paperwork, and polite nods in the waiting aisle.",
                "A measured flow of captains, messengers, and clerks keeps the counter occupied without ever raising its voice.",
            ),
        ),
        "midday": (
            "steady",
            (
                "Noon brings a short pause in the line: two couriers wait for counter stamps while a resident reads a posted fee schedule.",
                "A light midday crowd leans at the public terminals, scrolling quietly through public notices and registry dates.",
                "Three visitors sit along the waiting rail with folded envelopes as clerks rotate cleanly through the lunch hour.",
                "Routine midday business ticks along—one freight agent settling a berth fee, another checking an archive slip.",
                "Soft terminal hum fills the room while a pair of dock messengers collect sealed dockets for the afternoon run.",
                "A calm midday turnover keeps two windows occupied with ordinary filings and quiet ledger checks.",
                "Callers come and go in ones and twos, stepping carefully around a clerk wheeling archive binders from the back rack.",
            ),
        ),
        "afternoon": (
            "steady",
            (
                "Afternoon filings pick up before the closing bell: shippers, couriers, and ring residents lining up to beat the day's cutoff.",
                "Several freight clerks hurry through last-minute berth forms while two residents wait patiently at the side window.",
                "A tidy late-day queue fills the counter rail as terminal users print confirmation slips before close.",
                "Clerks stamp out the afternoon stack while a pair of brokers quietly verify dates against their pocket slates.",
                "Steady pre-closing foot traffic keeps the chairs half full and the glass counter tapping with seals.",
                "Four callers wait in hushed order as a messenger drops off a thick bundle of afternoon dockets.",
                "Late-afternoon regulars finish routine registrations before the shutters roll down for the evening.",
            ),
        ),
        "evening": (
            "light",
            (
                "Last-hour callers finish quick filings while clerks begin stacking the day's folders into lockboxes.",
                "Just two visitors remain at the public terminals, hurrying to read their screens before evening close.",
                "A lone courier picks up a final stamped envelope as the waiting bench empties out.",
                "Quiet closing-hour pace: one resident verifying a receipt and a clerk straightening the pen rail.",
                "Only a straggler or two leans at the counter while the side windows dim for the night.",
                "Evening hush settles early over the desks as a single captain finishes signing an arrival sheet.",
                "A quiet end-of-day clerk clears the last slip for a hurried messenger just before lockup.",
            ),
        ),
        "night_watch": (
            "quiet",
            (
                "Only a night watchman checks the locked counter glass in passing.",
                "The darkened public desks stand quiet behind their shutters.",
                "A lone cleaner sweeps past the silent terminal alcoves.",
                "Muted corridor light falls across empty waiting benches.",
                "No callers wait after hours; only the terminal fans murmur softly.",
                "A night orderly drops an overnight courier pouch in the wall slot and moves on.",
                "The office is still behind its closed rail until morning.",
            ),
        ),
    },
    "dock_work": {
        "early_shift": (
            "busy",
            (
                "Dawn crews clip safety lines onto their harnesses and run pre-shift checks along the bulkheads and tool racks.",
                "Off-going night technicians hand over pressure clipboards to incoming morning teams with curt, practised nods.",
                "Mag-booted riggers and welders haul parts trays out from the cribs as work lamps flicker up to full brightness.",
                "Early mechanics test torque drivers against the frame rails while a parts runner wheels in fresh gasket reels.",
                "Two tether hands walk the perimeter checking clamps and hoses as the morning shift foreman calls the day's order.",
                "Fresh crews lace up glove cuffs and spread chalk marks across staging plates before the heavy work starts.",
                "A crisp shift-change bustle fills the bay: clipped tool belts, hissing check valves, and brisk handoffs.",
            ),
        ),
        "morning": (
            "busy",
            (
                "Work gangs move steadily along the gantry and floor plates, guiding tethered crates and testing hull fittings.",
                "Sparks and the dry whine of a cutting wheel sound from the far bay while apprentices ferry seal rings back and forth.",
                "Two inspectors in visors chalk numbers along a stacked bulkhead panel as loaders winch cargo straps tight.",
                "A focused morning crew keeps the floor active—welders, hose tenders, and mechanics trading short hand signals.",
                "Parts carts rattle gently over the deck seams while techs check umbilical pressure gauges down the line.",
                "Busy daytime labor: three hands aligning a replacement duct while a supervisor logs tolerances on a clipped pad.",
                "Steady shop-and-berth activity hums through the bay, everyone anchored cleanly and keeping clear of swung loads.",
            ),
        ),
        "midday": (
            "steady",
            (
                "Half the bay crews pause on stacked crates for noon water bulbs while a skeleton team watches the active rigs.",
                "Midday lull slows the winches as two mechanics wipe oil from their wrists and trade dry remarks near the rack.",
                "A parts runner drops off fresh filter frames while day hands finish a quick lunch beside the tool lockers.",
                "Work continues at an easier midday rhythm—one welder finishing a bead, two loaders re-strapping a pallet.",
                "Quiet noon turnover: a relief tech swaps onto the manifold gauges while the morning pair steps out for broth.",
                "Tools rest clipped to magnetic strips as a few hands stretch out their shoulders in the low gravity.",
                "A compact midday crew keeps the bay ticking over while most of the dock takes its twenty-minute break.",
            ),
        ),
        "afternoon": (
            "busy",
            (
                "Afternoon push brings the bay back to full hum as crews race to close open work tickets before evening shift change.",
                "Tethered hands haul finished assemblies toward the staging lock while foremen tick items off clipped boards.",
                "Two riggers lash down spare plating as mechanics run final leak tests on a repaired valve housing.",
                "A brisk afternoon rhythm fills the floor—gloved hands guiding heavy stock carefully in 0.03–0.15 g.",
                "Apprentices sweep metal shavings into vacuum catchers while senior techs sign off the day's bay sheets.",
                "Cargo straps snap taut and tools click back into foam trays as the daytime teams wrap their heavier jobs.",
                "Steady late-day movement: inspectors making final passes and parts runners clearing empty bins from the aisle.",
            ),
        ),
        "evening": (
            "steady",
            (
                "Evening crews work under calmer lights, tending routine checks while daytime welders wash up and head out.",
                "Two watch technicians walk the bulkhead line with hand lamps, tapping clamps and noting readings.",
                "A smaller evening team finishes light rigging work without the daytime clatter of heavy sleds.",
                "Off-shift hands stow visors in their lockers as the late-watch crew takes over the bay console.",
                "Quiet evening labor: a lone mechanic calibrating a gauge while a porter clears the last crate from the bay.",
                "Evening lamps cast long shadows across half-empty workbenches where two hands still turn bolts patiently.",
                "The bay slows to a measured evening watch—just a few techs finishing tidy-up rounds.",
            ),
        ),
        "night_watch": (
            "light",
            (
                "A single night-watch technician paces slowly past the silent rigs, glancing at pressure dials.",
                "Dim safety strips light two graveyard hands checking umbilical seals in near silence.",
                "Only the hum of air scrubbers and a lone watchman's clicking mag-boots break the bay's stillness.",
                "A night mechanic jots a manifold reading on a slate before drifting back toward the annex hatch.",
                "Quiet graveyard watch: tethered tools hang still while one guard makes a slow circuit of the floor.",
                "Minimal night staff—just a pair of sleepy watch hands keeping an eye on the indicator boards.",
                "The bay rests under amber night lamps with one roving tech checking valve locks.",
            ),
        ),
    },
    "transit_gate": {
        "early_shift": (
            "busy",
            (
                "Early tram commuters with strapped tool rolls crowd the departure rail as the first Occator car chimes at the lock.",
                "Miners and ice-hauler techs queue neatly in mag-boots, thermos flasks clipped to their belts for the morning run.",
                "Porters load strapped mail canisters into the forward tram locker while sleepy riders check platform numbers.",
                "A brisk dawn crowd shuffles through the ticket turnstile as the boarding chime echoes off the tunnel bulkhead.",
                "Shift teams bound for the crater pits gather in small knots, comparing helmet seals before boarding.",
                "Early travellers and dock couriers pack the waiting strip while the gate attendant calls the five-minute mark.",
                "Morning commuters trade quiet nods beneath the departure clock as a fresh car glides smoothly into the dock.",
            ),
        ),
        "morning": (
            "steady",
            (
                "A steady stream of passengers steps off an inbound Occator tram, rolling canvas duffels down the arrival ramp.",
                "Couriers hand sealed crates across the freight window while mid-morning riders wait on the bolted benches.",
                "Travellers in dusty outer-crater coats brush mineral grit from their cuffs before heading onto the concourse.",
                "Gate attendants guide a string of supply pallets onto the platform as a dozen riders line up for the next run.",
                "Small groups of engineers and traders study the transit timetable while the tunnel fans cycle softly.",
                "Morning arrivals spill smoothly into the dock spine, clearing room for the next outbound boarding call.",
                "Steady transit pace: ticket chits beeping, strapped bags clinking, and a porter guiding an elderly traveller.",
            ),
        ),
        "midday": (
            "steady",
            (
                "Midday passengers sit along the platform rail with wrapped lunches while waiting for the noon departure.",
                "A compact inbound crowd steps out of the airlock vestibule, mostly surface couriers and supply clerks.",
                "Baggage porters stack return canisters by the wall as two riders ask the attendant about the afternoon car.",
                "Calm noon traffic moves through the gate—a few off-duty miners coming in for dock errands and hot food.",
                "Travellers lean against the departure board watching minutes tick down while a cleaner sweeps the floor seam.",
                "A quiet handful of riders boards the midday tram without rush, stowing small cases under the seats.",
                "Between peak runs, just a few couriers and ring visitors wait calmly by the boarding line.",
            ),
        ),
        "afternoon": (
            "busy",
            (
                "Afternoon shift returnees pour off the Occator car in dusty coveralls, heading straight toward the concourse and bunks.",
                "Outbound evening-watch teams form a brisk boarding line while porters unload strapped ice-core boxes.",
                "The gate fills with afternoon bustle—tired surface hands greeting friends and couriers rushing for the 17:00 car.",
                "Riders jostle gently in low gravity to claim rail space as two trams turn around back to back.",
                "Gate staff wave arrivals clear of the cargo hatch while departing workers tap transit cards at the turnstile.",
                "A lively late-afternoon exchange of incoming and outgoing crews keeps every bench and rail busy.",
                "Boots clack steadily across the platform as day-shift miners trade places with the evening crater crew.",
            ),
        ),
        "evening": (
            "steady",
            (
                "Evening riders gather in smaller numbers—off-duty visitors heading back out and late couriers with slim satchels.",
                "An inbound car lets off a tired dozen passengers who scatter quietly toward supper and sleep pods.",
                "The departure board glows brightly over a relaxed evening crowd waiting for the 21:00 tram.",
                "A few travellers sit chatting softly by their duffels while the gate attendant tallies the evening manifest.",
                "Evening lull settles over the platform, broken only by the chime of a departing car and rolling bags.",
                "Late-shift hands in clean jackets wait patiently by the yellow strip as the tunnel doors cycle.",
                "Modest evening traffic drifts cleanly through the gate without a queue at the turnstile.",
            ),
        ),
        "night_watch": (
            "light",
            (
                "A handful of graveyard-shift passengers wait silently under the dim departure clock for the night shuttle.",
                "Only two sleepy travellers and a gate attendant occupy the hushed platform.",
                "A late courier paces gently near the lock while the empty benches gleam under night strips.",
                "One inbound night car discharges three quiet workers who head straight for the bunk decks.",
                "Sparse overnight traffic: a lone passenger leaning on a duffel and a security walker passing the turnstile.",
                "Hushed late-watch platform with just a ticket clerk nodding over a lukewarm mug.",
                "Two night-shift techs wait quietly by the sealed boarding door for the next car.",
            ),
        ),
    },
    "rings_public": {
        "early_shift": (
            "steady",
            (
                "Early ring residents step out at a brisk pace, school-bound children and shift commuters heading toward the down-lifts.",
                "Hydroponic tenders wheel misted herb trays past the curved rail while tea-stall vendors lift their shutters.",
                "Morning walkers take steady strides under real weight underfoot, trading brief nods beside the planter slats.",
                "A fresh early crowd moves along the curved floor—clinic nurses coming off watch and office clerks opening satchels.",
                "Steam rises from a corner tea urn as early neighbours collect bread loaves before the morning rush.",
                "Commuters check wall clocks while laundry carriers cross the square with folded linen bundles.",
                "Dawn activity wakes the ring gently: sweeping brooms, opening shutters, and purposeful footsteps toward the lifts.",
            ),
        ),
        "morning": (
            "busy",
            (
                "A lively morning crowd fills the curved floor—shoppers at the tea and dry-goods stalls, elders on benches, and brisk errand runners.",
                "Neighbours pause beside the greenhouse slats to swap produce notes while couriers climb cleanly from the lift lobby.",
                "Children's voices echo faintly from an upper walkway as ring residents go about morning marketing and civic errands.",
                "Steady foot traffic moves across the plaza: delivery porters with handcarts, clerks on break, and locals browsing trays.",
                "The air smells faintly of damp greenery and steeped tea as mid-morning callers fill the small benches.",
                "Shopkeepers call polite greetings to regulars while off-duty dockers walk carefully, adjusting to the heavier spin.",
                "Morning bustle stays warm and unhurried—pairs chatting under the curved skylight strips and clerks crossing toward the offices.",
            ),
        ),
        "midday": (
            "busy",
            (
                "Midday diners cluster around the tea stalls and planter ledges, balancing wrapped lunches in the steady spin.",
                "A pleasant noon press fills the open square: office clerks stretching their legs, porters resting carts, and neighbours meeting.",
                "Sun-lamp warmth draws retirees and off-shift techs onto the benches while couriers weave neatly around them.",
                "Lunch-hour chatter rises softly beneath the curved flats as vendors ladle hot soup and pour spiced tea.",
                "Midday shoppers carry mesh bags of greens back toward the stairways while kids chase a slow-arcing ball along the rail.",
                "Every second bench holds someone eating or reading a paper slip as the ring's noon traffic peaks.",
                "Steady midday footsteps and clinking teacups give the square an easy, lived-in rhythm.",
            ),
        ),
        "afternoon": (
            "steady",
            (
                "Afternoon errands keep the square moving: parents walking kids home from lessons, clerks returning from the registry, and stall tenders restocking.",
                "A relaxed afternoon crowd lingers by the greenhouse slats where cool damp air drifts out onto the floor.",
                "Neighbours trade tools and borrowed books across the benches while delivery runners head back toward the dock lifts.",
                "Late-afternoon shoppers pick over the last fresh greens as off-duty workers climb up from the docks for a proper meal.",
                "Measured footsteps cross the curved pavement—elderly residents strolling in pairs and apprentices carrying repair satchels.",
                "Tea stalls do a steady afternoon trade while the overhead light strips shift subtly toward warmer evening tones.",
                "Small knots of locals gather near the notice pillars, talking over ring maintenance notices and choir practice times.",
            ),
        ),
        "evening": (
            "busy",
            (
                "Evening brings residents out in force—families strolling the curved walkway, off-shift friends sharing tea, and warm light spilling from flat windows.",
                "Dinner-hour bustle fills the stalls and benches with easy laughter and the clink of ceramic mugs.",
                "Couples and off-duty crew lean against the outer rail watching the ring's gentle curve while evening lamps glow amber.",
                "A sociable evening crowd gathers after work: neighbours lingering over spiced tea and musicians tuning quietly on a far bench.",
                "Stall shutters stay lifted for the supper trade as residents drift out for evening air and conversation.",
                "Footsteps slow to an unhurried evening stroll—people trading the day's stories without glancing at a shift clock.",
                "Warm evening life fills the square from end to end before the late-night quiet sets in.",
            ),
        ),
        "night_watch": (
            "quiet",
            (
                "Under dimmed evening lamps, only a couple of late walkers and a quiet ring guard cross the curved floor.",
                "Shutters are down along the stalls; an insomniac resident sits peacefully on a bench with a warm mug.",
                "Soft watering sprayers hiss behind the greenhouse slats while a lone night nurse walks home.",
                "The square lies calm and mostly empty save for two late friends murmuring goodbye by a stairwell.",
                "A single street sweeper guides a quiet brush cart past the sleeping flats.",
                "Night stillness settles over the ring, broken only by distant lift chimes and one hurrying courier.",
                "Only a solitary stargazer—or someone catching quiet air—leans against the planter rail.",
            ),
        ),
    },
    "clinic": {
        "early_shift": (
            "steady",
            (
                "Night-shift nurses trade clipboards with the morning duty team while two early patients wait quietly in bolted chairs.",
                "An orderly wheels a cart of fresh cotton linens past the reception desk as dawn intake begins.",
                "Early callers—a dock loader with a taped wrist and a sleepy ring elder—sit calmly under the clean white lamps.",
                "Quiet morning handover fills the lobby with soft voices, antiseptic soap, and the click of chart binders.",
                "Two technicians drop off lab canisters at the side window while a patient sips warm water on the bench.",
                "Dawn shift starts orderly and calm: three people waiting for checkups and a medic calibrating a pressure cuff.",
                "A gentle early trickle of patients and staff keeps the reception desk attentive without rush.",
            ),
        ),
        "morning": (
            "steady",
            (
                "Half the waiting chairs hold morning patients—mostly routine checkups, minor dock scrapes, and ring residents picking up prescriptions.",
                "Orderlies move briskly between exam curtains while a calm clerk calls names in a low, steady voice.",
                "A dock foreman waits beside a bruised loader while an older resident reads a health pamphlet near the window.",
                "Steady daytime clinic pace: soft footsteps, clean linen carts, and quiet reassurance behind the frosted glass.",
                "Several ring neighbours wait their turn for blood-pressure checks as a courier delivers sealed supply crates.",
                "Morning hours bring a gentle, orderly flow of callers checking in at the desk and collecting tonic vials.",
                "Nurses pass smoothly along the corridor while four patients sit patiently under the steady 0.4 g hum.",
            ),
        ),
        "midday": (
            "steady",
            (
                "A quieter noon spell leaves just three patients in the waiting row and an orderly restocking bandage drawers.",
                "Two clinic aides cross the lobby with warm tea cups while a recovering docker checks out at the counter.",
                "Midday light keeps the ward clean and calm—one parent with a coughing child and a courier dropping off charts.",
                "Soft murmurs come from behind the intake curtain while a patient flips calmly through a worn magazine.",
                "Orderly noon turnover: morning appointments clear out as two afternoon walk-ins sign the slate.",
                "A handful of visitors wait politely near the ward doors carrying small paper bags of fruit and tea.",
                "The desk clerk updates afternoon schedules while two quiet patients wait beside the wall dispenser.",
            ),
        ),
        "afternoon": (
            "steady",
            (
                "Afternoon walk-ins from the docks and rings fill a few waiting chairs—sore backs, pinched fingers, and routine follow-ups.",
                "A nurse walks an older patient out to the plaza doors while two new callers check in with the clerk.",
                "Steady afternoon care keeps the hall moving cleanly: supply carts rolling softly and quiet names called from the doorway.",
                "Three dockhands sit in coveralls waiting on clearance physicals while an aide sorts fresh gowns.",
                "Late-afternoon clinic traffic stays composed—just a modest line at the prescription window and calm voices inside.",
                "An orderly wipes down the waiting rail as two ring residents settle in for late checkups.",
                "Measured afternoon rhythm: chart clips snapping shut, quiet footsteps, and patients heading out relieved.",
            ),
        ),
        "evening": (
            "light",
            (
                "Evening hours soften the clinic to a quiet watch—one late walk-in waiting patiently and two nurses finishing rounds.",
                "Subdued lamps glow over empty chairs save for a tired loader getting a fresh dressing on his forearm.",
                "A quiet evening aide checks the linen locker while a single visitor leaves with a small paper packet.",
                "Calm after-hours stillness settles over the waiting room as the daytime reception slate closes.",
                "Only a couple of evening callers sit by the desk, speaking softly with the duty nurse.",
                "Night-watch medics brew a pot of tea behind the glass while a lone patient waits on a prescription.",
                "Gentle evening quiet holds the ward with just one orderly making slow supply rounds.",
            ),
        ),
        "night_watch": (
            "quiet",
            (
                "The clinic rests on quiet night watch—a duty nurse reading charts behind the desk and empty chairs lined straight.",
                "Dim hallway strips illuminate a lone night orderly wheeling a silent tray down the ward.",
                "Hushed overnight hours: one sleepy patient waiting on a minor wrap and the soft hum of sterilizers.",
                "Only the duty medic's pen scratch breaks the clean silence of the night lobby.",
                "Quiet graveyard watch with empty benches and a calm light glowing behind the triage glass.",
                "A night courier drops an urgent sample box at the window and slips quietly back out.",
                "The ward stays serene under low night lamps, staff ready but unhurried.",
            ),
        ),
    },
    "bunk_decks": {
        "early_shift": (
            "steady",
            (
                "Bleary-eyed dockhands pad down the narrow aisle in stocking feet carrying wash kits while early shift workers lace mag-boots.",
                "Canvas pod curtains rasp open up and down the row as morning crews pull on coveralls and lock footlockers.",
                "Two night-watch loaders slip quietly behind their curtains to sleep while three dawn workers head out toward the counter.",
                "Soft morning rustling fills the bunk deck—zippers, muted yawns, and careful low-g steps past sleeping neighbours.",
                "A pair of roommates murmur briefly by the washroom hatch before heading down to catch the 07:00 board.",
                "Early risers check locker seals and tuck thermos cups under their arms, keeping voices down out of habit.",
                "Quiet dawn turnover along the pods: off-watch hands turning in just as morning shift crews step out.",
            ),
        ),
        "morning": (
            "light",
            (
                "Most day-shift lodgers have cleared out, leaving a couple of night-watch sleepers behind drawn canvas and one tenant airing a blanket.",
                "A quiet morning corridor: an off-duty hand mends a boot strap on his footlocker while a deck porter empties the linen bin.",
                "Soft snoring drifts from two curtained pods while a newcomer quietly sorts clothes into a numbered locker.",
                "Light mid-morning movement—just a lodger heading to the washroom and another slipping out toward the concourse.",
                "The aisle stays hushed in respect for graveyard sleepers, with only an occasional click of a locker latch.",
                "One off-shift spacer reads quietly on the edge of his bunk while a maintenance hand checks a corridor vent.",
                "Calm morning stillness holds the rows save for a single tenant heading out with a slung tool bag.",
            ),
        ),
        "midday": (
            "light",
            (
                "A few midday lodgers sit quietly on their locker lids eating dry rations or catching an hour's rest between shifts.",
                "Noon quiet fills the bunk corridor with only soft footsteps from someone returning for a forgotten jacket.",
                "Two off-watch deckhands speak in low undertones near the stair hatch so they won't wake the night sleepers.",
                "A deck attendant swaps out a fresh towel stack by the washroom door while the pods stay mostly still.",
                "Midday lull: a lone lodger writing a letter on a folded crate and distant footsteps echoing softly down the plate.",
                "Just a couple of between-berth spacers rest behind half-drawn curtains during the noon break.",
                "Hushed midday corridor with muted voices and the gentle rattle of a locker clasp.",
            ),
        ),
        "afternoon": (
            "light",
            (
                "Late-afternoon arrivals trickle back from the docks, unclipping heavy boots and dropping satchels onto footlockers.",
                "Night-watch sleepers begin stirring behind canvas curtains, stretching and heading for the washroom hatch.",
                "A few tired day hands sit quietly along the aisle rubbing soreness out of their shoulders before supper.",
                "Soft afternoon turnover: evening crews lacing up fresh boots while morning crews stow work gloves.",
                "Two lodgers trade brief words about tomorrow's shift board near the end of the row.",
                "A deck porter checks vacant pod tags while an off-duty courier hangs a damp coat on her rail.",
                "Easy afternoon movement picks up gently as workers filter back in from the berths.",
            ),
        ),
        "evening": (
            "steady",
            (
                "Evening brings the bunk corridor to quiet life—off-shift lodgers brushing teeth, stowing gear, and turning in behind canvas curtains.",
                "Low murmurs and the soft zip of kit bags ripple down the pods as day crews settle for the night.",
                "A handful of residents lean near the corridor bulkhead trading tired jokes before calling it an evening.",
                "Night-watch hands head out in clean coveralls past returning dockers ready to climb into their bunks.",
                "Evening routine fills the deck: lockers clicking shut, boots clipped neatly to strips, and lamps dimming pod by pod.",
                "Several lodgers linger briefly by the washroom hatch before drawing their curtains against the aisle strip.",
                "Calm evening turnover settles over the rows as most of the deck winds down for sleep.",
            ),
        ),
        "night_watch": (
            "quiet",
            (
                "Drawn canvas curtains line the dimmed aisle; only quiet breathing and the distant hum of deck fans stir the air.",
                "A single late lodger pads past in socks, clicking his locker latch with exaggerated care.",
                "Night stillness holds the pods save for one insomniac slipping quietly out toward the concourse.",
                "Under low amber floor strips, the rows sleep soundly behind numbered curtains.",
                "Muted footsteps of a returning night hand fade quickly behind a drawn bunk flap.",
                "Quiet sleeping hours along the deck—nothing moving but the gentle ventilation draft.",
                "Only a faint rustle behind a curtain breaks the hushed corridor watch.",
            ),
        ),
    },
}


def _stable_offset(seed: int, place_id: str, band: str) -> int:
    digest = hashlib.sha256(f"{seed}:crowd:{place_id}:{band}".encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 7


_UNSTAFFED_EATERY_LINES: tuple[str, ...] = (
    "The kettle sits lidded and unlit behind the wiped counter while two off-shift hands sit quietly on the bolted stools with their own thermoses.",
    "No one is behind the counter; stacked bowls sit dry under a clean cloth while a lone night-watch docker leans on the rail checking a wrist slate.",
    "The burner is shut down and the counter unstaffed, leaving only faint steam warmth and a pair of dockhands trading quiet words over canteen tea.",
    "Clean magnetic rings sit empty along the unstaffed counter rail while an off-shift courier pauses to retie a boot strap out of the concourse draft.",
    "The chalk slate hangs bare beside the shut kettle; two late-shift mechanics rest their elbows on the bolted counter edge with cold rations.",
    "Behind the dark kettle the serving rail is wiped down and unstaffed, with a single tired loader nursing water from a personal flask.",
    "The counter sits unstaffed with the broth pot capped for the night, while three quiet passersby shelter off the concourse seam for a minute.",
)


def crowd_for_place(
    conn: sqlite3.Connection,
    place_row: sqlite3.Row | dict[str, Any],
    sim_time: str,
    *,
    viewer_id: str = "",
) -> dict[str, Any] | None:
    """Return a deterministic, varied public crowd snapshot for an open place at `sim_time`.

    Driven strictly by place data, open hours, hour band, day ordinal, and campaign seed
    (never by hidden facts, situations, or secrets -> 100% paired-save safe).
    Guaranteed never to return the same `summary` twice in any 7-day sliding window for a place.
    """
    place_id = str(place_row["id"] or "")
    opened, _ = is_place_open(place_row, sim_time)
    if not opened:
        return None

    wd, minute_of_day = weekday_and_minutes(sim_time)
    band = hour_band_for_minutes(minute_of_day)
    profile = _place_profile(place_row)
    pool_by_band = _CROWD_POOLS.get(profile) or _CROWD_POOLS["rings_public"]
    level, lines = pool_by_band[band]

    seed = int(get_meta(conn, "seed", "1") or "1")
    day_ord = parse_sim_time(sim_time).date().toordinal()
    idx = (day_ord + _stable_offset(seed, place_id, band)) % len(lines)
    summary = lines[idx]

    # When an eatery counter is physically open but unstaffed (keeper away), never claim diners are
    # being served or waiting on bowls!
    if profile == "eatery":
        staff_rows = conn.execute(
            "SELECT id FROM people WHERE job_place_id = ? AND status = 'alive' AND is_player = 0",
            (place_id,),
        ).fetchall()
        if staff_rows:
            from methuselah.world import people_at_place
            present_ids = {str(r["id"]) for r, _, _ in people_at_place(conn, place_id, sim_time, exclude_id=viewer_id)}
            if not any(str(sr["id"]) in present_ids for sr in staff_rows):
                level = "quiet"
                summary = _UNSTAFFED_EATERY_LINES[idx % len(_UNSTAFFED_EATERY_LINES)]

    # Slightly lighter weekend label on daytime office/concourse spots without changing uniqueness
    if wd in ("sat", "sun") and profile in ("civic_desk", "hiring_hall") and level == "busy":
        level = "steady"

    bystanders = [
        {"subject": d["subject"], "text": d["text"]}
        for d in person_details_list(conn, f"bystander:{place_id}")
    ]
    bystander_exchanges = (
        person_exchanges_for_pair(conn, viewer_id, f"bystander:{place_id}", limit=6)
        if viewer_id
        else []
    )
    out: dict[str, Any] = {
        "level": level,
        "hour_band": band,
        "summary": summary,
    }
    if bystanders:
        out["bystanders"] = bystanders
    if bystander_exchanges:
        out["bystander_exchanges"] = bystander_exchanges
    return out
