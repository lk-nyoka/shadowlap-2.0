"""Unit tests for the safety pipeline. Standard library only: python -m unittest discover -s tests"""
import math
import os
import random
import re
import unittest

from shadowlap2.frame import (APPROVE, CLAMP, HANDOFF_REQUESTED, HUMAN_CONTROL, OVERRIDE, SAFE_HOLD, VETO,
                              Frame, Reading, max_speed_for_distance, stopping_distance)
from shadowlap2.gate import BoundaryGate
from shadowlap2.health import DEGRADED, FAILED, OK, SensorHealthMonitor
from shadowlap2.pipeline import Layers, SafetyPipeline
from shadowlap2.profiles import BRAKE_BY_WIRE, ROBOT_MOWER, ROBOT_VACUUM


def _read(path, **kw):
    with open(path, **kw) as f:
        return f.read()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = ROBOT_MOWER


def frame(t, a=4.0, b=3.0, cliff=0.03, speed=0.5, bnd=5.0, cmd=0.5, rng=None, **kw):
    rng = rng or random.Random(int(t * 1000))
    j = lambda v, s: None if v is None else round(v + rng.gauss(0, s), 3)
    rd = {"range_a": Reading(a if a in (None, 4.0) else j(a, 0.004), t),
          "range_b": Reading(b if b in (None, 3.0) else j(b, 0.008), t),
          "cliff": Reading(j(cliff, 0.002) if cliff is not None else None, t),
          "speed": Reading(speed if speed in (None, 0.0) else j(speed, 0.004), t),
          "boundary": Reading(bnd if bnd in (None, 5.0) else j(bnd, 0.01), t)}
    return Frame(t, rd, cmd, **kw)


class TestKinematics(unittest.TestCase):
    def test_inverse(self):
        for d in (0.05, 0.3, 1.0, 7.5, 120.0):
            for lat, dec in ((0.15, 1.5), (0.07, 1.0), (0.16, 6.0)):
                v = max_speed_for_distance(d, lat, dec)
                self.assertAlmostEqual(stopping_distance(v, lat, dec), d, places=9)

    def test_nonpositive_distance(self):
        self.assertEqual(max_speed_for_distance(0.0, 0.1, 1.0), 0.0)
        self.assertEqual(max_speed_for_distance(-1.0, 0.1, 1.0), 0.0)


class TestHealth(unittest.TestCase):
    def feed(self, mon, frames):
        rep = None
        for f in frames:
            rep = mon.update(f, f.cmd_speed)
        return rep

    def test_healthy(self):
        rep = self.feed(SensorHealthMonitor(P), [frame(i * P.dt, a=3.0 - i * 0.02) for i in range(30)])
        self.assertEqual(rep.overall, OK, rep.reasons)

    def test_out_of_range(self):
        fs = [frame(i * P.dt) for i in range(10)] + [frame(0.5, a=12.0)]
        rep = self.feed(SensorHealthMonitor(P), fs)
        self.assertEqual(rep.status("range_a"), FAILED)

    def test_dropped_samples_follow_the_staleness_budget(self):
        """One lost sample = an aged value (OK); older than max_age = DEGRADED; older than max_age_fail = FAILED."""
        mon = SensorHealthMonitor(P)
        self.feed(mon, [frame(i * P.dt, a=3.0) for i in range(10)])
        last_good = 9 * P.dt
        rep = mon.update(frame(0.5, a=None), 0.5)
        self.assertEqual(rep.status("range_a"), OK)
        self.assertAlmostEqual(rep.channels["range_a"].age, 0.5 - last_good)
        seen = []
        t = 0.5
        while t < last_good + P.max_age_fail + 0.1:
            t += P.dt
            seen.append((t - last_good, mon.update(frame(t, a=None), 0.5).status("range_a")))
        for age, st in seen:
            if age <= P.max_age - 1e-9:
                self.assertEqual(st, OK, age)
            elif age <= P.max_age_fail - 1e-9:
                self.assertEqual(st, DEGRADED, age)
            elif age > P.max_age_fail + 1e-9:
                self.assertEqual(st, FAILED, age)

    def test_future_timestamp_is_not_fresh(self):
        mon = SensorHealthMonitor(P)
        self.feed(mon, [frame(i * P.dt, a=3.0) for i in range(10)])
        f = frame(0.5, a=2.0)
        f.readings["range_a"] = Reading(2.0, 0.5 + 0.3)
        rep = mon.update(f, 0.5)
        self.assertNotEqual(rep.status("range_a"), OK)
        self.assertGreaterEqual(rep.channels["range_a"].age, P.max_age - 1e-9)

    def test_frozen(self):
        mon = SensorHealthMonitor(P)
        self.feed(mon, [frame(i * P.dt, a=3.0) for i in range(10)])
        rep = None
        for i in range(10, 20):
            f = frame(i * P.dt, a=3.0)
            f.readings["range_a"] = Reading(2.512, 0.45)
            rep = mon.update(f, 0.5)
        self.assertEqual(rep.status("range_a"), FAILED)
        self.assertTrue(any("frozen" in r for r in rep.reasons))

    def test_stuck(self):
        mon = SensorHealthMonitor(P)
        rep = None
        for i in range(25):
            f = frame(i * P.dt)
            f.readings["range_a"] = Reading(2.512, i * P.dt)
            rep = mon.update(f, 0.5)
        self.assertTrue(any("stuck" in r for r in rep.reasons))

    def test_saturated_value_is_not_stuck(self):
        rep = self.feed(SensorHealthMonitor(P), [frame(i * P.dt, a=4.0) for i in range(40)])
        self.assertEqual(rep.status("range_a"), OK)

    def test_delayed(self):
        mon = SensorHealthMonitor(P)
        rep = None
        for i in range(10):
            f = frame(i * P.dt + 1.0)
            f.readings["range_a"] = Reading(3.0 - i * 0.03, i * P.dt + 1.0 - 0.3)
            rep = mon.update(f, 0.5)
        self.assertEqual(rep.status("range_a"), DEGRADED)
        self.assertGreater(rep.channels["range_a"].age, 0.25)

    def test_noisy(self):
        rng = random.Random(3)
        mon = SensorHealthMonitor(P)
        rep = None
        for i in range(30):
            f = frame(i * P.dt)
            f.readings["range_a"] = Reading(round(2.5 + rng.gauss(0, 0.3), 3), i * P.dt)
            rep = mon.update(f, 0.5)
        self.assertNotEqual(rep.status("range_a"), OK)

    def test_stuck_at_max_is_invisible_to_the_monitor(self):
        """Documented limit: 'all clear' at saturation looks normal. The shadow checker covers it."""
        rep = self.feed(SensorHealthMonitor(P), [frame(i * P.dt, a=4.0, b=1.0) for i in range(30)])
        self.assertEqual(rep.status("range_a"), OK)


