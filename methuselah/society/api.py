"""Public boundary for the living station simulation.

Matches docs/living-station.md exactly:
    class Station:
        Station.new(seed: int, residents: int, start: str) -> Station
        advance(minutes: int) -> None
        snapshot() -> dict
        person(id) -> dict | None
        events_since(seq: int, limit: int = 200) -> list[dict]
        save(path) -> None
        Station.load(path) -> Station
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .engine import DEFAULT_START, Simulation
from .groups import DEFAULT_INDIVIDUALS


class Station:
    """Thin public facade over Simulation matching the agreed boundary."""

    def __init__(self, sim: Simulation) -> None:
        self._sim = sim

    @classmethod
    def new(cls, seed: int, residents: int = DEFAULT_INDIVIDUALS, start: str = DEFAULT_START) -> "Station":
        return cls(Simulation.new(seed=seed, residents=residents, start=start))

    def advance(self, minutes: int) -> None:
        self._sim.advance(minutes)

    def snapshot(self) -> dict[str, Any]:
        return self._sim.snapshot()

    def person(self, id: str) -> dict[str, Any] | None:
        return self._sim.person(id)

    def events_since(self, seq: int, limit: int = 200) -> list[dict[str, Any]]:
        return self._sim.events_since(seq, limit=limit)

    def save(self, path: str | Path) -> None:
        self._sim.save(path)

    @classmethod
    def load(cls, path: str | Path) -> "Station":
        return cls(Simulation.load(path))
