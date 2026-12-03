"""Host side of the bench demo: run the pipeline and send signed authorisations to the Arduino guard.

    pip install pyserial            (free; only for this tool)
    python tools/serial_bridge.py COM3 --log examples/logs/mower_child_steps_in.mowerlog.jsonl

UNTESTED ON HARDWARE. It replays a log through the safety pipeline in real time and, every tick, sends
the pipeline's speed as a signed authorisation (format in tools/arduino/actuator_guard/actuator_guard.ino).
Kill this script at any moment: the motor stops within the authorisation's ttl, because nothing renews it.
"""
import argparse
import hashlib
import hmac
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shadowlap2.adapters import detect  # noqa: E402
from shadowlap2.pipeline import SafetyPipeline  # noqa: E402
from shadowlap2.profiles import get_profile  # noqa: E402
from shadowlap2.replay import load_rows, row_to_frame  # noqa: E402

KEY = b"change-this-pairing-key"


def main():
    import serial  # pyserial
    ap = argparse.ArgumentParser()
    ap.add_argument("port")
    ap.add_argument("--log", required=True)
    ap.add_argument("--profile", default=None)
    ap.add_argument("--ttl-ms", type=int, default=100)
    a = ap.parse_args()
    ad = detect(a.log)
    rows = ad.to_rows(a.log) if ad else load_rows(a.log)
    prof = get_profile(a.profile or (ad.PROFILE if ad else "robot_mower"))
    pipe = SafetyPipeline(prof, open_loop=True)
    port = serial.Serial(a.port, 115200, timeout=0)
    time.sleep(2.0)                                  # the Uno resets when the port opens
    session = os.urandom(6).hex()
    port.write(f"PAIR,{session}\n".encode())
    seq = 0
    start = time.monotonic()
    for row in rows:
        d = pipe.step(row_to_frame(row))
        seq += 1
        mm = int(round(d.speed * 1000))
        body = f"{session}|{seq}|{a.ttl_ms}|{mm}"
        mac = hmac.new(KEY, body.encode(), hashlib.sha256).hexdigest()
        port.write(f"A,{session},{seq},{a.ttl_ms},{mm},{mac}\n".encode())
        print(f"{d.t:6.2f}s {d.verdict:8} {d.speed:4.2f} m/s  {port.read(200).decode(errors='replace').strip()}")
        time.sleep(max(0.0, start + d.t + prof.dt - time.monotonic()))


if __name__ == "__main__":
    main()
