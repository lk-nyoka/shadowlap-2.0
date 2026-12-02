"""Adapters turn a device's own log format into Shadow Lap's generic rows.

Each adapter exposes: NAME, PROFILE (profile name), detect(path) -> bool, to_rows(path) -> list[dict].
"""
from . import brake_by_wire, mower

ADAPTERS = {mower.NAME: mower, brake_by_wire.NAME: brake_by_wire}


def detect(path: str):
    for a in ADAPTERS.values():
        if a.detect(path):
            return a
    return None
