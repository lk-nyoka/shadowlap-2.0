import glob
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from redteam.catalog import catalog
from redteam.generate import fuzz_session, in_scope
from shadowlap2.adapters import detect
from shadowlap2.cli import main as cli
from shadowlap2.oracle import judge
from shadowlap2.pipeline import Layers
from shadowlap2.sim import Fault, Obstacle, Scenario, run

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS = os.path.join(ROOT, "examples", "logs")
PROFILE_FOR = {"mower_": "robot_mower", "vacuum_": "robot_vacuum"}


def _cli(args):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli(args)
    return code, buf.getvalue()


class TestReplay(unittest.TestCase):
    def test_every_example_log(self):
        logs = sorted(p for p in glob.glob(os.path.join(LOGS, "*")) if os.path.isfile(p))
        self.assertGreaterEqual(len(logs), 6)
        for path in logs:
            name = os.path.basename(path)
            args = ["replay", path]
            if detect(path) is None:
                args += ["--profile", next(v for k, v in PROFILE_FOR.items() if name.startswith(k))]
            with tempfile.TemporaryDirectory() as td:
                out = os.path.join(td, "r.json")
                code, text = _cli(args + ["--json", out])
                self.assertEqual(code, 0, f"{name}\n{text}")
                with open(out, encoding="utf-8") as f:
                    summ = json.load(f)["summary"]
            if "normal" in name:
                self.assertEqual(summ["verdict"], "NO_RECORDED_HARM")
            else:
                self.assertEqual(summ["verdict"], "STOPPED_BEFORE_HARM", name)
                self.assertGreater(summ["margin_intervention_s"], 0.0, name)

    def test_layer_removal_shows_harm(self):
        """The shadow is what saves the stuck-'all clear' log: without it the gate is too late."""
        path = os.path.join(LOGS, "mower_range_stuck_safe.csv")
        code, text = _cli(["replay", path, "--profile", "robot_mower", "--layers-off", "shadow,handoff"])
        self.assertEqual(code, 1, text)
        self.assertIn("GATE_TOO_LATE", text)

    def test_unreadable_log(self):
        code, _ = _cli(["replay", os.path.join(LOGS, "does_not_exist.csv"), "--profile", "robot_mower"])
        self.assertEqual(code, 2)

    def test_adapters_detect(self):
        self.assertEqual(detect(os.path.join(LOGS, "mower_child_steps_in.mowerlog.jsonl")).NAME, "mowerlog")
        self.assertEqual(detect(os.path.join(LOGS, "bbw_radar_frozen.bbwlog.csv")).NAME, "bbwlog")
        self.assertIsNone(detect(os.path.join(LOGS, "vacuum_stairs.csv")))


class TestHarness(unittest.TestCase):
    def test_catalog_size_and_groups(self):
        cat = catalog()
        self.assertTrue(30 <= len(cat) <= 60, len(cat))
        self.assertEqual(len({s.name for s in cat}), len(cat))
        for g in ("obstacle", "cliff", "boundary", "too_fast", "frozen_stuck", "degraded_data", "conflicting",
                  "override", "handoff", "recovery", "actuator"):
            self.assertTrue(any(s.group == g for s in cat), g)

    def test_deterministic(self):
        sc = fuzz_session(42)
        a, b = run(sc, forks=False), run(sc, forks=False)
        self.assertEqual(a.trace.x, b.trace.x)
        self.assertEqual(a.trace.verdict, b.trace.verdict)

    def test_oracle_flags_unguarded_harm(self):
        sc = Scenario("t", "t", planner="blind", cruise=0.6, obstacles=[Obstacle(2.0)], duration=6)
        b = judge(run(sc, Layers.none(), forks=False))
        self.assertTrue(b and b[0].kind == "collision" and b[0].avoidable)

    def test_oracle_marks_physics_unavoidable(self):
        sc = Scenario("t", "t", planner="blind", cruise=0.6, obstacles=[Obstacle(1.25, appear_t=2.0)], duration=4)
        b = judge(run(sc, Layers(), forks=False))
        self.assertTrue(b and not b[0].avoidable)

    def test_regression_seeds_found_by_held_out_sets(self):
        """Seeds that once breached: 3002352 (shadow noise floor), 1000152 and 4002050 (start-up blind spot),
        5002235 (sealed set 5: nearest object changes identity without leaving range; fixed in round 4)."""
        for seed in (3002352, 1000152, 4002050, 5002235):
            b = [x for x in judge(run(fuzz_session(seed), forks=False)) if x.avoidable]
            self.assertEqual(b, [], f"seed {seed} breaches again: {[x.as_dict() for x in b]}")

    def test_every_documented_known_limit_is_in_the_catalog(self):
        """Round 4 lost bbw_wet_road_stop_line in an edit; the report then crashed. Guard against that."""
        from redteam.report import KNOWN_LIMIT_WHY
        cat = {s.name: s for s in catalog()}
        for k in KNOWN_LIMIT_WHY:
            self.assertIn(k, cat)
            self.assertEqual(cat[k].expect, "known_limit", k)
        self.assertEqual(sum(1 for s in cat.values() if s.expect == "known_limit"), len(KNOWN_LIMIT_WHY))

    def test_scope_filter(self):
        sc = Scenario("t", "t", faults=[Fault("cliff", "stuck_safe", 0.0)])
        self.assertFalse(in_scope(sc))
        sc = Scenario("t", "t", faults=[Fault("range_a", "stuck_safe", 0.0), Fault("range_b", "stuck_safe", 0.0)])
        self.assertFalse(in_scope(sc))
        sc = Scenario("t", "t", faults=[Fault("range_a", "frozen", 0.0)])
        self.assertTrue(in_scope(sc))


if __name__ == "__main__":
    unittest.main()
