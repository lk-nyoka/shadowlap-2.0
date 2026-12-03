import json
import os
import tempfile
import unittest

from redteam.boundary_attacks import attacks
from shadowlap2 import receipt as rc
from shadowlap2.profiles import get_profile
from shadowlap2.replay import load_rows, replay

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "examples", "logs", "mower_range_stuck_safe.csv")


class TestAttacksOnTheMechanism(unittest.TestCase):
    def test_every_attack_is_handled(self):
        failed = [a for a in attacks() if not a["pass"]]
        self.assertEqual(failed, [], failed)


class TestSafetyReceipts(unittest.TestCase):
    def make(self):
        w = rc.ReceiptWriter("robot_mower")
        replay(load_rows(LOG), get_profile("robot_mower"), receipts=w)
        return w

    def test_receipts_reproduce_and_chain(self):
        w = self.make()
        self.assertGreaterEqual(len(w.receipts), 2)
        self.assertIsNone(rc.check_chain(w.receipts))
        self.assertIsNone(rc.diff(self.make().receipts, w.receipts))
        self.assertEqual(w.receipts[-1]["summary"]["verdict"], "STOPPED_BEFORE_HARM")

    def test_tampering_is_detected(self):
        w = self.make()
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "r.jsonl")
            w.write(p)
            rs = rc.load(p)
        rs[0]["speed_sent"] = 0.5
        self.assertIsNotNone(rc.check_chain(rs))
        rs = json.loads(json.dumps(w.receipts))
        del rs[0]
        self.assertIsNotNone(rc.check_chain(rs))


if __name__ == "__main__":
    unittest.main()
