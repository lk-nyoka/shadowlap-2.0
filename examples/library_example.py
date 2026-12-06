"""Use Shadow Lap from your own code: pip install git+https://github.com/lk-nyoka/shadowlap-2.0

A planner keeps asking for 0.6 m/s towards a chair 2.5 m ahead. The gate lets the mower drive, then stops it short
of the chair; the motor only moves on signed, expiring authorisations. Run: python examples/library_example.py
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))   # works from a fresh clone too
from shadowlap2.actuator import ActuatorGuard, GateSigner
from shadowlap2.frame import Frame, Reading
from shadowlap2.pipeline import SafetyPipeline
from shadowlap2.profiles import ROBOT_MOWER

key = os.urandom(32)                          # shared only by the gate and the motor controller
signer = GateSigner(key)
guard = ActuatorGuard(key, v_cap=ROBOT_MOWER.v_max)
guard.pair(signer.session)
pipe = SafetyPipeline(ROBOT_MOWER)            # or a DeviceProfile with your device's own numbers

dist, speed = 2.5, 0.0                        # a chair 2.5 m ahead; your planner keeps asking for 0.6 m/s
for i in range(160):                          # 8 s at 50 ms per tick
    t = i * 0.05
    n = lambda: random.gauss(0, 0.005)      # real sensors jitter; a perfectly constant reading looks stuck
    r = {"range_a": Reading(dist + n(), t), "range_b": Reading(dist + n(), t), "cliff": Reading(0.03 + n(), t),
         "speed": Reading(abs(speed + n()), t), "boundary": Reading(4.0 - i * 0.01 + n(), t)}
    d = pipe.step(Frame(t, r, cmd_speed=0.6))  # the gate decides what reaches the motor
    guard.accept(signer.sign(t, d.speed), t)   # signed, numbered, expires in 100 ms
    speed, _ = guard.output(t)                 # the only path to the motor
    dist -= speed * 0.05
print(f"{d.verdict} at {dist:.2f} m from the chair, motor speed {speed:.2f} m/s")
