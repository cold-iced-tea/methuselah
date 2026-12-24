#!/usr/bin/env python3
"""Unified parallel test runner for Methuselah (unit, regression, acceptance, content validator).

Usage:
    python3 -m tests.run                      # run everything in parallel shards
    python3 -m tests.run --workers 6          # override worker cap
    python3 -m tests.run --only unit          # run selected categories only
    python3 -m tests.run --verbose            # include full tracebacks on failures
"""

from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import os
import subprocess
import sys
import time
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent

# Modules whose individual test methods run as separate shards for balanced wall time.
METHOD_SHARDED_MODULES = {
    "tests.unit.test_casting",
    "tests.unit.test_engine_invariants",
    "tests.unit.test_fifth_additions",
    "tests.unit.test_skills_and_courses",
    "tests.unit.test_visibility",
    "tests.regression.test_full_engine_situations_and_recast",
    "tests.regression.test_full_engine_attempts_and_time",
    "tests.regression.test_full_engine_secrets_and_authority",
    "tests.acceptance.test_fifth_additions",
    "tests.acceptance.test_money_contracts_and_death",
    "tests.acceptance.test_situations_and_determinism",
    "tests.acceptance.test_actions_attempts_and_first_hour",
    "tests.acceptance.test_refusals_and_concurrency",
}

# Approximate scheduling priority (higher = scheduled earlier for LPT bin packing).
PRIORITY_HINTS: tuple[tuple[str, int], ...] = (
    ("test_slow_campaign_determinism", 100),
    ("test_slow_campaign_integrity", 95),
    ("test_slow_campaign_memory", 90),
    ("test_slow_wait_equivalence", 85),
    ("test_casting", 80),
    ("test_full_12", 75),
    ("test_full_10", 70),
    ("test_fifth_additions", 65),
    ("test_engine_invariants", 60),
    ("test_money_contracts_and_death", 55),
    ("test_situations_and_determinism", 50),
    ("test_refusals_and_concurrency", 45),
    ("test_actions_attempts_and_first_hour", 40),
)


@dataclass(frozen=True)
class ShardSpec:
    category: str       # validator | unit | regression | acceptance
    module: str         # dotted module name or "tools/validate_content.py"
    target: str         # dotted unittest target (module or module.Class.method) or script path
    kind: str           # "unittest" | "validator"
    priority: int


