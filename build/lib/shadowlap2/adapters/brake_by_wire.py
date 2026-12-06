"""Brake-by-wire log adapter (kept from Shadow Lap v1's case).

Reads a CSV with the controller's *deceleration demand* rather than a target
speed, as a brake-by-wire controller would log it:

  t, radar_m, radar_ts, camera_m, camera_ts, wheel_kph, wheel_ts, stopline_m,
  decel_demand_mps2, driver_brake, truth_breach, truth_event

The proposed action for the next tick is converted to a target speed:
  cmd_speed = wheel speed - decel_demand x dt
so a controller that under-brakes (v1's "demand not met") proposes too high a speed.
"""
import csv

NAME = "bbwlog"
PROFILE = "brake_by_wire"
DT = 0.01


def detect(path: str) -> bool:
    if not path.endswith(".csv"):
        return False
    with open(path, encoding="utf-8") as f:
        head = f.readline()
    return "decel_demand_mps2" in head


def _n(x):
    x = (x or "").strip()
    return None if x == "" else float(x)


def to_rows(path: str):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            kph = _n(r.get("wheel_kph"))
            v = None if kph is None else kph / 3.6
            dem = _n(r.get("decel_demand_mps2")) or 0.0
            cmd = max(0.0, (v or 0.0) - dem * DT)
            rows.append({
                "t": _n(r["t"]), "range_a": _n(r.get("radar_m")), "range_a_ts": _n(r.get("radar_ts")),
                "range_b": _n(r.get("camera_m")), "range_b_ts": _n(r.get("camera_ts")),
                "speed": v, "speed_ts": _n(r.get("wheel_ts")), "boundary": _n(r.get("stopline_m")),
                "cmd_speed": cmd, "human_stop": (_n(r.get("driver_brake")) or 0) > 0,
                "truth_breach": int(_n(r.get("truth_breach")) or 0), "truth_event": r.get("truth_event", ""),
            })
    return rows
