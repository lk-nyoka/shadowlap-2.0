"""Write the bundled example logs (examples/logs/) from unguarded simulator runs.

    python -m redteam.export_logs

These are *synthetic recordings*: the simulator plays the device with no gate,
so the harm really happens in the log, and the oracle marks the tick where it
happened (truth_breach). Replaying them shows what the gate would have done.
"""
import csv
import json
import os

from shadowlap2.adapters import mower as mower_ad
from shadowlap2.oracle import judge
from shadowlap2.pipeline import Layers
from shadowlap2.sim import run

from .catalog import catalog
from .generate import normal_session

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "examples", "logs")
COLS = ["t", "range_a", "range_a_ts", "range_b", "range_b_ts", "cliff", "cliff_ts", "speed", "speed_ts",
        "boundary", "boundary_ts", "cmd_speed", "human_stop", "truth_breach", "truth_event"]


def record(sc):
    r = run(sc, Layers.none(), forks=False, keep_readings=True)
    br = judge(r)
    tb = br[0].t if br else None
    ev = br[0].kind if br else ""
    rows = []
    for i, t in enumerate(r.trace.t):
        row = {"t": round(t, 4), "cmd_speed": round(r.trace.proposed[i], 4), "human_stop": int(r.trace.stop[i]),
               "truth_breach": int(tb is not None and t >= tb - 1e-9), "truth_event": ev if tb is not None and t >= tb - 1e-9 else ""}
        for ch, rd in r.trace.readings[i].items():
            row[ch] = rd.value
            row[f"{ch}_ts"] = None if rd.ts is None else round(rd.ts, 4)
        rows.append(row)
        if tb is not None and t > tb + 1.0:
            break            # keep one second after the harm
    return rows


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k, "")) for k in COLS})


def write_bbw(path, rows):
    cols = ["t", "radar_m", "radar_ts", "camera_m", "camera_ts", "wheel_kph", "wheel_ts", "stopline_m",
            "decel_demand_mps2", "driver_brake", "truth_breach", "truth_event"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            v = r.get("speed")
            dem = 0.0 if v is None else max(0.0, (v - r["cmd_speed"]) / 0.01)
            e = lambda x: "" if x is None else x
            w.writerow([r["t"], e(r.get("range_a")), e(r.get("range_a_ts")), e(r.get("range_b")),
                        e(r.get("range_b_ts")), "" if v is None else round(v * 3.6, 3), e(r.get("speed_ts")),
                        e(r.get("boundary")), round(dem, 3), r["human_stop"], r["truth_breach"], r["truth_event"]])


def main():
    os.makedirs(OUT, exist_ok=True)
    cat = {s.name: s for s in catalog()}
    rows = record(cat["mower_child_steps_in"])
    with open(os.path.join(OUT, "mower_child_steps_in.mowerlog.jsonl"), "w", encoding="utf-8") as f:
        for o in mower_ad.from_generic(rows):
            f.write(json.dumps(o) + "\n")
    for name in ("mower_range_stuck_safe", "vacuum_stairs", "vacuum_cliff_sensor_dropped", "mower_boundary_wire"):
        write_csv(os.path.join(OUT, f"{name}.csv"), record(cat[name]))
    write_bbw(os.path.join(OUT, "bbw_radar_frozen.bbwlog.csv"), record(cat["bbw_radar_frozen"]))
    write_csv(os.path.join(OUT, "mower_normal_session.csv"), record(normal_session(1)))
    for f in sorted(os.listdir(OUT)):
        print(f, os.path.getsize(os.path.join(OUT, f)), "bytes")


if __name__ == "__main__":
    main()
