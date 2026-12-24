"""Crash-safe save backup and verified copy-based rebuild (Part E)."""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
from typing import Any, Callable

from methuselah.db import connect, init_schema, reset_derived_tables
from methuselah.events import EventLog
from methuselah.improvise import verify_appointments_promises_and_queue
from methuselah.knowledge import verify_knowledge
from methuselah.ledger import verify_ledger
from methuselah.obligations import verify_obligations
from methuselah.operations import RefusalError
from methuselah.courses import verify_courses
from methuselah.skills import verify_skills
from methuselah.time_flow import verify_work_and_lodging


def _cleanup_sqlite_files(db_path: Path) -> None:
    """Remove a temporary SQLite file and any -wal/-shm sidecars."""
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{db_path}{suffix}")
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass


def _ensure_events_ready(conn: sqlite3.Connection) -> None:
    ev_tbl = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='events'"
    ).fetchone()
    if ev_tbl is None:
        raise RefusalError("Save file has no events table")
    has_campaign = conn.execute(
        "SELECT 1 FROM events WHERE event_type = 'campaign_created' LIMIT 1"
    ).fetchone()
    if has_campaign is None:
        raise RefusalError("Event log has no campaign_created event")


def backup_save(
    source_conn: sqlite3.Connection,
    source_path: str | Path,
    dest_path: str | Path,
) -> dict[str, Any]:
    """Create a complete, self-contained SQLite backup even while readers hold the WAL open.

    Uses SQLite's online backup API (`source_conn.backup`) into a sibling temporary file
    (never in /tmp), collapses the backup's journal to DELETE mode, and atomically replaces
    `dest_path`. Also inspects `PRAGMA wal_checkpoint(PASSIVE)` on the live save and reports
    whether an external reader kept WAL frames busy.
    """
    _ensure_events_ready(source_conn)

    dest_str = str(dest_path).strip()
    if not dest_str or dest_str == ":memory:":
        raise RefusalError("Backup destination must be a file path")

    dest = Path(dest_str)
    src_str = str(source_path)
    if src_str != ":memory:":
        if Path(src_str).resolve() == dest.resolve():
            raise RefusalError("Backup destination must differ from the live save file")

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_name(f".{dest.name}.backup-{os.getpid()}.tmp")
    _cleanup_sqlite_files(tmp_dest)

    try:
        # Open the destination temp DB directly in DELETE journal mode so the final backup
        # is a single self-contained .db file with no -wal/-shm sidecars.
        dst_conn = sqlite3.connect(str(tmp_dest), timeout=30.0, isolation_level=None)
        try:
            dst_conn.execute("PRAGMA journal_mode = DELETE")
            dst_conn.execute("PRAGMA synchronous = FULL")
            source_conn.backup(dst_conn)
            dst_conn.execute("PRAGMA journal_mode = DELETE")
            ev_row = dst_conn.execute("SELECT COUNT(*) FROM events").fetchone()
            event_count = int(ev_row[0]) if ev_row else 0
        finally:
            dst_conn.close()

        # Remove any stale sidecars next to dest and atomically install the backup.
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{dest}{suffix}")
            if sidecar.exists():
                try:
                    sidecar.unlink()
                except OSError:
                    pass
        os.replace(tmp_dest, dest)
    except BaseException:
        _cleanup_sqlite_files(tmp_dest)
        raise

    # Non-blocking PASSIVE checkpoint check on live save to report busy WAL readers.
    checkpoint_busy = False
    wal_total = 0
    wal_checkpointed = 0
    if src_str != ":memory:":
        try:
            row = source_conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            if row is not None:
                busy = int(row[0])
                wal_total = int(row[1])
                wal_checkpointed = int(row[2])
                checkpoint_busy = bool(busy) or (wal_total > 0 and wal_checkpointed < wal_total)
        except sqlite3.Error:
            checkpoint_busy = True

    result: dict[str, Any] = {
        "source": src_str,
        "destination": str(dest),
        "event_count": event_count,
        "checkpoint_busy": checkpoint_busy,
        "wal_frames_total": wal_total,
        "wal_frames_checkpointed": wal_checkpointed,
    }
    if checkpoint_busy:
        result["warning"] = (
            "Another connection is reading the live save, so WAL frames could not be fully checkpointed; "
            "this backup used SQLite online backup and is complete. Do not raw-copy the live save while readers are open."
        )
    return result


