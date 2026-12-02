"""Shadow checker: a second, independent controller that cannot actuate.

It sees only the second range sensor (range_b) and the speed sensor, and
computes its own safe speed with a different method from the gate (a lookup
table instead of the closed-form quadratic). It never sends a speed to the
actuator. Its only power is to make the arbiter choose the lower of the two
speeds ("two out of two to move"), and to raise a disagreement flag that
triggers a handoff when it persists.
"""
from __future__ import annotations

import math
from typing import Optional, Tuple

from .frame import RANGE_B, SPEED, Frame
from .profiles import DeviceProfile


class ShadowChecker:
    def __init__(self, profile: DeviceProfile):
        self.p = profile
        self.spec = profile.sensors.get(RANGE_B)
        # lookup table: (stopping distance, speed), built once from first principles
        step = profile.v_max / 400.0
        self.table = []
        lat = profile.latency + profile.dt
        v = 0.0
        while v <= profile.v_max * 1.5:
            self.table.append((v * lat + v * v / (2.0 * profile.decel), v))
            v += step
        self.disagree_s = 0.0
        self.available = self.spec is not None

    def own_limit(self, frame: Frame, extra: float = 0.0) -> Optional[float]:
        if self.spec is None:
            return None
        r = frame.readings.get(RANGE_B)
        s = frame.readings.get(SPEED)
        if r is None or not r.valid_number() or not (self.spec.lo <= r.value <= self.spec.hi):
            return None
        v_now = s.value if (s is not None and s.valid_number()) else 0.0
        if r.ts is not None and frame.t - r.ts > self.p.max_age_fail:
            return None
        if r.value >= self.spec.hi:      # saturated: clear as far as this sensor can see
            free = self.spec.hi
        else:
            free = r.value
        if extra and r.value >= self.spec.hi:
            return math.inf                  # nothing seen: nothing to anticipate
        free -= 1.5 * self.p.margin + v_now * max(0.0, frame.t - (r.ts or frame.t)) + extra
        best = 0.0
        for dist, v in self.table:
            if dist <= free:
                best = v
            else:
                break
        return best

    def anticipates_hazard(self, frame: Frame, proposed: float) -> bool:
        """Would holding `proposed` for the anticipation horizon leave this sensor's safe envelope?"""
        lim = self.own_limit(frame, extra=proposed * self.p.anticipation)
        return lim is not None and proposed > lim + self.p.shadow_tol

    def compare(self, frame: Frame, candidate: float) -> Tuple[float, bool, bool]:
        """Return (shadow_limit, disagreeing_now, persistent_disagreement)."""
        lim = self.own_limit(frame)
        self.available = lim is not None
        if lim is None:
            self.disagree_s = 0.0
            return math.inf, False, False
        now = candidate > lim + self.p.shadow_tol
        self.disagree_s = self.disagree_s + self.p.dt if now else 0.0
        return lim, now, self.disagree_s >= self.p.shadow_persist - 1e-9
