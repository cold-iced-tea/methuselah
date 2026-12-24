"""SQLite schema and connection management for Methuselah."""

from __future__ import annotations

from pathlib import Path
import sqlite3

SCHEMA_VERSION = 3

# Derived tables that are wiped and rebuilt solely from the append-only `events` table.
DERIVED_TABLES = [
    "state_meta",
    "places",
    "routes",
    "accounts",
    "ledger_entries",
    "ledger_lines",
    "people",
    "common_knowledge",
    "person_details",
    "person_requests",
    "player_request_log",
    "resident_life_state",
    "resident_life_turns",
    "life_turn_shared",
    "person_player_answers",
    "person_exchanges",
    "place_notices",
    "player_items",
    "thread_flags",
    "thread_remarks",
    "thread_remark_seen",
    "met_people",
    "pointed_leads",
    "conversation_topics",
    "conversation_refusals",
    "schedules",
    "relationships",
    "ships",
    "ship_timetable",
    "facts",
    "knowledge_claims",
    "attributes",
    "obligations",
    "debts",
    "contracts",
    "hold_deposits",
    "jobs",
    "promises",
    "proposals",
    "situations",
    "traces",
    "due_events",
    "person_skills",
    "certificates",
    "course_enrollments",
    "apprenticeships",
    "person_references",
    "shift_event_history",
    "salvage_yard_log",
    "salvage_tickets",
    "salvage_runs",
    "salvage_findings",
]

EVENT_LOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    sim_time TEXT NOT NULL,
    event_type TEXT NOT NULL,
    actor_id TEXT,
    location_id TEXT,
    visibility TEXT NOT NULL DEFAULT 'public',
    payload_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_events_time ON events(sim_time);
CREATE INDEX IF NOT EXISTS idx_events_actor ON events(actor_id);
CREATE INDEX IF NOT EXISTS idx_events_location ON events(location_id);

