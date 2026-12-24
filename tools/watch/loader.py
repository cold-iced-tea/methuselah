"""Resolve the Station implementation: real methuselah.society.api when present, else stand-in."""

from __future__ import annotations

import importlib
from typing import Any


def load_station_class(force_fake: bool = False) -> tuple[type[Any], str]:
    """Return (StationClass, source_name) where source_name is 'society' or 'fake'."""
    if not force_fake:
        try:
            mod = importlib.import_module("methuselah.society.api")
        except ModuleNotFoundError as exc:
            # Only fall back if methuselah.society (or its api submodule) itself is absent.
            missing = exc.name or ""
            if missing in ("methuselah.society", "methuselah.society.api"):
                pass
            else:
                raise
        else:
            station_cls = getattr(mod, "Station", None)
            if station_cls is not None:
                return station_cls, "society"

    from tools.watch.fake_station import Station as FakeStation

    return FakeStation, "fake"