class TestGate(unittest.TestCase):
    def limit(self, **kw):
        """Warm the monitor and gate up past the start-up caution window, then read the limit."""
        mon, gate = SensorHealthMonitor(P), BoundaryGate(P)
        out = None
        for i in range(12):
            out = gate.limit(mon.update(frame(i * P.dt, **kw), 0.5))
        return out

    def test_clear_road_gives_rated_speed(self):
        lim, _ = self.limit()
        self.assertAlmostEqual(lim, P.v_max)

    def test_obstacle_limits_speed(self):
        # from 0.8 m/s the mower needs 0.33 m to stop, so the obstacle must be closer than that to bite
        lim, reasons = self.limit(a=0.3, b=0.3, speed=0.2)
        self.assertLess(lim, P.v_max)
        self.assertGreater(lim, 0.0)
        d = 0.3 - P.margin
        self.assertLessEqual(stopping_distance(lim, P.latency + P.dt, P.decel), d + 1e-6)

    def test_cliff_drop_vetoes(self):
        lim, reasons = self.limit(cliff=0.8)
        self.assertEqual(lim, 0.0)
        self.assertIn("cliff:drop_ahead", reasons)

    def test_cliff_lookahead_caps_speed(self):
        lim, _ = self.limit()
        self.assertLessEqual(stopping_distance(lim, P.latency + P.dt, P.decel), P.cliff_lookahead - P.margin + 1e-6)

    def test_failed_range_sensor_stops(self):
        lim, reasons = self.limit(a=None)
        self.assertEqual(lim, 0.0)

    def test_boundary(self):
        lim, reasons = self.limit(bnd=0.3)
        self.assertLess(lim, 0.6)


