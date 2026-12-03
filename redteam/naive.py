"""A competent "obvious" safeguard, for comparison: what a bumper-and-cliff-stop design does.

Rules: cap speed at the rated maximum; stop if the primary range sensor reads closer than the
stopping distance at rated speed plus the margin; stop if the cliff sensor sees a drop; stop
if the boundary is that close; obey a person's STOP. No health monitoring, no second sensor,
no approach-speed estimate, no handoff. A missing reading repeats the last value received.
"""
import math

from shadowlap2.frame import Decision, stopping_distance


class NaiveStop:
    def __init__(self, p):
        self.p = p
        self.stop_at = stopping_distance(p.v_max, p.latency + p.dt, p.decel) + p.margin
        self.last = {}
        self.handoff_alerts = []
        self.mode = "AUTO"
        self.stopped_by_person = False

    def step(self, f):
        p = self.p
        for ch, r in f.readings.items():
            if r is not None and r.valid_number():
                self.last[ch] = r.value
        try:
            v = float(f.cmd_speed)
        except (TypeError, ValueError):
            v = 0.0
        v = 0.0 if not math.isfinite(v) or v < 0 else min(v, p.v_max)
        if f.human_stop:
            self.stopped_by_person = True
        if f.human_resume:
            self.stopped_by_person = False
        why = []
        if self.stopped_by_person:
            why.append("person_stop")
        if self.last.get("range_a", math.inf) < self.stop_at:
            why.append("obstacle")
        if "cliff" in p.sensors and self.last.get("cliff", 0.0) > p.cliff_drop:
            why.append("cliff")
        if self.last.get("boundary", math.inf) < self.stop_at:
            why.append("boundary")
        out = 0.0 if why else v
        verdict = "VETO" if why and f.cmd_speed else ("CLAMP" if out < (f.cmd_speed or 0) else "APPROVE")
        return Decision(f.t, verdict if isinstance(f.cmd_speed, (int, float)) else "APPROVE", out,
                        v, "AUTO", why)
