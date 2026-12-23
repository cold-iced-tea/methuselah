"""Per-test scratch directory helper keeping all temp saves outside /tmp."""

from __future__ import annotations

import os
import re
import shutil
import uuid
from pathlib import Path

_SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def get_scratch_root(namespace: str = "tests") -> Path:
    """Return a scratch root directory strictly outside /tmp."""
    override = os.environ.get("METHUSELAH_TEST_SCRATCH")
    if override:
        base = Path(override).expanduser().resolve()
        root = base / namespace if namespace else base
    else:
        root = Path.home() / ".cache" / "agent-targets" / "methuselah-work" / namespace
    if str(root) == "/tmp" or str(root).startswith("/tmp/"):
        raise RuntimeError(f"Refusing to place scratch files under /tmp: {root}")
    root.mkdir(parents=True, exist_ok=True)
    return root


def make_test_scratch(test_id: str, namespace: str = "tests") -> Path:
    """Create a unique per-test scratch folder that cannot collide under parallel execution."""
    root = get_scratch_root(namespace)
    short = _SAFE_RE.sub("-", test_id.split(".")[-1]).strip("-") or "test"
    path = root / f"{short}-p{os.getpid()}-{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def cleanup_scratch(path: Path | None) -> None:
    """Remove a per-test scratch folder unless METHUSELAH_KEEP_SCRATCH is set."""
    if path is None:
        return
    if os.environ.get("METHUSELAH_KEEP_SCRATCH", "").lower() in {"1", "true", "yes"}:
        return
    shutil.rmtree(path, ignore_errors=True)
