"""Safety Receipts: a replayable, hash-chained record of every intervention.

A receipt is written whenever the pipeline's verdict or mode changes (the start of a
clamp, veto, hold, override, handoff or recovery). It records the raw inputs, the
health verdicts, the computed limits, the decision and the speed sent. Each receipt
carries the SHA-256 of the previous one, so editing or deleting a past receipt breaks
the chain.

`python -m shadowlap2 verify-receipts RECEIPTS LOG` re-runs the pipeline over the same
log and checks that every receipt is reproduced exactly and that the chain is intact.
A receipt shows *why* the gate acted and lets anyone recompute it; it is not by itself
proof that the physical world was safe.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Dict, List, Optional

from .frame import Decision, Frame

GENESIS = "0" * 64


def _num(x):
    if x is None:
        return None
    if isinstance(x, float) and not math.isfinite(x):
        return str(x)
    return round(float(x), 6)


def canonical(d: dict) -> str:
    return json.dumps(d, sort_keys=True, separators=(",", ":"))


def make_receipt(index: int, frame: Frame, d: Decision, prev_hash: str, profile: str,
                 recorded: Optional[dict] = None) -> dict:
    body = {
        "receipt": index,
        "profile": profile,
        "t": _num(frame.t),
        "inputs": {ch: {"value": _num(r.value), "ts": _num(r.ts)} for ch, r in sorted(frame.readings.items())},
        "planner_proposed": _num(frame.cmd_speed) if isinstance(frame.cmd_speed, (int, float)) else str(frame.cmd_speed),
        "person": {"stop": frame.human_stop, "ack": frame.human_ack, "resume": frame.human_resume},
        "health": d.health,
        "gate_limit": _num(d.gate_limit),
        "shadow_limit": _num(d.shadow_limit),
        "verdict": d.verdict,
        "mode": d.mode,
        "speed_sent": _num(d.speed),
        "reasons": list(d.reasons),
        "handoff_requested_at": _num(d.handoff_requested_at),
        "prev_hash": prev_hash,
    }
    if recorded:
        body["recorded_outcome"] = recorded
    body["hash"] = hashlib.sha256(canonical(body).encode()).hexdigest()
    return body


class ReceiptWriter:
    """Feed every (frame, decision); keeps receipts for the ticks where verdict or mode changed."""

    def __init__(self, profile: str):
        self.profile = profile
        self.receipts: List[dict] = []
        self._last = None

    def observe(self, frame: Frame, d: Decision):
        key = (d.verdict, d.mode)
        if key != self._last and not (self._last is None and d.verdict == "APPROVE"):
            prev = self.receipts[-1]["hash"] if self.receipts else GENESIS
            self.receipts.append(make_receipt(len(self.receipts), frame, d, prev, self.profile))
        self._last = key

    def close(self, recorded: Optional[dict] = None):
        """Append a final summary receipt (e.g. the log's recorded harm and the time margins)."""
        if recorded is None:
            return
        prev = self.receipts[-1]["hash"] if self.receipts else GENESIS
        body = {"receipt": len(self.receipts), "profile": self.profile, "summary": recorded, "prev_hash": prev}
        body["hash"] = hashlib.sha256(canonical(body).encode()).hexdigest()
        self.receipts.append(body)

    def write(self, path: str):
        with open(path, "w", encoding="utf-8") as f:
            for r in self.receipts:
                f.write(canonical(r) + "\n")


def load(path: str) -> List[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def check_chain(receipts: List[dict]) -> Optional[str]:
    """None if the chain is intact, else a description of the first break."""
    prev = GENESIS
    for i, r in enumerate(receipts):
        if r.get("prev_hash") != prev:
            return f"receipt {i}: prev_hash does not match receipt {i - 1}"
        body = {k: v for k, v in r.items() if k != "hash"}
        if hashlib.sha256(canonical(body).encode()).hexdigest() != r.get("hash"):
            return f"receipt {i}: contents do not match its hash (edited)"
        prev = r["hash"]
    return None


def diff(expected: List[dict], got: List[dict]) -> Optional[str]:
    if len(expected) != len(got):
        return f"{len(got)} receipts in file, {len(expected)} reproduced from the log"
    for i, (a, b) in enumerate(zip(expected, got)):
        if a != b:
            keys = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
            return f"receipt {i} differs in {keys}"
    return None
