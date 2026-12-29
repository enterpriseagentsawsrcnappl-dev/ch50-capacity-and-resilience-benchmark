"""Demo data: synthetic principals. No real platform, customer or session data."""

from __future__ import annotations

from app.store import Store

PRINCIPALS = [
    {"id": "perf-01", "role": "perf_engineer", "name": "Synthetic performance engineer"},
    {"id": "sre-01", "role": "sre", "name": "Synthetic SRE"},
    {"id": "cap-01", "role": "capacity_planner", "name": "Synthetic capacity planner"},
]


def seed(store: Store) -> None:
    if store.list("principal"):
        return
    for principal in PRINCIPALS:
        store.put("principal", principal)
