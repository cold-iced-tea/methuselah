"""Planted-marker sealed secrecy test across records, boards, traces, refusals, life turns, and salvage.

Plants a unique marker in every sealed/hidden fact and every uninspected salvage wreck secret,
then runs a long randomized multi-day sealed game (moving, talking, reading boards, showing
learned facts to officials, reading salvage filings, probing unshared life turns, and triggering
refusals) and asserts that ZERO unlearned markers ever appear in any output, board line,
public record, trace, or refusal error.
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import random
import shutil
import sqlite3
import unittest

from methuselah import cli as cli_mod
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _cli(save: Path, *args: str) -> tuple[int, dict, str]:
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
        rc = cli_mod.main(["--save", str(save), "--json", *args])
    raw = buf_out.getvalue().strip()
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        parsed = {"raw": raw}
    return rc, parsed, raw + "\n" + buf_err.getvalue()


def _plant_markers_in_content(dst_content: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Copy content/ and plant unique markers into every hidden fact and sealed wreck field.

    Returns:
      fact_markers: {marker_str: fact_id}
      wreck_markers: {marker_str: description}
    """
    shutil.copytree(CONTENT_DIR, dst_content)
    fact_markers: dict[str, str] = {}
    wreck_markers: dict[str, str] = {}

    idx = 0
    facts_dir = dst_content / "facts"
    for fpath in sorted(facts_dir.glob("*.json")):
        data = json.loads(fpath.read_text(encoding="utf-8"))
        entries = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
        changed = False
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            is_hidden = bool(entry.get("hidden")) or str(entry.get("visibility") or "").lower() == "hidden"
            if is_hidden and entry.get("id"):
                idx += 1
                fid = str(entry["id"])
                marker = f"SEALEDFACTMKR{idx:03d}X"
                fact_markers[marker] = fid
                for field in ("statement", "summary", "text"):
                    if isinstance(entry.get(field), str) and entry[field].strip():
                        entry[field] = f"{entry[field]} [{marker}]"
                changed = True
        if changed:
            fpath.write_text(json.dumps(data, indent=2), encoding="utf-8")

    w_idx = 0
    wrecks_dir = dst_content / "salvage" / "wrecks"
    if wrecks_dir.is_dir():
        for wpath in sorted(wrecks_dir.glob("*.json")):
            wdata = json.loads(wpath.read_text(encoding="utf-8"))
            wid = str(wdata.get("id") or wpath.stem)
            st = wdata.get("sealed_truth")
            if isinstance(st, dict):
                for k, v in list(st.items()):
                    if isinstance(v, str) and v.strip():
                        w_idx += 1
                        mk = f"SEALEDWRECKMKR{w_idx:03d}X"
                        wreck_markers[mk] = f"{wid}:sealed_truth.{k}"
                        st[k] = f"{v} [{mk}]"
            for comp in wdata.get("compartments") or []:
                if not isinstance(comp, dict):
                    continue
                cid = str(comp.get("id") or "")
                haz = comp.get("hazard")
                if isinstance(haz, dict):
                    for k in ("tell", "blind_warning", "blind_result", "lethal_result"):
                        if isinstance(haz.get(k), str) and haz[k].strip():
                            w_idx += 1
                            mk = f"SEALEDWRECKMKR{w_idx:03d}X"
                            wreck_markers[mk] = f"{wid}:{cid}:hazard.{k}"
                            haz[k] = f"{haz[k]} [{mk}]"
                hf = comp.get("hidden_find")
                if isinstance(hf, dict):
                    for k in ("title", "discovered_text"):
                        if isinstance(hf.get(k), str) and hf[k].strip():
                            w_idx += 1
                            mk = f"SEALEDWRECKMKR{w_idx:03d}X"
                            wreck_markers[mk] = f"{wid}:{cid}:hidden_find.{k}"
                            hf[k] = f"{hf[k]} [{mk}]"
            wpath.write_text(json.dumps(wdata, indent=2), encoding="utf-8")

    return fact_markers, wreck_markers


def _player_learned_fact_ids(save_path: Path, player_id: str = "kash") -> set[str]:
    conn = sqlite3.connect(save_path)
    try:
        rows = conn.execute(
            """
            SELECT id FROM facts WHERE visibility = 'public'
            UNION
            SELECT fact_id AS id FROM knowledge_claims WHERE person_id = ?
            """,
            (player_id,),
        ).fetchall()
        return {str(r[0]) for r in rows}
    finally:
        conn.close()