CREATE TABLE IF NOT EXISTS runtime_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DERIVED_SCHEMA = """
CREATE TABLE IF NOT EXISTS state_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS places (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    district TEXT NOT NULL DEFAULT '',
    gravity_g REAL NOT NULL DEFAULT 0.03,
    description TEXT NOT NULL,
    open_hours_json TEXT,
    tags_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS routes (
    from_place_id TEXT NOT NULL,
    to_place_id TEXT NOT NULL,
    travel_minutes INTEGER NOT NULL,
    PRIMARY KEY (from_place_id, to_place_id)
);

CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL,
    owner_id TEXT,
    name TEXT NOT NULL,
    allow_negative INTEGER NOT NULL DEFAULT 0,
    balance INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_seq INTEGER NOT NULL,
    sim_time TEXT NOT NULL,
    entry_type TEXT NOT NULL,
    description TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ledger_entries_event ON ledger_entries(event_seq);

CREATE TABLE IF NOT EXISTS ledger_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL REFERENCES ledger_entries(id),
    account_id TEXT NOT NULL REFERENCES accounts(id),
    delta INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ledger_lines_account ON ledger_lines(account_id);
CREATE INDEX IF NOT EXISTS idx_ledger_lines_entry ON ledger_lines(entry_id);

CREATE TABLE IF NOT EXISTS people (
    id TEXT PRIMARY KEY,
    opaque_ref TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    age INTEGER NOT NULL,
    remembered_age INTEGER,
    role TEXT NOT NULL DEFAULT '',
    job_title TEXT,
    job_place_id TEXT,
    job_pay INTEGER NOT NULL DEFAULT 0,
    district TEXT NOT NULL DEFAULT '',
    home_place_id TEXT NOT NULL,
    location_id TEXT NOT NULL,
    activity TEXT NOT NULL DEFAULT 'idle',
    status TEXT NOT NULL DEFAULT 'alive',
    died_at TEXT,
    ship_id TEXT,
    is_player INTEGER NOT NULL DEFAULT 0,
    bunk_place_id TEXT,
    bunk_unit TEXT NOT NULL DEFAULT '',
    bunk_paid_until TEXT,
    bunk_nights_left INTEGER NOT NULL DEFAULT 0,
    bunk_nightly_rate INTEGER NOT NULL DEFAULT 18,
    bunk_overdue_nights INTEGER NOT NULL DEFAULT 0,
    heir_id TEXT,
    heir_registered INTEGER NOT NULL DEFAULT 0,
    public_bio TEXT NOT NULL DEFAULT '',
    appearance TEXT NOT NULL DEFAULT '',
    greeting TEXT NOT NULL DEFAULT '',
    refusal_reply TEXT NOT NULL DEFAULT '',
    repeat_reply TEXT NOT NULL DEFAULT '',
    wake_reply TEXT NOT NULL DEFAULT '',
    private_notes TEXT NOT NULL DEFAULT '',
    traits_json TEXT NOT NULL DEFAULT '[]',
    wants_json TEXT NOT NULL DEFAULT '[]',
    skills_json TEXT NOT NULL DEFAULT '[]',
    tags_json TEXT NOT NULL DEFAULT '[]',
    topics_json TEXT NOT NULL DEFAULT '[]',
    life_json TEXT NOT NULL DEFAULT '{}',
    requests_json TEXT NOT NULL DEFAULT '[]',
    override_location_id TEXT,
    override_activity TEXT,
    override_until TEXT
);

CREATE TABLE IF NOT EXISTS common_knowledge (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    ask_json TEXT NOT NULL DEFAULT '[]',
    account TEXT NOT NULL,
    opinions_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS person_details (
    id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    player_id TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    created_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_person_details_person ON person_details(person_id);
CREATE INDEX IF NOT EXISTS idx_person_details_player ON person_details(player_id, person_id);

CREATE TABLE IF NOT EXISTS person_requests (
    request_id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    status TEXT NOT NULL,
    raised_at TEXT,
    resolved_at TEXT,
    outcome_text TEXT NOT NULL DEFAULT '',
    updated_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_person_requests_person ON person_requests(person_id);

CREATE TABLE IF NOT EXISTS player_request_log (
    player_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    status TEXT NOT NULL,
    seen_via TEXT NOT NULL DEFAULT 'raised',
    raised_at TEXT,
    resolved_at TEXT,
    outcome_text TEXT NOT NULL DEFAULT '',
    updated_event_seq INTEGER NOT NULL,
    PRIMARY KEY (player_id, request_id)
);

CREATE INDEX IF NOT EXISTS idx_player_request_log_player ON player_request_log(player_id, person_id);

CREATE TABLE IF NOT EXISTS resident_life_state (
    person_id TEXT PRIMARY KEY,
    household_json TEXT NOT NULL DEFAULT '{}',
    work_json TEXT NOT NULL DEFAULT '{}',
    money_json TEXT NOT NULL DEFAULT '{}',
    health_json TEXT NOT NULL DEFAULT '{}',
    home_json TEXT NOT NULL DEFAULT '{}',
    ties_json TEXT NOT NULL DEFAULT '[]',
    hopes_json TEXT NOT NULL DEFAULT '[]',
    fears_json TEXT NOT NULL DEFAULT '[]',
    themes_json TEXT NOT NULL DEFAULT '[]',
    anchor_text TEXT NOT NULL DEFAULT '',
    quiet_until TEXT,
    updated_at TEXT NOT NULL,
    updated_event_seq INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS resident_life_turns (
    turn_id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    other_person_id TEXT,
    kind TEXT NOT NULL,
    domain TEXT NOT NULL,
    status TEXT NOT NULL,
    caused_by_turn_id TEXT,
    caused_by_reason TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    resolve_due_at TEXT,
    resolved_at TEXT,
    resolution_kind TEXT NOT NULL DEFAULT '',
    resolution_summary TEXT NOT NULL DEFAULT '',
    facts_json TEXT NOT NULL,
    sealed_secret_fact_id TEXT,
    created_event_seq INTEGER NOT NULL,
    updated_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_resident_life_turns_person ON resident_life_turns(person_id, status);
CREATE INDEX IF NOT EXISTS idx_resident_life_turns_other ON resident_life_turns(other_person_id, status);

CREATE TABLE IF NOT EXISTS life_turn_shared (
    player_id TEXT NOT NULL,
    turn_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    closeness_tier TEXT NOT NULL,
    shared_at TEXT NOT NULL,
    shared_event_seq INTEGER NOT NULL,
    PRIMARY KEY (player_id, turn_id, closeness_tier)
);

CREATE INDEX IF NOT EXISTS idx_life_turn_shared_player ON life_turn_shared(player_id, person_id);

CREATE TABLE IF NOT EXISTS person_player_answers (
    id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    player_id TEXT NOT NULL DEFAULT '',
    request_id TEXT,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at TEXT NOT NULL,
    created_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_person_player_answers_person ON person_player_answers(person_id);
CREATE INDEX IF NOT EXISTS idx_person_player_answers_player ON person_player_answers(player_id, person_id);

CREATE TABLE IF NOT EXISTS person_exchanges (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    player_said TEXT NOT NULL DEFAULT '',
    npc_said TEXT NOT NULL DEFAULT '',
    act TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    place_id TEXT NOT NULL DEFAULT '',
    sim_time TEXT NOT NULL,
    created_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_person_exchanges_pair ON person_exchanges(player_id, person_id, created_event_seq);

CREATE TABLE IF NOT EXISTS place_notices (
    place_id TEXT NOT NULL,
    notice_key TEXT NOT NULL,
    text TEXT NOT NULL,
    source_request_id TEXT,
    updated_at TEXT NOT NULL,
    updated_event_seq INTEGER NOT NULL,
    PRIMARY KEY (place_id, notice_key)
);

CREATE TABLE IF NOT EXISTS player_items (
    player_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    label TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    source_person_id TEXT,
    source_request_id TEXT,
    granted_at TEXT NOT NULL,
    created_event_seq INTEGER NOT NULL,
    PRIMARY KEY (player_id, item_id)
);

CREATE TABLE IF NOT EXISTS thread_flags (
    flag TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_event_seq INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS thread_remarks (
    id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    text TEXT NOT NULL,
    topics_json TEXT NOT NULL DEFAULT '[]',
    target_player_id TEXT,
    spoken_at TEXT,
    spoken_to_player_id TEXT,
    created_at TEXT NOT NULL,
    created_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_thread_remarks_person ON thread_remarks(person_id, spoken_at);

CREATE TABLE IF NOT EXISTS thread_remark_seen (
    remark_id TEXT NOT NULL,
    player_id TEXT NOT NULL,
    spoken_at TEXT NOT NULL,
    PRIMARY KEY (remark_id, player_id)
);

CREATE TABLE IF NOT EXISTS met_people (
    player_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    met_at TEXT NOT NULL,
    PRIMARY KEY (player_id, person_id)
);

CREATE TABLE IF NOT EXISTS pointed_leads (
    observer_id TEXT NOT NULL,
    lead_key TEXT NOT NULL,
    PRIMARY KEY (observer_id, lead_key)
);

CREATE TABLE IF NOT EXISTS conversation_topics (
    player_id TEXT NOT NULL,
    npc_id TEXT NOT NULL,
    topic_key TEXT NOT NULL,
    delivered_at TEXT NOT NULL,
    place_id TEXT NOT NULL DEFAULT '',
    times_delivered INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (player_id, npc_id, topic_key)
);

CREATE TABLE IF NOT EXISTS conversation_refusals (
    player_id TEXT NOT NULL,
    npc_id TEXT NOT NULL,
    offer_key TEXT NOT NULL,
    refused_at TEXT NOT NULL,
    PRIMARY KEY (player_id, npc_id, offer_key)
);

CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id TEXT NOT NULL,
    days_json TEXT NOT NULL,
    from_minute INTEGER NOT NULL,
    to_minute INTEGER NOT NULL,
    location_id TEXT NOT NULL,
    activity TEXT NOT NULL,
    seen_as TEXT
);

CREATE INDEX IF NOT EXISTS idx_schedules_person ON schedules(person_id);

CREATE TABLE IF NOT EXISTS relationships (
    person_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    trust INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'acquaintance',
    note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (person_id, target_id)
);

CREATE TABLE IF NOT EXISTS ships (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    ship_kind TEXT NOT NULL,
    berth_place_id TEXT,
    status TEXT NOT NULL,
    captain_id TEXT,
    berths INTEGER NOT NULL DEFAULT 0,
    berths_json TEXT NOT NULL DEFAULT '[]',
    required_crew INTEGER NOT NULL DEFAULT 0,
    crew_ids_json TEXT NOT NULL DEFAULT '[]',
    outbound_manifest_json TEXT NOT NULL DEFAULT '[]',
    route_json TEXT NOT NULL DEFAULT '{}',
    departure_conditions_json TEXT NOT NULL DEFAULT '{}',
    destination TEXT,
    voyage_hours INTEGER NOT NULL DEFAULT 0,
    departed_at TEXT,
    expected_return_at TEXT,
    condition TEXT NOT NULL DEFAULT 'nominal',
    outcome TEXT,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS ship_timetable (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id TEXT NOT NULL,
    route_name TEXT NOT NULL,
    destination TEXT NOT NULL,
    cycle_hours INTEGER NOT NULL,
    in_dock_hours INTEGER NOT NULL,
    first_departure_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS facts (
    id TEXT PRIMARY KEY,
    opaque_ref TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'world',
    visibility TEXT NOT NULL,
    subject_id TEXT,
    situation_id TEXT,
    about_json TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL,
    is_true INTEGER NOT NULL DEFAULT 1,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_event_seq INTEGER NOT NULL,
    updated_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_facts_visibility ON facts(visibility);
CREATE INDEX IF NOT EXISTS idx_facts_situation ON facts(situation_id);
CREATE INDEX IF NOT EXISTS idx_facts_subject ON facts(subject_id);
CREATE INDEX IF NOT EXISTS idx_facts_opaque_ref ON facts(opaque_ref);

CREATE TABLE IF NOT EXISTS knowledge_claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id TEXT NOT NULL,
    fact_id TEXT NOT NULL,
    belief TEXT NOT NULL,
    belief_bool INTEGER,
    confidence TEXT NOT NULL DEFAULT 'certain',
    is_accurate INTEGER NOT NULL DEFAULT 1,
    source_type TEXT NOT NULL,
    source_detail TEXT NOT NULL DEFAULT '',
    source_person_id TEXT,
    keep_source_private INTEGER NOT NULL DEFAULT 0,
    willing_when_json TEXT,
    source_event_seq INTEGER NOT NULL,
    learned_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_claims_person ON knowledge_claims(person_id);
CREATE INDEX IF NOT EXISTS idx_claims_fact ON knowledge_claims(fact_id);
CREATE INDEX IF NOT EXISTS idx_claims_person_fact ON knowledge_claims(person_id, fact_id);

CREATE TABLE IF NOT EXISTS attributes (
    subject_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    updated_event_seq INTEGER NOT NULL,
    PRIMARY KEY (subject_id, key)
);

CREATE TABLE IF NOT EXISTS obligations (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    contract_id TEXT,
    job_id TEXT,
    payer_id TEXT NOT NULL,
    payee_id TEXT NOT NULL,
    estate_owner_id TEXT,
    amount INTEGER NOT NULL,
    paid_amount INTEGER NOT NULL DEFAULT 0,
    due_kind TEXT NOT NULL DEFAULT 'manual',
    due_ship_id TEXT,
    due_at TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    reason TEXT NOT NULL DEFAULT '',
    situation_id TEXT,
    debt_id TEXT,
    created_at TEXT NOT NULL,
    settled_at TEXT,
    created_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_obligations_contract ON obligations(contract_id);
CREATE INDEX IF NOT EXISTS idx_obligations_ship ON obligations(due_ship_id, status);
CREATE INDEX IF NOT EXISTS idx_obligations_payer ON obligations(payer_id, status);
CREATE INDEX IF NOT EXISTS idx_obligations_payee ON obligations(payee_id, status);

CREATE TABLE IF NOT EXISTS debts (
    id TEXT PRIMARY KEY,
    debtor_account_id TEXT NOT NULL,
    creditor_account_id TEXT NOT NULL,
    principal INTEGER NOT NULL,
    remaining INTEGER NOT NULL,
    interest_pct REAL NOT NULL DEFAULT 0.0,
    reason TEXT NOT NULL,
    due_at TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    situation_id TEXT,
    contract_id TEXT,
    created_event_seq INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS contracts (
    id TEXT PRIMARY KEY,
    contract_type TEXT NOT NULL,
    title TEXT NOT NULL,
    proposer_id TEXT NOT NULL,
    counterparty_id TEXT NOT NULL,
    parties_json TEXT NOT NULL DEFAULT '[]',
    payee_account_id TEXT,
    hold_account_id TEXT,
    subject_id TEXT,
    situation_id TEXT,
    contingent_on_ship_id TEXT,
    amount INTEGER NOT NULL DEFAULT 0,
    interest_pct REAL NOT NULL DEFAULT 0.0,
    repayment_rate REAL NOT NULL DEFAULT 1.0,
    loss_recorded INTEGER NOT NULL DEFAULT 0,
    contributors_json TEXT NOT NULL DEFAULT '[]',
    due_at TEXT,
    expires_at TEXT,
    condition_text TEXT NOT NULL DEFAULT '',
    terms_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'offered',
    signed_by_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    signed_at TEXT,
    ended_at TEXT,
    created_event_seq INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS hold_deposits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hold_account_id TEXT NOT NULL,
    depositor_account_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_hold_deposits_acc ON hold_deposits(hold_account_id);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    employer_id TEXT NOT NULL,
    location_id TEXT NOT NULL,
    pay INTEGER NOT NULL,
    duration_hours INTEGER NOT NULL DEFAULT 4,
    minutes_worked INTEGER NOT NULL DEFAULT 0,
    job_kind TEXT NOT NULL DEFAULT 'shift',
    repeatable INTEGER NOT NULL DEFAULT 0,
    meal_included INTEGER NOT NULL DEFAULT 0,
    partial_pay INTEGER NOT NULL DEFAULT 0,
    slot TEXT,
    max_per_day INTEGER NOT NULL DEFAULT 1,
    completed_today_count INTEGER NOT NULL DEFAULT 0,
    open_hours_required INTEGER NOT NULL DEFAULT 0,
    events_json TEXT NOT NULL DEFAULT '[]',
    skill_id TEXT,
    difficulty INTEGER NOT NULL DEFAULT 1,
    requires_json TEXT NOT NULL DEFAULT '{}',
    last_completed_day TEXT,
    due_at TEXT,
    destination_place_id TEXT,
    recipient_id TEXT,
    subject_id TEXT,
    situation_id TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    holder_id TEXT,
    notes TEXT NOT NULL DEFAULT '',
    outcome_note TEXT NOT NULL DEFAULT '',
    created_event_seq INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS promises (
    id TEXT PRIMARY KEY,
    promiser_id TEXT NOT NULL,
    promisee_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    due_at TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    created_event_seq INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY,
    action_type TEXT NOT NULL,
    proposer_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    params_json TEXT NOT NULL,
    improvised INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    by_player_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    created_event_seq INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS situations (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'general',
    status TEXT NOT NULL DEFAULT 'active',
    resolved INTEGER NOT NULL DEFAULT 0,
    resolved_outcome TEXT,
    resolved_summary TEXT NOT NULL DEFAULT '',
    seed INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    bindings_json TEXT NOT NULL DEFAULT '{}',
    vars_json TEXT NOT NULL DEFAULT '{}',
    fired_rules_json TEXT NOT NULL DEFAULT '[]',
    template_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS traces (
    id TEXT PRIMARY KEY,
    situation_id TEXT,
    place_id TEXT,
    person_id TEXT,
    channel TEXT NOT NULL DEFAULT 'notice',
    visibility TEXT NOT NULL DEFAULT 'public',
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    reveals_fact_id TEXT,
    min_trust INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    created_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_traces_place ON traces(place_id);
CREATE INDEX IF NOT EXISTS idx_traces_person ON traces(person_id);
CREATE INDEX IF NOT EXISTS idx_traces_situation ON traces(situation_id);

CREATE TABLE IF NOT EXISTS due_events (
    id TEXT PRIMARY KEY,
    due_time TEXT NOT NULL,
    priority INTEGER NOT NULL,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    needs_player_decision INTEGER NOT NULL DEFAULT 0,
    decision_reason TEXT,
    situation_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
);

CREATE INDEX IF NOT EXISTS idx_due_events_order ON due_events(status, due_time, priority, id);

CREATE TABLE IF NOT EXISTS person_skills (
    person_id TEXT NOT NULL,
    skill_id TEXT NOT NULL,
    level REAL NOT NULL DEFAULT 0.0,
    peak_level REAL NOT NULL DEFAULT 0.0,
    floor_level REAL NOT NULL DEFAULT 0.0,
    practice_count INTEGER NOT NULL DEFAULT 0,
    last_practiced_at TEXT,
    PRIMARY KEY (person_id, skill_id)
);

CREATE TABLE IF NOT EXISTS certificates (
    id TEXT PRIMARY KEY,
    certificate_id TEXT NOT NULL,
    holder_id TEXT NOT NULL,
    card_number TEXT NOT NULL,
    issuer_place_id TEXT NOT NULL,
    examiner_id TEXT,
    issued_at TEXT NOT NULL,
    expires_at TEXT,
    status TEXT NOT NULL DEFAULT 'valid'
);

CREATE INDEX IF NOT EXISTS idx_certificates_holder ON certificates(holder_id, certificate_id);

CREATE TABLE IF NOT EXISTS course_enrollments (
    id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'enrolled',
    drills_done INTEGER NOT NULL DEFAULT 0,
    drills_required INTEGER NOT NULL DEFAULT 0,
    last_drill_day TEXT,
    exam_attempts INTEGER NOT NULL DEFAULT 0,
    last_exam_note TEXT NOT NULL DEFAULT '',
    enrolled_at TEXT NOT NULL,
    completed_at TEXT,
    fee_paid INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_course_enrollments_person ON course_enrollments(person_id, course_id);

CREATE TABLE IF NOT EXISTS apprenticeships (
    id TEXT PRIMARY KEY,
    master_id TEXT NOT NULL,
    apprentice_id TEXT NOT NULL,
    skill_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    reason_kind TEXT NOT NULL DEFAULT 'trust',
    fee_paid INTEGER NOT NULL DEFAULT 0,
    sessions_done INTEGER NOT NULL DEFAULT 0,
    last_session_day TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    owed_note TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_apprenticeships_apprentice ON apprenticeships(apprentice_id, status);
CREATE INDEX IF NOT EXISTS idx_apprenticeships_master ON apprenticeships(master_id, status);

CREATE TABLE IF NOT EXISTS person_references (
    id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    issuer_id TEXT NOT NULL,
    skill_id TEXT,
    job_id TEXT,
    note TEXT NOT NULL DEFAULT '',
    issued_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_person_references_person ON person_references(person_id);

CREATE TABLE IF NOT EXISTS shift_event_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    seen_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_shift_event_history_lookup ON shift_event_history(person_id, job_id, seen_at);

CREATE TABLE IF NOT EXISTS salvage_yard_log (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    lot_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    pay INTEGER NOT NULL DEFAULT 0,
    completed_at TEXT NOT NULL,
    event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_salvage_yard_log_player ON salvage_yard_log(player_id, completed_at);

CREATE TABLE IF NOT EXISTS salvage_tickets (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    wreck_id TEXT NOT NULL,
    docket TEXT NOT NULL DEFAULT '',
    price_paid INTEGER NOT NULL DEFAULT 0,
    blind_bid INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'inspected',
    bought_at TEXT NOT NULL,
    used_at TEXT,
    event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_salvage_tickets_player ON salvage_tickets(player_id, wreck_id);

CREATE TABLE IF NOT EXISTS salvage_runs (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    wreck_id TEXT NOT NULL,
    captain_id TEXT NOT NULL,
    role TEXT NOT NULL,
    share_pct INTEGER NOT NULL DEFAULT 20,
    status TEXT NOT NULL DEFAULT 'active',
    started_at TEXT NOT NULL,
    ended_at TEXT,
    inspected_json TEXT NOT NULL DEFAULT '[]',
    worked_json TEXT NOT NULL DEFAULT '{}',
    warnings_json TEXT NOT NULL DEFAULT '{}',
    findings_json TEXT NOT NULL DEFAULT '{}',
    haul_value INTEGER NOT NULL DEFAULT 0,
    water_tonnes INTEGER NOT NULL DEFAULT 0,
    damage_scrip INTEGER NOT NULL DEFAULT 0,
    suit_damaged INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    updated_event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_salvage_runs_player ON salvage_runs(player_id, status);

CREATE TABLE IF NOT EXISTS salvage_findings (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    wreck_id TEXT NOT NULL,
    find_id TEXT NOT NULL,
    choice_id TEXT NOT NULL,
    choice_kind TEXT NOT NULL DEFAULT '',
    payout_scrip INTEGER NOT NULL DEFAULT 0,
    record_note TEXT NOT NULL DEFAULT '',
    resolved_at TEXT NOT NULL,
    event_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_salvage_findings_wreck ON salvage_findings(wreck_id, player_id);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection configured for deterministic, crash-safe single-file storage."""
    path_str = str(db_path)
    is_memory = path_str == ":memory:"
    if not is_memory:
        Path(path_str).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path_str, timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys = ON")
    if not is_memory:
        # WAL + FULL guarantees every confirmed command survives power/OS crashes without silent loss,
        # while avoiding redundant journal rewrites. Checkpoint on close keeps single-file copies complete.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = FULL")
    return conn


