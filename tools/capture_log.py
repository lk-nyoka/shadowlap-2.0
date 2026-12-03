"""Capture the range logger's serial output and write a Shadow Lap generic CSV log.

    pip install pyserial            (free; only for this tool)
    python tools/capture_log.py COM3 my_real_log.csv --seconds 600 --speed 0.3
    python tools/capture_log.py COM3 bench.csv --seconds 60 --label static_0.50 --append

--label tags every row with the protocol step (see docs/HARDWARE-PATH.md); --append adds to an existing
file and continues its clock, so one CSV holds the whole session. tools/log_stats.py summarises it.

The sensor sits still on a bench, so the device's own speed is unknown: --speed writes a declared
constant stand-in for both the measured and the proposed speed. The range column is real sensor data
(real noise, real dropouts, a stuck reading if you cause one); the motion is not.
Replay with the bench profile, which knows the speed column is a stand-in:
    python -m shadowlap2 replay my_real_log.csv --profile bench_range
"""
import argparse
import csv
import os
import time


def main():
    import serial
    ap = argparse.ArgumentParser()
    ap.add_argument("port")
    ap.add_argument("out")
    ap.add_argument("--seconds", type=float, default=600)
    ap.add_argument("--speed", type=float, default=0.3)
    ap.add_argument("--label", default="")
    ap.add_argument("--append", action="store_true")
    a = ap.parse_args()
    s = serial.Serial(a.port, 115200, timeout=1)
    t_end = time.time() + a.seconds
    offset = 0.0
    appending = a.append and os.path.exists(a.out) and os.path.getsize(a.out) > 0
    if appending:
        with open(a.out, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        offset = (float(rows[-1]["t"]) + 1.0) if rows else 0.0
    with open(a.out, "a" if appending else "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not appending:
            w.writerow(["t", "range_a", "range_a_ts", "speed", "speed_ts", "cmd_speed", "label"])
        t0 = None
        while time.time() < t_end:
            line = s.readline().decode(errors="replace").strip()
            if not line or line.startswith("t_ms"):
                continue
            ms, _, mm = line.partition(",")
            t0 = t0 if t0 is not None else int(ms)
            t = round(offset + (int(ms) - t0) / 1000.0, 3)
            r = "" if not mm else round(min(4.0, float(mm) / 1000.0), 3)
            w.writerow([t, r, t, a.speed, t, a.speed, a.label])
    print("wrote", a.out)


if __name__ == "__main__":
    main()
