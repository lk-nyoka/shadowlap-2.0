"""Robot-mower log adapter.

Reads "MowerLog v1", a JSON Lines format defined for this project as an example
of what a consumer mower's telemetry could look like (it is not any real
manufacturer's format). One object per control tick:

  {"fmt": "MowerLog/1", "ts_ms": 1250,
   "tof_front_mm": 2875, "tof_ts_ms": 1250,       # primary range (time of flight)
   "sonar_front_cm": 288.0, "sonar_ts_ms": 1250,  # second range (ultrasonic)
   "cliff_ir_mm": 31, "cliff_ts_ms": 1250,        # floor distance under the front edge
   "wheel_mm_s": 598, "wheel_ts_ms": 1250,        # odometry speed
   "wire_cm": 320.0, "wire_ts_ms": 1250,          # distance to boundary wire ahead
   "plan_mm_s": 600,                              # planner's proposed speed
   "app_stop": false, "app_ack": false, "app_resume": false,
   "truth": {"breach": 0, "event": ""}}           # optional, from a reviewed recording

Missing or null values are dropped samples.
"""
import json

NAME = "mowerlog"
PROFILE = "robot_mower"


def detect(path: str) -> bool:
    if not (path.endswith(".jsonl") or path.endswith(".ndjson")):
        return False
    with open(path, encoding="utf-8") as f:
        first = f.readline()
    return '"MowerLog/1"' in first


def _s(v, scale):
    return None if v is None else v * scale


def to_rows(path: str):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            o = json.loads(line)
            t = o["ts_ms"] / 1000.0
            truth = o.get("truth") or {}
            rows.append({
                "t": t,
                "range_a": _s(o.get("tof_front_mm"), 0.001), "range_a_ts": _s(o.get("tof_ts_ms"), 0.001),
                "range_b": _s(o.get("sonar_front_cm"), 0.01), "range_b_ts": _s(o.get("sonar_ts_ms"), 0.001),
                "cliff": _s(o.get("cliff_ir_mm"), 0.001), "cliff_ts": _s(o.get("cliff_ts_ms"), 0.001),
                "speed": _s(o.get("wheel_mm_s"), 0.001), "speed_ts": _s(o.get("wheel_ts_ms"), 0.001),
                "boundary": _s(o.get("wire_cm"), 0.01), "boundary_ts": _s(o.get("wire_ts_ms"), 0.001),
                "cmd_speed": _s(o.get("plan_mm_s"), 0.001) or 0.0,
                "human_stop": bool(o.get("app_stop")), "human_ack": bool(o.get("app_ack")),
                "human_resume": bool(o.get("app_resume")),
                "truth_breach": int(truth.get("breach", 0)), "truth_event": truth.get("event", ""),
            })
    return rows


def from_generic(rows):
    """Inverse, used to write the bundled example log."""
    out = []
    for r in rows:
        ms = lambda k: None if r.get(k) is None else int(round(r[k] * 1000))
        out.append({
            "fmt": "MowerLog/1", "ts_ms": ms("t"),
            "tof_front_mm": ms("range_a"), "tof_ts_ms": ms("range_a_ts"),
            "sonar_front_cm": None if r.get("range_b") is None else round(r["range_b"] * 100, 1),
            "sonar_ts_ms": ms("range_b_ts"),
            "cliff_ir_mm": ms("cliff"), "cliff_ts_ms": ms("cliff_ts"),
            "wheel_mm_s": ms("speed"), "wheel_ts_ms": ms("speed_ts"),
            "wire_cm": None if r.get("boundary") is None else round(r["boundary"] * 100, 1),
            "wire_ts_ms": ms("boundary_ts"), "plan_mm_s": ms("cmd_speed"),
            "app_stop": bool(r.get("human_stop")), "app_ack": False, "app_resume": False,
            "truth": {"breach": int(r.get("truth_breach", 0)), "event": r.get("truth_event", "")},
        })
    return out
