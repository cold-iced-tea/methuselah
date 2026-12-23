#!/usr/bin/env python3
"""Parallel acceptance test runner with a one-screen summary.

Usage:
    python3 -m tests.acceptance.run                 # run against `python3 -m methuselah`
    python3 -m tests.acceptance.run --stub          # run against internal stub engine
    python3 -m tests.acceptance.run --fast-only     # run fast suites only
    python3 -m tests.acceptance.run --slow-only     # run split slow campaign suites in parallel
    python3 -m tests.acceptance.run --workers 6     # control parallel worker count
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
from pathlib import Path
from typing import Any

ACCEPTANCE_DIR = Path(__file__).resolve().parent
REPO_ROOT = ACCEPTANCE_DIR.parent.parent


def discover_modules(*, fast_only: bool = False, slow_only: bool = False) -> list[str]:
    mods: list[str] = []
    for fp in sorted(ACCEPTANCE_DIR.glob("test_*.py")):
        name = fp.stem
        is_slow = name.startswith("test_slow_")
        if fast_only and is_slow:
            continue
        if slow_only and not is_slow:
            continue
        mods.append(name)
    return mods


def run_worker_module(module_name: str) -> dict[str, Any]:
    """Run one unittest module in-process and return structured JSON stats."""
    start = time.monotonic()
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromName(f"tests.acceptance.{module_name}")
    buf = io.StringIO()
    runner = unittest.TextTestRunner(stream=buf, verbosity=0)
    result = runner.run(suite)
    elapsed = time.monotonic() - start

    failures = [
        {"test": test.id().split(".")[-1], "trace": tb}
        for test, tb in result.failures
    ]
    errors = [
        {"test": test.id().split(".")[-1], "trace": tb}
        for test, tb in result.errors
    ]
    skipped = [
        {"test": test.id().split(".")[-1], "reason": reason}
        for test, reason in result.skipped
    ]
    passed = result.testsRun - len(failures) - len(errors) - len(skipped)
    return {
        "module": module_name,
        "tier": "slow" if module_name.startswith("test_slow_") else "fast",
        "tests": result.testsRun,
        "passed": passed,
        "failed": len(failures),
        "errors": len(errors),
        "skipped": len(skipped),
        "elapsed": round(elapsed, 2),
        "ok": result.wasSuccessful(),
        "failures": failures,
        "errors_detail": errors,
        "skipped_detail": skipped,
    }


def spawn_module_subprocess(module_name: str, env: dict[str, str]) -> dict[str, Any]:
    cmd = [sys.executable, "-m", "tests.acceptance.run", "--_worker", module_name]
    start = time.monotonic()
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    elapsed = round(time.monotonic() - start, 2)
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        return {
            "module": module_name,
            "tier": "slow" if module_name.startswith("test_slow_") else "fast",
            "tests": 0,
            "passed": 0,
            "failed": 0,
            "errors": 1,
            "skipped": 0,
            "elapsed": elapsed,
            "ok": False,
            "failures": [],
            "errors_detail": [{"test": module_name, "trace": proc.stderr or proc.stdout or f"exit {proc.returncode}"}],
            "skipped_detail": [],
        }


def print_one_screen_summary(
    results: list[dict[str, Any]],
    *,
    engine_label: str,
    workers: int,
    wall_seconds: float,
    verbose: bool,
) -> None:
    # Order fast suites first, then slow campaign shards.
    ordered = sorted(results, key=lambda r: (0 if r["tier"] == "fast" else 1, r["module"]))

    total_tests = sum(r["tests"] for r in ordered)
    total_pass = sum(r["passed"] for r in ordered)
    total_fail = sum(r["failed"] for r in ordered)
    total_err = sum(r["errors"] for r in ordered)
    total_skip = sum(r["skipped"] for r in ordered)
    all_ok = all(r["ok"] for r in ordered) and total_tests > 0

    verdict = "PASS" if all_ok else "FAIL"
    print(f"Methuselah Acceptance Suite  [{verdict}]  engine={engine_label}  workers={workers}  wall={wall_seconds:.1f}s")
    print("-" * 86)
    print(f"{'Suite':<38} {'Tier':<5} {'Tests':>5} {'Pass':>5} {'Fail':>5} {'Err':>4} {'Skip':>4} {'Time':>6}  Status")
    print("-" * 86)
    for r in ordered:
        short = r["module"].removeprefix("test_")
        status = "PASS" if r["ok"] else "FAIL"
        print(
            f"{short:<38} {r['tier']:<5} {r['tests']:>5} {r['passed']:>5} "
            f"{r['failed']:>5} {r['errors']:>4} {r['skipped']:>4} {r['elapsed']:>5.1f}s  {status}"
        )
    print("-" * 86)
    print(
        f"{'TOTAL':<38} {'all':<5} {total_tests:>5} {total_pass:>5} "
        f"{total_fail:>5} {total_err:>4} {total_skip:>4} {wall_seconds:>5.1f}s  {verdict}"
    )

    if not all_ok:
        print("\nFailures / Errors:")
        for r in ordered:
            for item in r["failures"] + r["errors_detail"]:
                first_line = item["trace"].strip().splitlines()[-1] if item["trace"].strip() else "failed"
                print(f"  - {r['module']}.{item['test']}: {first_line}")
                if verbose:
                    print(item["trace"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Methuselah acceptance tests in parallel.")
    parser.add_argument("--stub", action="store_true", help="Run against tests/acceptance/stub_engine.py")
    parser.add_argument("--engine", type=str, default=None, help="Explicit engine command (e.g. 'python3 -m methuselah')")
    parser.add_argument("--fast-only", action="store_true", help="Run only fast suites")
    parser.add_argument("--slow-only", action="store_true", help="Run only slow campaign suites")
    parser.add_argument("--workers", type=int, default=min(12, os.cpu_count() or 8), help="Parallel worker count")
    parser.add_argument("-v", "--verbose", action="store_true", help="Print full tracebacks for failures")
    parser.add_argument("--_worker", type=str, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args._worker:
        stats = run_worker_module(args._worker)
        print(json.dumps(stats))
        return 0 if stats["ok"] else 1

    env = dict(os.environ)
    if args.engine:
        env["METHUSELAH_ENGINE_CMD"] = args.engine
        env.pop("METHUSELAH_USE_STUB", None)
        engine_label = args.engine
    elif args.stub or env.get("METHUSELAH_USE_STUB", "").lower() in {"1", "true", "yes"}:
        env["METHUSELAH_USE_STUB"] = "1"
        env.pop("METHUSELAH_ENGINE_CMD", None)
        engine_label = "stub_engine"
    else:
        engine_label = env.get("METHUSELAH_ENGINE_CMD", "python3 -m methuselah")

    modules = discover_modules(fast_only=args.fast_only, slow_only=args.slow_only)
    if not modules:
        print("No acceptance test modules found.", file=sys.stderr)
        return 1

    workers = max(1, min(args.workers, len(modules)))
    wall_start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda m: spawn_module_subprocess(m, env), modules))
    wall_seconds = time.monotonic() - wall_start

    print_one_screen_summary(
        results,
        engine_label=engine_label,
        workers=workers,
        wall_seconds=wall_seconds,
        verbose=args.verbose,
    )
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