class TestPlantedSealedMarkers(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-sealed-markers")
        self.save = self.scratch / "game.db"
        self.marked_content = self.scratch / "content"

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_planted_markers_never_leak_across_long_random_sealed_game(self) -> None:
        """Every sealed fact and uninspected wreck secret marker must never leak into any output, board, record, trace, or refusal."""
        fact_markers, wreck_markers = _plant_markers_in_content(self.marked_content)
        self.assertGreater(len(fact_markers), 5, "Expected multiple hidden facts to be marked")
        self.assertGreater(len(wreck_markers), 10, "Expected multiple salvage wreck secrets to be marked")

        rc, data, raw = _cli(
            self.save,
            "new",
            "--seed",
            "829",
            "--clock",
            "test",
            "--content",
            str(self.marked_content),
            "--player",
            "Kash",
            "--sealed",
        )
        self.assertEqual(rc, 0, data)

        def assert_no_unlearned_marker(label: str, blob: str) -> None:
            learned = _player_learned_fact_ids(self.save)
            for mk, fid in fact_markers.items():
                if fid not in learned:
                    self.assertNotIn(
                        mk,
                        blob,
                        f"UNLEARNED SEALED FACT LEAK ({fid}) during {label}: marker {mk} appeared in output!",
                    )
            for mk, desc in wreck_markers.items():
                self.assertNotIn(
                    mk,
                    blob,
                    f"UNINSPECTED WRECK SECRET LEAK ({desc}) during {label}: marker {mk} appeared in output!",
                )

        assert_no_unlearned_marker("new", raw)

        rng = random.Random(829)
        places = [
            "docks-concourse",
            "claims-exchange",
            "port-office",
            "repair-yard",
            "berths-north",
            "civic-registry",
            "wanjiru-counter",
            "hiring-hall",
            "clinic-spinning-ward",
            "old-company-decks-3",
            "inner-rings-commons",
            "middle-rings-plaza",
        ]
        probe_topics = [
            "hello",
            "Kestrel-4 prospectus",
            "Patient Margin inspection",
            "dock air seal",
            "The Glass Kettle",
            "The Quiet Meridian",
            "The Marigold Seven",
            "work and news",
            "how are you doing lately",
            "emeka death record",
        ]

        # Run a long randomized multi-day game across Ceres (40+ exploration steps + time jumps up to Day 45)
        for step in range(42):
            if step == 0:
                target_place = "claims-exchange"
                _, _, w_raw = _cli(self.save, "wait", "--until", "09:00", "--through")
                assert_no_unlearned_marker("step0:wait", w_raw)
            elif step == 1:
                target_place = "port-office"
            elif step == 2:
                target_place = "repair-yard"
            elif step == 20:
                # Jump ahead 45 days so resident life turns are active and test probing unshared turns!
                _, _, w_raw = _cli(self.save, "wait", "45d", "--through")
                assert_no_unlearned_marker("step20:wait45d", w_raw)
                target_place = rng.choice(places)
            else:
                target_place = rng.choice(places)
                if rng.random() < 0.45:
                    dur = rng.choice(["25m", "45m", "90m", "3h", "6h"])
                    _, _, w_raw = _cli(self.save, "wait", dur, "--through")
                    assert_no_unlearned_marker(f"step{step}:wait({dur})", w_raw)

            _, _, m_raw = _cli(self.save, "move", target_place)
            assert_no_unlearned_marker(f"step{step}:move({target_place})", m_raw)

            # Inspect scene, look, board, people, recap, history, salvage status
            for cmd in (
                ("scene",),
                ("look",),
                ("board",),
                ("board", target_place),
                ("people",),
                ("people", "--all"),
                ("salvage", "status"),
                ("act",),
                ("job", "list"),
                ("appointment", "list"),
            ):
                rc_c, data_c, raw_c = _cli(self.save, *cmd)
                assert_no_unlearned_marker(f"step{step}:{' '.join(cmd)}", raw_c)

            if step % 6 == 0:
                for cmd in (("recap",), ("history",), ("status",)):
                    _, _, raw_c = _cli(self.save, *cmd)
                    assert_no_unlearned_marker(f"step{step}:{' '.join(cmd)}", raw_c)

            # At Claims Exchange, read all three public salvage filings
            if target_place == "claims-exchange" and step < 10:
                for wid in ("glass-kettle", "quiet-meridian", "marigold-seven"):
                    _, _, f_raw = _cli(self.save, "salvage", "filing", wid)
                    assert_no_unlearned_marker(f"step{step}:salvage_filing({wid})", f_raw)

            # Talk to present people and try `show` with public keywords to every present person
            _, sc_data, _ = _cli(self.save, "scene")
            present = (sc_data.get("data") or {}).get("people") or []
            for p_entry in present[:3]:
                pref = str(p_entry.get("ref") or p_entry.get("id") or "")
                if not pref:
                    continue
                topic = "Kestrel-4 prospectus" if (step == 0 and "farid" in str(p_entry.get("name", "")).lower()) else rng.choice(probe_topics)
                _, _, t_raw = _cli(self.save, "talk", pref, "--topic", topic)
                assert_no_unlearned_marker(f"step{step}:talk({pref},{topic})", t_raw)

                # Try showing learned public things (including prospectus and inspection!)
                for q in ("prospectus", "pressurized dock", "inspection", "death"):
                    _, _, sh_raw = _cli(self.save, "show", q, "--to", pref)
                    assert_no_unlearned_marker(f"step{step}:show({q}->{pref})", sh_raw)

            # Probe `why` on unlearned hidden fact IDs (refusal must never leak!)
            if step in (5, 25):
                learned_now = _player_learned_fact_ids(self.save)
                unlearned_fids = [fid for fid in set(fact_markers.values()) if fid not in learned_now]
                for ufid in unlearned_fids[:6]:
                    rc_w, _, w_raw = _cli(self.save, "why", ufid)
                    self.assertNotEqual(rc_w, 0)
                    assert_no_unlearned_marker(f"step{step}:why({ufid})", w_raw)

            # Probe `life choose` on active unshared life turns (refusal must never leak!)
            if step == 21:
                conn = sqlite3.connect(self.save)
                conn.row_factory = sqlite3.Row
                try:
                    trows = conn.execute(
                        "SELECT turn_id, facts_json FROM resident_life_turns WHERE status = 'active'"
                    ).fetchall()
                finally:
                    conn.close()
                for tr in trows:
                    facts = json.loads(tr["facts_json"] or "{}")
                    chs = facts.get("choices") or []
                    if chs:
                        tid = str(tr["turn_id"])
                        cid = str(chs[0]["id"])
                        rc_lc, _, lc_raw = _cli(self.save, "life", "choose", tid, cid)
                        self.assertNotEqual(rc_lc, 0, f"Unshared life turn {tid} should be refused")
                        assert_no_unlearned_marker(f"step21:life_choose({tid})", lc_raw)

        # Final board sweep across all major public boards
        for bplace in ("docks-concourse", "claims-exchange", "port-office", "repair-yard", "civic-registry"):
            _, _, b_raw = _cli(self.save, "board", bplace)
            assert_no_unlearned_marker(f"final_board({bplace})", b_raw)

    def test_showing_only_dock_air_inspection_never_leaks_unlearned_yard_quote(self) -> None:
        """Showing dock-air inspection without knowing the yard quote must not leak '1,900 scrip' onto the Repair Yard board or captain dialogue."""
        rc, d, _ = _cli(
            self.save,
            "new",
            "--seed",
            "830",
            "--clock",
            "test",
            "--content",
            str(CONTENT_DIR),
            "--player",
            "Kash",
            "--sealed",
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(_cli(self.save, "talk", "tunde-bhatt", "--topic", "berth patient margin")[0], 0)
        self.assertEqual(_cli(self.save, "wait", "--until", "08:00", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "move", "port-office")[0], 0)
        rc_a, da, _ = _cli(self.save, "act", "inspection")
        self.assertEqual(rc_a, 0, da)
        self.assertEqual(_cli(self.save, "confirm", da["data"]["proposal_id"], "--by-player", "Yes")[0], 0)

        # Show ONLY the dock-air inspection to Tomas Vermeer (never visited Repair Yard, never learned 1,900 quote!)
        rc_s, ds, raw_s = _cli(self.save, "show", "pressurized dock inspection", "--to", "tomas-vermeer")
        self.assertEqual(rc_s, 0, ds)
        self.assertNotIn("1,900", raw_s)
        self.assertNotIn("yard chalk", raw_s.lower())

        # Also confront Captain Oyelaran at Berth 14 with ONLY the dock-air inspection (playcheck3 s301 T28 leak!)
        self.assertEqual(_cli(self.save, "move", "berth-14")[0], 0)
        rc_c, dc, raw_c = _cli(self.save, "show", "pressurized dock inspection", "--to", "captain-oyelaran")
        self.assertEqual(rc_c, 0, dc)
        for forbidden in ("yard chalk", "1,900", "nineteen hundred", "yard seal quote"):
            self.assertNotIn(forbidden, raw_c.lower(), f"Confrontation leaked unlearned '{forbidden}': {raw_c}")
        rc_t, dt, raw_t = _cli(self.save, "talk", "captain-oyelaran", "--topic", "dock air inspection")
        self.assertEqual(rc_t, 0, dt)
        for forbidden in ("yard chalk", "1,900", "nineteen hundred", "yard quote"):
            self.assertNotIn(forbidden, raw_t.lower(), f"Captain talk leaked unlearned '{forbidden}': {raw_t}")

        # Advance 9 hours so all delayed public record stages fire
        self.assertEqual(_cli(self.save, "wait", "9h", "--through")[0], 0)
        for place in ("docks-concourse", "repair-yard", "port-office", "claims-exchange"):
            _, _, b_raw = _cli(self.save, "board", place)
            self.assertNotIn("1,900", b_raw, f"Unlearned yard quote '1,900' leaked onto {place} board!")
            self.assertNotIn("yard chalk", b_raw.lower(), f"Unlearned 'yard chalk' leaked onto {place} board!")


if __name__ == "__main__":
    unittest.main()
