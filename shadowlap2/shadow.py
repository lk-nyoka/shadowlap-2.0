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
from collections import deque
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
        # independent approach-speed estimate from range_b: oldest-vs-newest over up to ~0.3 s
        self.hist = deque(maxlen=max(5, int(round(0.3 / profile.dt))))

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
        if not extra:
            self.hist.append((frame.t, r.value, v_now))
        approach = 0.0
        if len(self.hist) >= 3 and r.value < self.spec.hi:
            (t0, d0, _), (t1, d1, _) = self.hist[0], self.hist[-1]
            if t1 > t0 and d0 < self.spec.hi:
                own = sum(h[2] for h in self.hist) / len(self.hist)
                rate = (d0 - d1) / (t1 - t0) - own
                # noise measured from this sensor's own recent samples (robust spread of changes), not the
                # spec's worst-case limit, which hid objects closing at under ~26 m/s on the car profile
                vals = [h[1] for h in self.hist]
                diffs = sorted(b - a for a, b in zip(vals, vals[1:]))
                med = diffs[len(diffs) // 2]
                dev = sorted(abs(x - med) for x in diffs)
                noise = min(self.spec.noise_limit, 1.4826 * dev[len(dev) // 2])
                floor = 3.0 * noise / (t1 - t0) + 0.02 * self.p.v_max
                approach = rate if rate > floor else 0.0
        best = 0.0
        for dist, v in self.table:
            # the object keeps coming while we stop: it closes approach x (latency + v / decel) more
            if dist + approach * (self.p.latency + self.p.dt + v / self.p.decel) <= free:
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
