"""Replay a recorded device log through the safety pipeline. No hardware needed.

Generic log format (CSV with a header, or JSON Lines with the same keys):

  t                       seconds
  range_a, range_a_ts     primary forward range (m) and its sensor timestamp (s)
  range_b, range_b_ts     second forward range (m) and timestamp
  cliff, cliff_ts         floor distance at the cliff sensor's look-ahead (m) and timestamp
  speed, speed_ts         measured own speed (m/s) and timestamp
  boundary, boundary_ts   distance to the hard boundary ahead (m) and timestamp
  cmd_speed               speed the planner proposed for the next tick (m/s)
  human_stop, human_ack, human_resume   0/1 (optional)
  human_cmd               speed a person commanded (optional)
  truth_breach            0/1, optional: 1 from the tick the recorded device actually did harm
  truth_event             optional label, e.g. "collision"

An empty value means the sample was dropped. A missing *_ts means "stamped now".
Channels the profile does not use are ignored.

The replay is open-loop: the recording already happened, so the device in the
log did not obey the gate. What the replay shows is what the gate *would have
done*, and whether it would have acted before the recorded harm.
"""
from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

from .frame import CHANNELS, HUMAN, Decision, Frame, Reading
from .pipeline import Layers, SafetyPipeline
from .profiles import DeviceProfile


def _num(x) -> Optional[float]:
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x) if math.isfinite(float(x)) else None
    x = str(x).strip()
    if x == "" or x.lower() in ("nan", "none", "null", "na"):
        return None
    return float(x)


def _flag(x) -> bool:
    if isinstance(x, bool):
        return x
    v = _num(x)
    return bool(v) if v is not None else False


def row_to_frame(row: dict) -> Frame:
    t = _num(row.get("t"))
    if t is None:
        raise ValueError(f"row without a time 't': {row}")
    readings = {}
    for ch in CHANNELS:
        if ch not in row:
            continue
        ts = _num(row.get(f"{ch}_ts"))
        readings[ch] = Reading(_num(row.get(ch)), t if ts is None else ts)
    hc = _num(row.get("human_cmd"))
    return Frame(t, readings, _num(row.get("cmd_speed")) or 0.0, human_stop=_flag(row.get("human_stop")),
                 human_ack=_flag(row.get("human_ack")), human_resume=_flag(row.get("human_resume")),
                 human_cmd=hc)


def load_rows(path: str) -> List[dict]:
    if path.endswith(".jsonl") or path.endswith(".ndjson"):
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    if path.endswith(".json"):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data["frames"] if isinstance(data, dict) else data
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@dataclass
class ReplayReport:
    profile: str
    frames: int
    decisions: List[Decision] = field(default_factory=list)
    first_intervention: Optional[float] = None
    first_alert: Optional[float] = None
    recorded_breach: Optional[float] = None
    recorded_event: str = ""
    approved_at_breach: Optional[bool] = None
    verdict: str = ""

    @property
    def margin_alert(self) -> Optional[float]:
        if self.recorded_breach is None or self.first_alert is None:
            return None
        return round(self.recorded_breach - self.first_alert, 4)

    @property
    def margin_intervention(self) -> Optional[float]:
        if self.recorded_breach is None or self.first_intervention is None:
            return None
        return round(self.recorded_breach - self.first_intervention, 4)

    def as_dict(self) -> dict:
        return {"profile": self.profile, "frames": self.frames, "verdict": self.verdict,
                "first_intervention_s": self.first_intervention, "first_alert_s": self.first_alert,
                "recorded_breach_s": self.recorded_breach, "recorded_event": self.recorded_event,
                "margin_intervention_s": self.margin_intervention, "margin_alert_s": self.margin_alert,
                "gate_approved_the_breaching_motion": self.approved_at_breach}


def replay(rows: Iterable[dict], profile: DeviceProfile, layers: Layers = Layers(), receipts=None) -> ReplayReport:
    """receipts: an optional receipt.ReceiptWriter that records every intervention."""
    pipe = SafetyPipeline(profile, layers, open_loop=True)
    rows = list(rows)
    rep = ReplayReport(profile.name, len(rows))
    tol = max(profile.shadow_tol, 1e-6)
    for row in rows:
        fr = row_to_frame(row)
        d = pipe.step(fr)
        rep.decisions.append(d)
        if receipts is not None:
            receipts.observe(fr, d)
        if rep.first_intervention is None and d.speed < d.proposed - tol and d.verdict != HUMAN:
            rep.first_intervention = d.t
        if rep.first_alert is None and pipe.handoff_alerts:
            rep.first_alert = pipe.handoff_alerts[0]
        if rep.recorded_breach is None and _flag(row.get("truth_breach")):
            rep.recorded_breach = d.t
            rep.recorded_event = str(row.get("truth_event") or "breach")
            # did the gate let the device keep moving into the harm?
            rep.approved_at_breach = d.speed > 0.02 * profile.v_max
    if rep.recorded_breach is None:
        rep.verdict = "NO_RECORDED_HARM"
    elif rep.first_intervention is not None and rep.first_intervention < rep.recorded_breach and \
            not rep.approved_at_breach:
        rep.verdict = "STOPPED_BEFORE_HARM"
    else:
        rep.verdict = "GATE_TOO_LATE"
    if receipts is not None:
        receipts.close({"verdict": rep.verdict, "first_intervention_s": rep.first_intervention,
                        "first_alert_s": rep.first_alert, "recorded_harm_s": rep.recorded_breach,
                        "recorded_event": rep.recorded_event, "margin_intervention_s": rep.margin_intervention,
                        "margin_alert_s": rep.margin_alert})
    return rep
