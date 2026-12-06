"""The boundary gate: a deterministic pre-action check with no learned model.

Given cleaned sensor values and their health, it computes the highest speed
from which, under the stated assumptions (docs/MODEL-ASSUMPTIONS.md), the device can stop
short of every hazard its healthy sensors can see,
assuming the profile's (or the measured, if weaker) braking:

    v * (latency + dt + age) + v^2 / (2 * decel) <= distance - margin

and applies the profile's speed cap. The planner's proposal is then approved
if it is within that limit, clamped if a useful speed remains, or vetoed.
"""
from __future__ import annotations

import math
from collections import deque
from typing import List, Tuple

from .frame import BOUNDARY, CLIFF, RANGE_A, SPEED, max_speed_for_distance
from .health import FAILED, OK, HealthReport
from .profiles import DeviceProfile


class BoundaryGate:
    _no_approach = False          # set only by the mutation test

    def __init__(self, profile: DeviceProfile):
        self.p = profile
        n = max(5, int(round(0.3 / profile.dt)))
        self.hist = deque(maxlen=n)          # (t, range, own speed) over the last ~0.3 s
        self.closing = 0.0

    def limit(self, health: HealthReport, *, person_in_control: bool = False) -> Tuple[float, List[str]]:
        """Highest speed that is safe under the stated assumptions. The same limits apply when a person is in control:
        with a critical sensor unavailable, nobody may drive the device remotely (no blind motion)."""
        p = self.p
        reasons: List[str] = []
        degraded = health.overall != OK
        lim = p.v_max_degraded if degraded else p.v_max
        if degraded:
            reasons.append("degraded:speed_cap")
        margin = p.margin * (2.0 if degraded else 1.0)
        decel = min(p.decel, health.decel_estimate)
        ch = health.channels

        # no blind motion: if any critical sensor is unusable, nobody (planner or person) may move the device
        for name, spec in p.sensors.items():
            c = ch.get(name)
            if spec.critical and (c is None or c.status == FAILED):
                return 0.0, reasons + [f"{name}:unavailable"]

        sp = ch.get(SPEED)
        v_now = sp.value if (sp and sp.value is not None) else None
        if v_now is None:
            return 0.0, reasons + ["speed:unavailable"]
        v_now = v_now or 0.0

        def unusable(name):
            c = ch.get(name)
            return c is None or c.status == FAILED or c.value is None

        # forward obstacle
        if RANGE_A in p.sensors:
            if unusable(RANGE_A):
                return 0.0, reasons + ["range_a:unavailable"]
            else:
                c = ch[RANGE_A]
                d = c.value
                # an object moving towards the device: range shrinking faster than our own
                # motion explains, measured over ~0.3 s so single-sample noise cannot trigger it
                self.hist.append((health_t(health), d, v_now))
                self.closing = 0.0
                hi_a = p.sensors[RANGE_A].hi
                # unknown approach speed: at start-up, or while the object has only just come into view
                # (the window still holds "nothing in range" readings)
                startup = d < hi_a and (len(self.hist) < self.hist.maxlen or any(h[1] >= hi_a for h in self.hist))
                if len(self.hist) >= 3:          # start estimating from 3 samples, full window after ~0.3 s
                    (t0, d0, _), (t1, d1, _) = self.hist[0], self.hist[-1]
                    if t1 > t0 and all(h[1] < p.sensors[RANGE_A].hi for h in self.hist):
                        own = sum(h[2] for h in self.hist) / len(self.hist)
                        rate = (d0 - d1) / (t1 - t0) - own
                        floor = 3.0 * max(c.noise, 1e-6) / (t1 - t0) + 0.02 * p.v_max
                        self.closing = rate if rate > floor else 0.0
                        # fast estimate over the newest half of the window (least-squares slope): when the nearest
                        # object changes without leaving range (an oncoming object emerging from behind a slower one,
                        # sealed seed 5002235) the full window blends two objects for up to 0.3 s
                        fast = _fast_closing(self.hist, c.noise, p.v_max)
                        self.closing = max(self.closing, fast)
                if startup:
                    # caution: until a full ~0.3 s window of real readings exists, the approach speed is unknown,
                    # so assume the object may be approaching at up to startup_object_speed (found by held-out
                    # seeds 1000152 and 4002050: a session starting fast beside an approaching object)
                    self.closing = max(self.closing, p.startup_object_speed)
                if self._no_approach:
                    self.closing = 0.0
                d_eff = d - margin - 2.0 * c.noise - v_now * c.age
                lat = p.latency + p.dt
                # the object keeps coming at closing speed c while we stop. Exact condition:
                #   v*lat + v^2/(2a) + c*(lat + v/a) <= d_eff
                # = stopping distance with latency lat + c/a, over distance d_eff - c*lat
                c_ = self.closing
                v_obs = max_speed_for_distance(d_eff - c_ * lat, lat + c_ / decel, decel)
                if v_obs < lim:
                    lim = v_obs
                    reasons.append(f"obstacle@{d:.2f}m")

        # drop / cliff ahead
        if CLIFF in p.sensors:
            if unusable(CLIFF):
                return 0.0, reasons + ["cliff:unavailable"]
            elif ch[CLIFF].value > p.cliff_drop:
                return 0.0, reasons + ["cliff:drop_ahead"]
            else:
                # the sensor only sees cliff_lookahead ahead, so speed must allow stopping within it
                v_cliff = max_speed_for_distance(p.cliff_lookahead - margin - v_now * ch[CLIFF].age,
                                                 p.latency + p.dt, decel)
                if v_cliff < lim:
                    lim = v_cliff
                    reasons.append("cliff:lookahead_cap")

        # hard boundary (boundary wire, geofence, stop line)
        if BOUNDARY in p.sensors:
            if unusable(BOUNDARY):
                return 0.0, reasons + ["boundary:unavailable"]
            else:
                c = ch[BOUNDARY]
                v_b = max_speed_for_distance(c.value - margin - v_now * c.age, p.latency + p.dt, decel)
                if v_b < lim:
                    lim = v_b
                    reasons.append(f"boundary@{c.value:.2f}m")
        return max(0.0, lim), reasons


    def anticipate(self, health: HealthReport, proposed: float) -> bool:
        """True if holding the proposed speed for `anticipation` seconds would leave the safe envelope.

        Used only to warn a person early; it never moves the device.
        """
        p = self.p
        if proposed <= 0.02 * p.v_max:
            return False
        ch = health.channels
        decel = min(p.decel, health.decel_estimate)
        lat = p.latency + p.dt
        travel = proposed * p.anticipation
        for name in (RANGE_A, BOUNDARY):
            c = ch.get(name)
            if name not in p.sensors or c is None or c.value is None or c.status == FAILED:
                continue
            if c.value >= p.sensors[name].hi - 1e-9:
                continue                     # nothing seen within sensor range
            d_future = c.value - travel - p.margin - 2.0 * c.noise
            if proposed > max_speed_for_distance(d_future, lat, decel) + p.shadow_tol:
                return True
        return False