def default_worker_cap() -> int:
    """Sensible default worker cap for a machine shared by multiple agents."""
    env_val = os.environ.get("METHUSELAH_TEST_WORKERS")
    if env_val:
        try:
            return max(1, int(env_val))
        except ValueError:
            pass
    cpus = os.cpu_count() or 4
    return max(2, min(10, (cpus * 5) // 8))


def _shard_priority(target: str) -> int:
    for needle, prio in PRIORITY_HINTS:
        if needle in target:
            return prio
    return 20


def _iter_test_ids(suite: unittest.TestSuite) -> list[str]:
    ids: list[str] = []
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            ids.extend(_iter_test_ids(item))
        else:
            ids.append(item.id())
    return ids


def discover_shards(categories: set[str]) -> list[ShardSpec]:
    shards: list[ShardSpec] = []

    if "validator" in categories:
        shards.append(
            ShardSpec(
                category="validator",
                module="tools/validate_content.py",
                target="tools/validate_content.py",
                kind="validator",
                priority=30,
            )
        )

    loader = unittest.TestLoader()
    for cat in ("unit", "regression", "acceptance"):
        if cat not in categories:
            continue
        cat_dir = TESTS_DIR / cat
        if not cat_dir.is_dir():
            continue
        for fp in sorted(cat_dir.glob("test_*.py")):
            mod_name = f"tests.{cat}.{fp.stem}"
            if mod_name in METHOD_SHARDED_MODULES:
                suite = loader.loadTestsFromName(mod_name)
                for tid in _iter_test_ids(suite):
                    shards.append(
                        ShardSpec(
                            category=cat,
                            module=mod_name,
                            target=tid,
                            kind="unittest",
                            priority=_shard_priority(tid),
                        )
                    )
            else:
                shards.append(
                    ShardSpec(
                        category=cat,
                        module=mod_name,
                        target=mod_name,
                        kind="unittest",
                        priority=_shard_priority(mod_name),
                    )
                )

    # Longest-processing-time-first ordering minimizes tail latency.
    shards.sort(key=lambda s: (-s.priority, s.category, s.target))
    return shards


def run_unittest_worker(target: str) -> dict[str, Any]:
    start = time.monotonic()
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromName(target)
    buf = io.StringIO()
    runner = unittest.TextTestRunner(stream=buf, verbosity=0)
    result = runner.run(suite)
    elapsed = round(time.monotonic() - start, 2)

    failures = [{"test": t.id(), "trace": tb} for t, tb in result.failures]
    errors = [{"test": t.id(), "trace": tb} for t, tb in result.errors]
    skipped = [{"test": t.id(), "reason": reason} for t, reason in result.skipped]
    passed = result.testsRun - len(failures) - len(errors) - len(skipped)
    return {
        "target": target,
        "tests": result.testsRun,
        "passed": passed,
        "failed": len(failures),
        "errors": len(errors),
        "skipped": len(skipped),
        "elapsed": elapsed,
        "ok": result.wasSuccessful() and result.testsRun > 0,
        "failures": failures,
        "errors_detail": errors,
    }


def execute_shard(shard: ShardSpec, env: dict[str, str]) -> dict[str, Any]:
    start = time.monotonic()
    if shard.kind == "validator":
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / shard.target)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
        )
        elapsed = round(time.monotonic() - start, 2)
        ok = proc.returncode == 0
        fail_trace = (proc.stdout + "\n" + proc.stderr).strip()
        return {
            "category": shard.category,
            "module": shard.module,
            "target": shard.target,
            "tests": 1,
            "passed": 1 if ok else 0,
            "failed": 0 if ok else 1,
            "errors": 0,
            "skipped": 0,
            "elapsed": elapsed,
            "ok": ok,
            "failures": [] if ok else [{"test": shard.target, "trace": fail_trace or f"exit {proc.returncode}"}],
            "errors_detail": [],
        }

    proc = subprocess.run(
        [sys.executable, "-m", "tests.run", "--_worker", shard.target],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    elapsed = round(time.monotonic() - start, 2)
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        data["category"] = shard.category
        data["module"] = shard.module
        return data
    except Exception:
        return {
            "category": shard.category,
            "module": shard.module,
            "target": shard.target,
            "tests": 0,
            "passed": 0,
            "failed": 0,
            "errors": 1,
            "skipped": 0,
            "elapsed": elapsed,
            "ok": False,
            "failures": [],
            "errors_detail": [
                {"test": shard.target, "trace": (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()}
            ],
        }


def print_one_screen_summary(
    shard_results: list[dict[str, Any]],
    *,
    workers: int,
    wall_seconds: float,
    verbose: bool,
) -> None:
    # Roll up method shards by (category, module) so the summary stays compact and one-screen.
    by_mod: dict[tuple[str, str], dict[str, Any]] = {}
    for r in shard_results:
        key = (r["category"], r["module"])
        agg = by_mod.setdefault(
            key,
            {
                "category": r["category"],
                "module": r["module"],
                "shards": 0,
                "tests": 0,
                "passed": 0,
                "failed": 0,
                "errors": 0,
                "skipped": 0,
                "max_shard_s": 0.0,
                "cpu_s": 0.0,
                "ok": True,
                "failures": [],
                "errors_detail": [],
            },
        )
        agg["shards"] += 1
        agg["tests"] += r["tests"]
        agg["passed"] += r["passed"]
        agg["failed"] += r["failed"]
        agg["errors"] += r["errors"]
        agg["skipped"] += r["skipped"]
        agg["max_shard_s"] = max(agg["max_shard_s"], float(r["elapsed"]))
        agg["cpu_s"] += float(r["elapsed"])
        agg["ok"] = agg["ok"] and bool(r["ok"])
        agg["failures"].extend(r["failures"])
        agg["errors_detail"].extend(r["errors_detail"])

    cat_order = {"validator": 0, "unit": 1, "regression": 2, "acceptance": 3}
    rows = sorted(by_mod.values(), key=lambda x: (cat_order.get(x["category"], 9), x["module"]))

    total_tests = sum(r["tests"] for r in rows)
    total_pass = sum(r["passed"] for r in rows)
    total_fail = sum(r["failed"] for r in rows)
    total_err = sum(r["errors"] for r in rows)
    total_skip = sum(r["skipped"] for r in rows)
    total_cpu = sum(r["cpu_s"] for r in rows)
    all_ok = all(r["ok"] for r in rows) and total_tests > 0
    verdict = "PASS" if all_ok else "FAIL"

    print(
        f"Methuselah Unified Suite [{verdict}]  workers={workers}  shards={len(shard_results)}  "
        f"wall={wall_seconds:.1f}s  work={total_cpu:.1f}s"
    )
    print("-" * 92)
    print(f"{'Category':<10} {'Suite':<38} {'Shd':>3} {'Tests':>5} {'Pass':>5} {'Fail':>4} {'Err':>3} {'Max':>6}  Status")
    print("-" * 92)
    for r in rows:
        if r["category"] == "validator":
            label = Path(r["module"]).stem
        else:
            label = r["module"].split(".")[-1].removeprefix("test_")
        status = "PASS" if r["ok"] else "FAIL"
        print(
            f"{r['category']:<10} {label:<38} {r['shards']:>3} {r['tests']:>5} "
            f"{r['passed']:>5} {r['failed']:>4} {r['errors']:>3} {r['max_shard_s']:>5.1f}s  {status}"
        )
    print("-" * 92)
    print(
        f"{'TOTAL':<10} {'all suites':<38} {len(shard_results):>3} {total_tests:>5} "
        f"{total_pass:>5} {total_fail:>4} {total_err:>3} {wall_seconds:>5.1f}s  {verdict}"
        + (f"  (skip={total_skip})" if total_skip else "")
    )

    if not all_ok:
        failed_items = []
        for r in rows:
            for item in r["failures"] + r["errors_detail"]:
                failed_items.append((r["category"], item))
        print(f"\nFailures / Errors ({len(failed_items)}):")
        for cat, item in failed_items:
            tshort = item["test"].split(".")[-1]
            last = item["trace"].strip().splitlines()[-1] if item["trace"].strip() else "failed"
            print(f"  [{cat}] {tshort}: {last[:110]}")
            if verbose:
                print(item["trace"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run all Methuselah test suites and content validator in parallel.")
    parser.add_argument(
        "--only",
        action="append",
        choices=["validator", "unit", "regression", "acceptance"],
        help="Run only specified category (repeatable).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=default_worker_cap(),
        help=f"Parallel worker cap (default: {default_worker_cap()}).",
    )
    parser.add_argument("--stub", action="store_true", help="Run acceptance tests against internal stub_engine.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Print full tracebacks for failures.")
    parser.add_argument("--_worker", type=str, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args._worker:
        stats = run_unittest_worker(args._worker)
        print(json.dumps(stats))
        return 0 if stats["ok"] else 1

    env = dict(os.environ)
    if args.stub:
        env["METHUSELAH_USE_STUB"] = "1"
        env.pop("METHUSELAH_ENGINE_CMD", None)

    categories = set(args.only) if args.only else {"validator", "unit", "regression", "acceptance"}
    shards = discover_shards(categories)
    if not shards:
        print("No tests or validators discovered.", file=sys.stderr)
        return 1

    workers = max(1, min(args.workers, len(shards)))
    wall_start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda s: execute_shard(s, env), shards))
    wall_seconds = time.monotonic() - wall_start

    print_one_screen_summary(results, workers=workers, wall_seconds=wall_seconds, verbose=args.verbose)
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
