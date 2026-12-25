"""Loader and validator for data/society/calibration.json (stdlib only)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

CALIBRATION_PATH = Path(__file__).resolve().parents[2] / "data" / "society" / "calibration_v2.json"
CALIBRATION_V1_PATH = Path(__file__).resolve().parents[2] / "data" / "society" / "calibration.json"
VALID_STATUSES = frozenset({"sourced", "derived", "guess"})


def _is_entry(obj: Any) -> bool:
    return (
        isinstance(obj, dict)
        and "value" in obj
        and "unit" in obj
        and "low" in obj
        and "high" in obj
        and "source" in obj
        and "status" in obj
    )


def validate_calibration(data: dict[str, Any]) -> None:
    """Validate that every leaf entry has value, unit, low, high, source, status."""
    count = 0

    def walk(node: Any, path: str) -> None:
        nonlocal count
        if _is_entry(node):
            st = node["status"]
            if st not in VALID_STATUSES:
                raise ValueError(f"Calibration {path}: invalid status {st!r} (expected one of {sorted(VALID_STATUSES)})")
            if st == "sourced" and ("http://" not in str(node["source"]) and "https://" not in str(node["source"])):
                raise ValueError(f"Calibration {path}: 'sourced' entries must include an opened URL and quote")
            if not str(node["unit"]).strip():
                raise ValueError(f"Calibration {path}: empty unit")
            if not str(node["source"]).strip():
                raise ValueError(f"Calibration {path}: empty source")
            count += 1
            return
        if isinstance(node, dict):
            for k, v in node.items():
                if path == "" and k in ("schema", "description"):
                    continue
                walk(v, f"{path}.{k}" if path else k)
        else:
            raise ValueError(f"Calibration {path}: unexpected leaf {node!r}")

    walk(data, "")
    if count == 0:
        raise ValueError("Calibration file contains zero entries")


@lru_cache(maxsize=4)
def load_calibration(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path is not None else CALIBRATION_PATH
    data = json.loads(p.read_text(encoding="utf-8"))
    validate_calibration(data)
    return data


def val(section: str, key: str, path: str | Path | None = None) -> Any:
    return load_calibration(path)[section][key]["value"]


def subval(section: str, name: str, key: str, path: str | Path | None = None) -> Any:
    return load_calibration(path)[section][name][key]["value"]