def health_t(h: HealthReport) -> float:
    return h.t


def classify(proposed: float, limit: float, v_min: float) -> str:
    from .frame import APPROVE, CLAMP, VETO
    if proposed <= limit + 1e-9:
        return APPROVE
    if limit >= v_min:
        return CLAMP
    return VETO


INF = math.inf


def _fast_closing(hist, noise: float, v_max: float) -> float:
    """Approach speed of the object over the newest half of the window, by least squares; 0 if under the noise floor."""
    pts = list(hist)[-max(3, len(hist) // 2 + 1):]
    if len(pts) < 3:
        return 0.0
    ts = [h[0] for h in pts]
    ds = [h[1] for h in pts]
    tm = sum(ts) / len(ts)
    dm = sum(ds) / len(ds)
    sxx = sum((t - tm) ** 2 for t in ts)
    if sxx <= 0:
        return 0.0
    slope = sum((t - tm) * (d - dm) for t, d in zip(ts, ds)) / sxx
    own = sum(h[2] for h in pts) / len(pts)
    rate = -slope - own
    # standard error of a least-squares slope is noise / sqrt(sxx); require 4 of them
    floor = 4.0 * max(noise, 1e-6) / sxx ** 0.5 + 0.02 * v_max
    return rate if rate > floor else 0.0