def close_connection(conn: sqlite3.Connection) -> None:
    """Checkpoint WAL into the main save file before closing when no external reader holds it busy."""
    try:
        db_list = conn.execute("PRAGMA database_list").fetchall()
        has_file = any(row["file"] for row in db_list)
        if has_file and not conn.in_transaction:
            row = conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            busy = int(row[0]) if row is not None else 1
            if not busy:
                conn.execute("PRAGMA busy_timeout = 200")
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.Error:
        pass
    finally:
        conn.close()


def _ddl_statements(sql_script: str) -> list[str]:
    """Split a DDL script into individual statements to run inside a single transaction."""
    stmts: list[str] = []
    buf: list[str] = []
    for line in sql_script.splitlines():
        buf.append(line)
        joined = "\n".join(buf)
        if sqlite3.complete_statement(joined):
            cleaned = joined.strip()
            if cleaned:
                stmts.append(cleaned)
            buf = []
    tail = "\n".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


def _ensure_column_migrations(conn: sqlite3.Connection) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(people)").fetchall()}
    if "life_json" not in cols:
        conn.execute("ALTER TABLE people ADD COLUMN life_json TEXT NOT NULL DEFAULT '{}'")
    if "requests_json" not in cols:
        conn.execute("ALTER TABLE people ADD COLUMN requests_json TEXT NOT NULL DEFAULT '[]'")
    det_cols = {r["name"] for r in conn.execute("PRAGMA table_info(person_details)").fetchall()}
    if "player_id" not in det_cols:
        conn.execute("ALTER TABLE person_details ADD COLUMN player_id TEXT NOT NULL DEFAULT ''")
    ans_cols = {r["name"] for r in conn.execute("PRAGMA table_info(person_player_answers)").fetchall()}
    if "player_id" not in ans_cols:
        conn.execute("ALTER TABLE person_player_answers ADD COLUMN player_id TEXT NOT NULL DEFAULT ''")
    rem_cols = {r["name"] for r in conn.execute("PRAGMA table_info(thread_remarks)").fetchall()}
    if "target_player_id" not in rem_cols:
        conn.execute("ALTER TABLE thread_remarks ADD COLUMN target_player_id TEXT")
    job_cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
    if "partial_pay" not in job_cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN partial_pay INTEGER NOT NULL DEFAULT 0")


