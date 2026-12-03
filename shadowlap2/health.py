"""Sensor health monitor.

Checks every channel, every tick, for: dropped samples, out-of-range values,
delayed (stale) samples, frozen timestamps, stuck values and excessive noise.
It also checks the brakes themselves: if the device decelerates more weakly
than commanded, the gate's braking assumption is replaced by what was measured.

The monitor never commands motion. It reports a status per channel and a
cleaned value for the gate to use.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional

from .frame import SPEED, Frame
from .profiles import DeviceProfile

OK, DEGRADED, FAILED = "OK", "DEGRADED", "FAILED"
_RANK = {OK: 0, DEGRADED: 1, FAILED: 2}


@dataclass
class ChannelHealth:
    status: str = OK
    reasons: List[str] = field(default_factory=list)
    value: Optional[float] = None       # cleaned value for the gate (None if unusable)
    age: float = 0.0                    # how old the value is, s
    noise: float = 0.0                  # robust spread estimate, same unit as the value


@dataclass
class HealthReport:
    channels: Dict[str, ChannelHealth]
    overall: str
    decel_estimate: float
    reasons: List[str]
    t: float = 0.0

    def status(self, ch: str) -> str:
        c = self.channels.get(ch)
        return c.status if c else FAILED


def _worse(a: str, b: str) -> str:
    return a if _RANK[a] >= _RANK[b] else b


def _median(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


class _ChannelState:
    def __init__(self):
        self.values: Deque[float] = deque(maxlen=12)
        self.last_ts: Optional[float] = None
        self.ts_same = 0
        self.val_same = 0
        self.last_val: Optional[float] = None
        self.drops = 0
        self.last_good: Optional[float] = None
        self.last_good_ts: Optional[float] = None


class SensorHealthMonitor:
    def __init__(self, profile: DeviceProfile):
        self.p = profile
        self.state = {ch: _ChannelState() for ch in profile.sensors}
        self.prev_speed: Optional[float] = None
        self.prev_cmd: Optional[float] = None
        self.brake_ticks = 0
        self.brake_achieved: Deque[float] = deque(maxlen=8)
        self.decel_est = profile.decel
        self.t_first: Optional[float] = None

    # ---------------------------------------------------------------- channels
    def _check(self, ch: str, frame: Frame) -> ChannelHealth:
        spec = self.p.sensors[ch]
        st = self.state[ch]
        r = frame.readings.get(ch)
        h = ChannelHealth()
        t = frame.t

        if r is None or not r.valid_number():
            st.drops += 1
            h.reasons.append("dropped")
            # staleness budget: keep using the last good value, aged, until it is too old
            age = t - st.last_good_ts if st.last_good_ts is not None else float("inf")
            if st.last_good is None and t - self.t_first <= self.p.max_age_fail:
                h.status = DEGRADED          # start-up: no sample yet; the gate treats it as unusable (no motion)
                h.reasons.append("no_data_yet")
            elif st.last_good is None or age > self.p.max_age_fail:
                h.status = FAILED
            else:
                # the last good value, aged: treated exactly like a delayed sample (hysteresis: one or two
                # lost samples within max_age do not degrade the channel; the gate still compensates for age)
                h.status = DEGRADED if age > self.p.max_age else OK
                h.value = st.last_good
                h.age = age
            st.val_same = 0
            return h
        st.drops = 0
        v = float(r.value)

        if v < spec.lo - 1e-9 or v > spec.hi + 1e-9:
            h.status = FAILED
            h.reasons.append(f"out_of_range({v:g})")
            return h

        ts = r.ts if r.ts is not None else t
        # frozen: the timestamp stopped advancing
        if st.last_ts is not None and ts <= st.last_ts:
            st.ts_same += 1
        else:
            st.ts_same = 0
        st.last_ts = ts
        if st.ts_same >= self.p.freeze_ticks:
            h.status = FAILED
            h.reasons.append("frozen")

        # a timestamp from the future is impossible: the clock or the stamp is wrong, so the sample's
        # true age is unknown. Treat it as at least max_age old (degraded); far in the future = failed.
        if ts > t + self.p.dt + 1e-9:
            h.reasons.append(f"future_timestamp(+{ts - t:.2f}s)")
            if ts > t + self.p.max_age_fail:
                h.status = FAILED
            else:
                h.status = _worse(h.status, DEGRADED)
            ts = t - self.p.max_age
        # delayed: the sample is old
        age = max(0.0, t - ts)
        h.age = age
        if age > self.p.max_age_fail:
            h.status = FAILED
            h.reasons.append(f"delayed({age:.2f}s)")
        elif age > self.p.max_age:
            h.status = _worse(h.status, DEGRADED)
            h.reasons.append(f"delayed({age:.2f}s)")

        # stuck: bit-identical value repeated, at a value that should carry sensor noise
        if spec.stuck_check and st.last_val is not None and v == st.last_val and v not in spec.can_be_constant:
            st.val_same += 1
        else:
            st.val_same = 0
        st.last_val = v
        if st.val_same >= self.p.stuck_ticks:
            h.status = FAILED
            h.reasons.append("stuck")

        # noise: robust spread of sample-to-sample change
        st.values.append(v)
        if len(st.values) >= 6:
            vals = list(st.values)
            d = [b - a for a, b in zip(vals, vals[1:])]
            med = _median(d)
            mad = _median([abs(x - med) for x in d]) * 1.4826
            h.noise = mad
            if mad > 3.0 * spec.noise_limit:
                h.status = FAILED
                h.reasons.append(f"noisy({mad:.3f})")
            elif mad > spec.noise_limit:
                h.status = _worse(h.status, DEGRADED)
                h.reasons.append(f"noisy({mad:.3f})")
            # a noisy channel is read through a median of the last 3 samples
            h.value = _median(vals[-3:]) if h.status != OK else v
        else:
            h.value = v

        if h.status != FAILED:
            st.last_good, st.last_good_ts = v, ts
        else:
            h.value = None
        return h

    # ------------------------------------------------------------------ brakes
    def _check_brakes(self, frame: Frame, speed: Optional[float]) -> Optional[str]:
        """Compare commanded braking with measured braking.

        Samples only while the command has been far below the measured speed
        (a full-braking request: gap > decel x (latency + 3 ticks)) for longer
        than the assumed latency, and while still moving. In that state the
        device should decelerate at least at the profile's `decel`. If the
        median of 8 such samples is below 70% of it, the decel estimate drops
        to what was measured (never below 20% of the profile).
        """
        p = self.p
        reason = None
        full_request = p.decel * (p.latency + 3 * p.dt)
        if speed is not None and self.prev_speed is not None and self.prev_cmd is not None:
            if self.prev_speed - self.prev_cmd > full_request and speed > p.decel * p.dt * 3:
                self.brake_ticks += 1
                if self.brake_ticks * p.dt > p.latency + 2 * p.dt:
                    self.brake_achieved.append((self.prev_speed - speed) / p.dt)
            else:
                self.brake_ticks = 0
        if len(self.brake_achieved) == self.brake_achieved.maxlen:
            measured = _median(self.brake_achieved)
            if measured < 0.7 * p.decel:
                self.decel_est = max(0.2 * p.decel, min(self.decel_est, measured))
            if self.decel_est < p.decel:
                reason = f"weak_brakes({self.decel_est:.2f}m/s2)"
        self.prev_speed = speed
        return reason

    # -------------------------------------------------------------------- tick
    def update(self, frame: Frame, last_cmd: Optional[float]) -> HealthReport:
        if self.t_first is None:
            self.t_first = frame.t
        chans = {ch: self._check(ch, frame) for ch in self.p.sensors}
        overall = OK
        reasons: List[str] = []
        for ch, h in chans.items():
            if h.status == OK:
                continue
            spec = self.p.sensors[ch]
            sev = h.status if spec.critical else DEGRADED   # losing a non-critical channel only degrades
            overall = _worse(overall, sev)
            reasons.extend(f"{ch}:{r}" for r in h.reasons)
        speed = chans[SPEED].value if SPEED in chans else None
        b = self._check_brakes(frame, speed)
        self.prev_cmd = last_cmd
        if b:
            overall = _worse(overall, DEGRADED)
            reasons.append(f"actuator:{b}")
        return HealthReport(chans, overall, self.decel_est, reasons, frame.t)


class BypassMonitor:
    """Used when the health layer is switched off (ablation and baseline).

    Behaves like a naive integration: every reading is trusted, a dropped
    sample repeats the last value received, no age compensation, nominal brakes.
    """
    def __init__(self, profile: DeviceProfile):
        self.p = profile
        self.last: Dict[str, Optional[float]] = {}

    def update(self, frame: Frame, last_cmd: Optional[float]) -> HealthReport:
        chans = {}
        for ch in self.p.sensors:
            r = frame.readings.get(ch)
            if r is not None and r.valid_number():
                self.last[ch] = float(r.value)
            v = self.last.get(ch)
            chans[ch] = ChannelHealth(OK if v is not None else FAILED, [], v, 0.0, 0.0)
        return HealthReport(chans, OK, self.p.decel, [], frame.t)


def is_finite(x) -> bool:
    return x is not None and math.isfinite(x)