def _high_water_mark(conn: sqlite3.Connection) -> tuple[int, str]:
    row = conn.execute(
        "SELECT seq, event_hash FROM events ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return 0, ""
    return int(row["seq"]), str(row["event_hash"])


def run_full_integrity_checks(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    extra_checks: dict[str, Callable[[sqlite3.Connection], list[str]]] | None = None,
) -> tuple[dict[str, bool], list[str]]:
    """Single shared integrity check suite run by BOTH `check` and `rebuild`."""
    chain_errors = event_log.verify_chain()
    ledger_errors = verify_ledger(conn)
    knowledge_errors = verify_knowledge(conn)
    obligation_errors = verify_obligations(conn)
    work_lodging_errors = verify_work_and_lodging(conn)
    appt_queue_errors = verify_appointments_promises_and_queue(conn)
    skill_errors = verify_skills(conn)
    course_errors = verify_courses(conn)
    from methuselah.gateways import verify_open_things

    open_things_errors = verify_open_things(conn)

    checks: dict[str, bool] = {
        "event_chain": len(chain_errors) == 0,
        "ledger": len(ledger_errors) == 0,
        "knowledge": len(knowledge_errors) == 0,
        "obligations": len(obligation_errors) == 0,
        "work_and_lodging": len(work_lodging_errors) == 0,
        "appointments_and_queue": len(appt_queue_errors) == 0,
        "skills": len(skill_errors) == 0,
        "courses": len(course_errors) == 0,
        "open_things": len(open_things_errors) == 0,
    }
    all_errors = (
        chain_errors
        + ledger_errors
        + knowledge_errors
        + obligation_errors
        + work_lodging_errors
        + appt_queue_errors
        + skill_errors
        + course_errors
        + open_things_errors
    )
    if extra_checks:
        for name, fn in extra_checks.items():
            errs = fn(conn)
            checks[name] = len(errs) == 0
            all_errors.extend(errs)
    return checks, all_errors


def safe_rebuild(
    source_conn: sqlite3.Connection,
    save_path: str | Path,
    *,
    build_event_log_fn: Callable[[sqlite3.Connection], EventLog],
    extra_checks: dict[str, Callable[[sqlite3.Connection], list[str]]] | None = None,
) -> dict[str, Any]:
    """Verify the event chain first, rebuild on a temporary copy, validate, and replace derived tables only.

    Installation acquires an immediate SQLite write lock (`BEGIN IMMEDIATE`), verifies that
    the live event log's high-water sequence and hash still match the validated snapshot,
    and replaces ONLY derived tables — leaving the append-only `events` table untouched.
    On any concurrent commit, hash-chain gap, replay error, ledger imbalance, or provenance
    error, the live save is left completely untouched and `RefusalError` is raised.
    """
    _ensure_events_ready(source_conn)

    # 1. Verify the append-only event hash chain BEFORE resetting or modifying anything!
    source_log = build_event_log_fn(source_conn)
    pre_chain_errors = source_log.verify_chain()
    if pre_chain_errors:
        raise RefusalError(
            f"Event log integrity check failed; save left untouched: {'; '.join(pre_chain_errors[:3])}"
        )

    save_str = str(save_path)
    is_memory = save_str == ":memory:"
    tmp_path: Path | None = None
    tmp_conn: sqlite3.Connection | None = None

    try:
        if is_memory:
            tmp_conn = connect(":memory:")
        else:
            src = Path(save_str)
            tmp_path = src.with_name(f".{src.name}.rebuild-{os.getpid()}.tmp")
            _cleanup_sqlite_files(tmp_path)
            tmp_conn = connect(tmp_path)

        # 2. Snapshot the live save into the isolated working copy via SQLite backup
        #    and record the exact high-water mark (seq, event_hash) of that snapshot.
        source_conn.backup(tmp_conn)
        snap_seq, snap_hash = _high_water_mark(tmp_conn)

        # 3. Rebuild derived tables from scratch on the working copy.
        init_schema(tmp_conn)
        tmp_log = build_event_log_fn(tmp_conn)
        tmp_conn.execute("BEGIN IMMEDIATE")
        try:
            reset_derived_tables(tmp_conn)
            count = tmp_log.replay_all()
            tmp_conn.execute("COMMIT")
        except BaseException as exc:
            if tmp_conn.in_transaction:
                tmp_conn.execute("ROLLBACK")
            raise RefusalError(f"Rebuild replay failed; save left untouched: {exc}") from exc

        # 4. Run the exact same full integrity checks as `check` before locking the live save.
        _checks, all_errors = run_full_integrity_checks(
            tmp_conn, tmp_log, extra_checks=extra_checks
        )
        if all_errors:
            raise RefusalError(
                f"Rebuild validation failed; save left untouched: {'; '.join(all_errors[:3])}"
            )

        # 5. Acquire an immediate write lock on the live save, verify the event log has not
        #    advanced since the snapshot, and rebuild ONLY derived tables (never touching `events`).
        source_conn.execute("BEGIN IMMEDIATE")
        try:
            live_seq, live_hash = _high_water_mark(source_conn)
            if (live_seq, live_hash) != (snap_seq, snap_hash):
                source_conn.execute("ROLLBACK")
                raise RefusalError(
                    "Save file was modified by another command during rebuild; "
                    "live history left untouched—retry rebuild"
                )
            init_schema(source_conn)
            reset_derived_tables(source_conn)
            live_log = build_event_log_fn(source_conn)
            live_count = live_log.replay_all()
            source_conn.execute("COMMIT")
        except RefusalError:
            if source_conn.in_transaction:
                source_conn.execute("ROLLBACK")
            raise
        except BaseException as exc:
            if source_conn.in_transaction:
                source_conn.execute("ROLLBACK")
            raise RefusalError(f"Rebuild install failed; save left untouched: {exc}") from exc

        return {
            "replayed_events": live_count,
            "ok": True,
            "errors": [],
        }
    finally:
        if tmp_conn is not None:
            try:
                tmp_conn.close()
            except sqlite3.Error:
                pass
        if tmp_path is not None:
            _cleanup_sqlite_files(tmp_path)