def init_schema(conn: sqlite3.Connection) -> None:
    """Create both event log tables and derived state tables inside a single transaction (1 disk sync)."""
    all_stmts = _ddl_statements(EVENT_LOG_SCHEMA) + _ddl_statements(DERIVED_SCHEMA)
    if conn.in_transaction:
        for stmt in all_stmts:
            conn.execute(stmt)
        _ensure_column_migrations(conn)
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        for stmt in all_stmts:
            conn.execute(stmt)
        _ensure_column_migrations(conn)
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def reset_derived_tables(conn: sqlite3.Connection) -> None:
    """Clear all derived tables in reverse FK dependency order inside a transaction.

    Never uses executescript() (which implicitly commits), so a failed rebuild
    rolls back cleanly without leaving half-rebuilt state.
    """
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    # Child tables first so deletion succeeds with PRAGMA foreign_keys = ON.
    delete_order = [
        "salvage_findings",
        "salvage_runs",
        "salvage_tickets",
        "salvage_yard_log",
        "shift_event_history",
        "person_references",
        "apprenticeships",
        "course_enrollments",
        "certificates",
        "person_skills",
        "due_events",
        "traces",
        "situations",
        "proposals",
        "promises",
        "jobs",
        "hold_deposits",
        "contracts",
        "debts",
        "obligations",
        "attributes",
        "knowledge_claims",
        "facts",
        "ship_timetable",
        "ships",
        "relationships",
        "schedules",
        "conversation_refusals",
        "conversation_topics",
        "pointed_leads",
        "met_people",
        "thread_remark_seen",
        "thread_remarks",
        "thread_flags",
        "player_items",
        "place_notices",
        "person_exchanges",
        "person_player_answers",
        "life_turn_shared",
        "resident_life_turns",
        "resident_life_state",
        "player_request_log",
        "person_requests",
        "person_details",
        "common_knowledge",
        "people",
        "ledger_lines",
        "ledger_entries",
        "accounts",
        "routes",
        "places",
        "state_meta",
    ]
    for table in delete_order:
        conn.execute(f"DELETE FROM {table}")
    # Reset AUTOINCREMENT sequences for derived tables only (keep events sequence intact).
    has_seq = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'"
    ).fetchone()
    if has_seq is not None:
        conn.execute("DELETE FROM sqlite_sequence WHERE name != 'events'")


def snapshot_derived_state(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    """Return a deterministic snapshot of all derived tables for equality verification."""
    snap: dict[str, list[dict]] = {}
    for table in DERIVED_TABLES:
        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        if not cols:
            snap[table] = []
            continue
        order_clause = ", ".join(cols)
        rows = conn.execute(f"SELECT * FROM {table} ORDER BY {order_clause}").fetchall()
        snap[table] = [dict(r) for r in rows]
    return snap
