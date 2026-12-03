"""Safety properties checked over thousands of random states (standard library only).

For each property, a random state is drawn, one condition is made more dangerous, and the
gate's allowed speed must not increase. A fresh gate is used for every evaluation so that
history (the approach-speed estimate) cannot mask a violation.
"""
import random
import zlib
import unittest

from shadowlap2.frame import Frame, Reading
from shadowlap2.gate import BoundaryGate
from shadowlap2.health import DEGRADED, FAILED, OK, ChannelHealth, HealthReport
from shadowlap2.pipeline import SafetyPipeline
from shadowlap2.profiles import BRAKE_BY_WIRE, ROBOT_MOWER, ROBOT_VACUUM

N = 3000
EPS = 1e-9


def state(p, rng):
    hi = {ch: s.hi for ch, s in p.sensors.items()}
    st = {
        "d": rng.uniform(0.0, hi["range_a"]), "age": rng.uniform(0, p.max_age_fail), "noise": rng.uniform(0, 0.1 * hi["range_a"] / 4),
        "v": rng.uniform(0, p.v_max), "decel": rng.uniform(0.2, 1.0) * p.decel, "bnd": rng.uniform(0, hi["boundary"]),
        "cliff": rng.uniform(0, p.cliff_drop) if "cliff" in p.sensors else None, "status": rng.choice([OK, OK, DEGRADED]),
    }
    return st


def limit(p, st):
    ch = {}
    for name in p.sensors:
        ch[name] = ChannelHealth(OK, [], None, 0.0, 0.0)
    ch["range_a"] = ChannelHealth(st["status"], [], st["d"], st["age"], st["noise"])
    ch["range_b"] = ChannelHealth(OK, [], p.sensors["range_b"].hi, 0.0, 0.0)
    ch["speed"] = ChannelHealth(OK, [], st["v"], 0.0, 0.0)
    ch["boundary"] = ChannelHealth(OK, [], st["bnd"], 0.0, 0.0)
    if "cliff" in p.sensors:
        ch["cliff"] = ChannelHealth(OK, [], st["cliff"], 0.0, 0.0)
    overall = DEGRADED if st["status"] == DEGRADED else OK
    return BoundaryGate(p).limit(HealthReport(ch, overall, st["decel"], [], 0.0))[0]


class TestMonotonicSafety(unittest.TestCase):
    def check(self, mutate, name):
        for p in (ROBOT_MOWER, ROBOT_VACUUM, BRAKE_BY_WIRE):
            rng = random.Random(zlib.crc32(name.encode()))
            for _ in range(N):
                st = state(p, rng)
                worse = dict(st)
                mutate(worse, p, rng)
                a, b = limit(p, st), limit(p, worse)
                self.assertLessEqual(b, a + EPS, f"{p.name} {name}: {st} -> {worse}: {a} -> {b}")

    def test_closer_obstacle_never_allows_more_speed(self):
        self.check(lambda s, p, r: s.update(d=s["d"] * r.random()), "closer")

    def test_older_data_never_allows_more_speed(self):
        self.check(lambda s, p, r: s.update(age=s["age"] + r.uniform(0, p.max_age_fail)), "older")

    def test_weaker_brakes_never_allow_more_speed(self):
        self.check(lambda s, p, r: s.update(decel=s["decel"] * r.uniform(0.2, 1.0)), "weaker")

    def test_more_noise_never_allows_more_speed(self):
        self.check(lambda s, p, r: s.update(noise=s["noise"] + r.uniform(0, 0.5)), "noisier")

    def test_closer_boundary_never_allows_more_speed(self):
        self.check(lambda s, p, r: s.update(bnd=s["bnd"] * r.random()), "boundary")

    def test_degraded_never_allows_more_than_healthy(self):
        self.check(lambda s, p, r: s.update(status=DEGRADED), "degraded")

    def test_failed_critical_input_means_no_motion(self):
        for p in (ROBOT_MOWER, ROBOT_VACUUM, BRAKE_BY_WIRE):
            rng = random.Random(1)
            for _ in range(500):
                st = state(p, rng)
                st["status"] = FAILED
                self.assertEqual(limit(p, st), 0.0)

    def test_limit_never_exceeds_rated_speed(self):
        for p in (ROBOT_MOWER, ROBOT_VACUUM, BRAKE_BY_WIRE):
            rng = random.Random(2)
            for _ in range(N):
                self.assertLessEqual(limit(p, state(p, rng)), p.v_max + EPS)

    def test_stop_cannot_be_reversed_by_the_planner(self):
        rng = random.Random(3)
        for _ in range(200):
            pipe = SafetyPipeline(ROBOT_MOWER)
            t = 0.0
            pipe.step(Frame(t, {c: Reading(3.0 if c != "cliff" else 0.03, t) for c in ROBOT_MOWER.sensors}, 0.5,
                            human_stop=True))
            for i in range(1, 40):
                t = i * 0.05
                cmd = rng.choice([0.5, 5.0, float("nan"), 1e9])
                d = pipe.step(Frame(t, {c: Reading(3.0 + rng.random() * 0.01 if c != "cliff" else 0.03, t)
                                        for c in ROBOT_MOWER.sensors}, cmd, human_ack=rng.random() < 0.3))
                self.assertEqual(d.speed, 0.0)


if __name__ == "__main__":
    unittest.main()