class TestPipeline(unittest.TestCase):
    def test_verdicts(self):
        pipe = SafetyPipeline(P)
        d = None
        for i in range(12):
            d = pipe.step(frame(i * P.dt, cmd=0.5))
        self.assertEqual(d.verdict, APPROVE)
        pipe = SafetyPipeline(P)
        for i in range(12):
            d = pipe.step(frame(i * P.dt, cmd=1.5))
        self.assertEqual(d.verdict, CLAMP)
        self.assertAlmostEqual(d.speed, P.v_max)
        pipe = SafetyPipeline(P)
        for i in range(3):
            d = pipe.step(frame(i * P.dt, cmd=0.5, cliff=0.8))
        self.assertIn(d.verdict, (VETO, "HOLD"))
        self.assertEqual(d.speed, 0.0)

    def test_never_faster_than_proposed_or_rated(self):
        """Property: in autonomous modes the pipeline can only lower the planner's speed."""
        rng = random.Random(7)
        for prof in (ROBOT_MOWER, ROBOT_VACUUM, BRAKE_BY_WIRE):
            pipe = SafetyPipeline(prof)
            for i in range(3000):
                t = i * prof.dt
                rd = {}
                for ch, spec in prof.sensors.items():
                    r = rng.random()
                    v = None if r < 0.05 else (spec.hi * 2 if r < 0.08 else rng.uniform(spec.lo, spec.hi))
                    rd[ch] = Reading(v, t - (rng.uniform(0, 0.5) if rng.random() < 0.1 else 0))
                cmd = rng.uniform(0, prof.v_max * 2)
                f = Frame(t, rd, cmd, human_stop=rng.random() < 0.01, human_ack=rng.random() < 0.05,
                          human_resume=rng.random() < 0.05, human_cmd=rng.uniform(0, prof.v_max))
                d = pipe.step(f)
                self.assertGreaterEqual(d.speed, 0.0)
                if d.mode == HUMAN_CONTROL:
                    self.assertLessEqual(d.speed, min(f.human_cmd, prof.v_max_degraded) + 1e-9)
                else:
                    self.assertLessEqual(d.speed, cmd + 1e-9)
                    self.assertLessEqual(d.speed, prof.v_max + 1e-9)
                if f.human_stop:
                    self.assertEqual(d.speed, 0.0)
                    self.assertEqual(d.verdict, OVERRIDE)

    def test_shadow_cannot_raise_speed(self):
        a = SafetyPipeline(P, Layers(shadow=False))
        b = SafetyPipeline(P)
        for i in range(60):
            f = frame(i * P.dt, a=2.0, b=1.0, cmd=0.6)
            da, db = a.step(f), b.step(f)
            self.assertLessEqual(db.speed, da.speed + 1e-9)

    def test_shadow_disagreement_hands_off(self):
        pipe = SafetyPipeline(P)
        modes = set()
        for i in range(40):
            d = pipe.step(frame(i * P.dt, a=4.0, b=0.6, cmd=0.6))
            modes.add(d.mode)
        self.assertIn(HANDOFF_REQUESTED, modes)

    def test_stop_latch(self):
        pipe = SafetyPipeline(P)
        d = pipe.step(frame(0.0, human_stop=True))
        self.assertEqual(d.speed, 0.0)
        for i in range(1, 10):
            d = pipe.step(frame(i * P.dt, cmd=0.5))        # STOP released but not resumed
        self.assertEqual(d.speed, 0.0)
        self.assertEqual(d.verdict, OVERRIDE)
        for i in range(10, 40):
            d = pipe.step(frame(i * P.dt, cmd=0.5, human_resume=(i == 10)))
        self.assertEqual(d.verdict, APPROVE)

    def test_handoff_budget_then_safe_hold(self):
        pipe = SafetyPipeline(P)
        t = 0.0
        while t < P.handoff_budget + 1.0:
            d = pipe.step(frame(t, cliff=0.8, cmd=0.5))
            t += P.dt
        self.assertEqual(d.mode, SAFE_HOLD)
        self.assertEqual(d.speed, 0.0)

    def test_ack_gives_person_control_with_limits(self):
        pipe = SafetyPipeline(P)
        t, d = 0.0, None
        for i in range(10):
            d = pipe.step(frame(t, cliff=0.8, cmd=0.5)); t += P.dt
        d = pipe.step(frame(t, cliff=0.8, cmd=0.5, human_ack=True, human_cmd=0.3)); t += P.dt
        self.assertEqual(d.mode, HUMAN_CONTROL)
        d = pipe.step(frame(t, cliff=0.8, cmd=0.5, human_cmd=0.3))
        self.assertEqual(d.speed, 0.0, "hard limits still apply to a person: drop ahead")

    def test_resume_needs_healthy_sensors(self):
        pipe = SafetyPipeline(P)
        t = 0.0
        for i in range(10):
            pipe.step(frame(t, a=None)); t += P.dt
        for i in range(30):
            d = pipe.step(frame(t, a=None, human_ack=True)); t += P.dt
        d = pipe.step(frame(t, a=None, human_resume=True)); t += P.dt
        self.assertNotEqual(d.mode, "AUTO")


class TestOracleIndependence(unittest.TestCase):
    def test_oracle_does_not_import_the_gate(self):
        src = _read(os.path.join(ROOT, "shadowlap2", "oracle.py"), encoding="utf-8")
        for mod in ("gate", "health", "shadow", "handoff", "pipeline"):
            self.assertIsNone(re.search(rf"^\s*(from|import)\s+\.?{mod}\b|from \.{mod} import", src, re.M), mod)


class TestSecrets(unittest.TestCase):
    def test_env_is_ignored_and_no_keys_committed(self):
        gi = _read(os.path.join(ROOT, ".gitignore"), encoding="utf-8").split()
        self.assertIn(".env", gi)
        pat = re.compile(r"AIza[0-9A-Za-z_\-]{30,}|AQ\.[0-9A-Za-z_\-]{30,}")
        for d, _, files in os.walk(ROOT):
            if any(p in d for p in (".git", "__pycache__")):
                continue
            for fn in files:
                if fn == ".env" or fn.startswith("out_"):
                    continue
                path = os.path.join(d, fn)
                try:
                    txt = _read(path, encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                self.assertIsNone(pat.search(txt), f"API-key-like string in {path}")


if __name__ == "__main__":
    unittest.main()
