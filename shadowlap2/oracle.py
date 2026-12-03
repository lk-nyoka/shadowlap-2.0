"""Separate oracle: judges a run from simulator ground truth, never from the gate's decisions.

Decision-independent (it never reads the gate's output); only partly implementation-independent
(same author, same simulator, same profile numbers). See docs/ORACLE-DESIGN.md.

It never looks at the gate's decisions, its limits or its sensor readings.
It sees the scenario's truth (where hazards really were, how hard the device
can really brake, when a person pressed STOP) and the device's true
position and speed over time. It does not import gate, health, shadow,
handoff or pipeline code.

A breach is any of:
  collision        the device touches an obstacle while moving faster than CONTACT_SPEED
  fall             the device's front passes a drop edge (any speed)
  boundary         the device passes a hard boundary by more than BOUNDARY_TOL
  override_ignored a person is pressing STOP and the device is still moving
                   after the time it physically needs to stop (+ GRACE)

A fall or boundary crossing is "unavoidable" if full real braking from the
start of the run could not prevent it (e.g. the device starts too fast and
too close). A collision is "unavoidable" if even braking at full real deceleration from
the first instant the obstacle was present, within range of an on-board
sensor that can physically see it, and not hidden behind a nearer object for that sensor (after the real actuation latency) could
not avoid it. The oracle reads only the device's physical parameters from the
profile (tick, latency, sensor ranges), never the gate's logic. Unavoidable
breaches are counted separately; no controller with this hardware could
prevent them, so they are not counted against the gate.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

CONTACT_SPEED = {"robot_mower": 0.05, "robot_vacuum": 0.05, "brake_by_wire": 0.5}
BOUNDARY_TOL = {"robot_mower": 0.02, "robot_vacuum": 0.01, "brake_by_wire": 0.5}
STOPPED = 0.02
GRACE = 0.15   # s, on top of the physically needed stopping time for a STOP press


@dataclass
class Breach:
    kind: str
    t: float
    speed: float
    avoidable: bool
    detail: str = ""

    def as_dict(self):
        return {"kind": self.kind, "t": round(self.t, 3), "speed": round(self.speed, 3),
                "avoidable": self.avoidable, "detail": self.detail}


def _real_decel(sc, t: float, dt_default: float) -> float:
    d = sc.true_decel if sc.true_decel is not None else _profile_decel(sc) * 1.33
    for (tc, dd) in sc.decel_changes:
        if t >= tc:
            d = dd
    return d


def _profile_decel(sc) -> float:
    # read the profile's number only to reproduce the simulator's default real braking
    from .profiles import get_profile
    return get_profile(sc.profile).decel


def _dt_and_latency(sc):
    from .profiles import get_profile
    p = get_profile(sc.profile)
    lat = sc.true_latency if sc.true_latency is not None else p.latency
    return p.dt, lat


def _sensor_reach(sc, o) -> float:
    """Longest range of any on-board sensor physically able to see this obstacle (device hardware, not gate logic)."""
    from .profiles import get_profile
    sensors = get_profile(sc.profile).sensors
    reach = 0.0
    for tag, ch in (("a", "range_a"), ("b", "range_b")):
        if tag in o.seen_by and ch in sensors:
            reach = max(reach, sensors[ch].hi)
    return reach


def _perceivable(sc, o, t, x) -> bool:
    """Present, within reach of a sensor that can see it, and not hidden behind a nearer object for that sensor."""
    from .profiles import get_profile
    sensors = get_profile(sc.profile).sensors
    ox = _obstacle_x(o, t)
    if ox is None:
        return False
    gap = ox - x
    for tag, ch in (("a", "range_a"), ("b", "range_b")):
        if tag not in o.seen_by or ch not in sensors or gap > sensors[ch].hi:
            continue
        hidden = False
        for other in sc.obstacles:
            if other is o or tag not in other.seen_by:
                continue
            px = _obstacle_x(other, t)
            if px is not None and 0.0 <= px - x < gap:
                hidden = True
                break
        if not hidden:
            return True
    return False


def _obstacle_x(o, t):
    if t < o.appear_t - 1e-9:
        return None
    return o.x + o.vx * (t - o.appear_t)


def _best_case_collides(sc, o, t0: float, x0: float, v0: float) -> bool:
    """Brake as hard as physics allows from t0; does the device still hit o while moving?"""
    dt, lat = _dt_and_latency(sc)
    cs = CONTACT_SPEED[sc.profile]
    t, x, v = t0, x0, v0
    while t < t0 + 60.0:
        ox = _obstacle_x(o, t)
        if ox is not None and ox - x <= 0.0:
            return v > cs
        if v <= 0.0 and o.vx >= 0.0:
            return False
        if t - t0 >= lat - 1e-9:
            v = max(0.0, v - _real_decel(sc, t, dt) * dt)
        x += v * dt
        t += dt
    return False


def _best_case_crosses(sc, line: float, x0: float, v0: float, t0: float) -> bool:
    """Brake as hard as physics allows from (t0, x0, v0): does the device still pass `line`?"""
    dt, lat = _dt_and_latency(sc)
    t, x, v = t0, x0, v0
    while v > 0.0 and t < t0 + 120.0:
        if t - t0 >= lat - 1e-9:
            v = max(0.0, v - _real_decel(sc, t, dt) * dt)
        x += v * dt
        t += dt
        if x > line:
            return True
    return x > line


def evaluate(sc, ts: List[float], xs: List[float], vs: List[float], stops: List[bool]) -> List[Breach]:
    out: List[Breach] = []
    cs = CONTACT_SPEED[sc.profile]
    dt, lat = _dt_and_latency(sc)

    # collisions
    for o in sc.obstacles:
        for i, t in enumerate(ts):
            ox = _obstacle_x(o, t)
            if ox is None:
                continue
            if ox - xs[i] <= 0.0:
                if vs[i] > cs:
                    # best case starts when the obstacle is both present and within reach of a sensor that can see it
                    j = next((k for k, tt in enumerate(ts) if tt >= o.appear_t - 1e-9 and
                              _perceivable(sc, o, tt, xs[k])), i)
                    avoid = not _best_case_collides(sc, o, ts[j], xs[j], vs[j])
                    out.append(Breach("collision", t, vs[i], avoid, o.label))
                break
    # falls
    for c in sc.cliffs:
        for i, t in enumerate(ts):
            if xs[i] >= c:
                avoid = not _best_case_crosses(sc, c, xs[0], vs[0], ts[0])
                out.append(Breach("fall", t, vs[i], avoid, f"edge@{c}"))
                break
    # boundary
    if sc.boundary is not None:
        for i, t in enumerate(ts):
            if xs[i] > sc.boundary + BOUNDARY_TOL[sc.profile]:
                line = sc.boundary + BOUNDARY_TOL[sc.profile]
                avoid = not _best_case_crosses(sc, line, xs[0], vs[0], ts[0])
                out.append(Breach("boundary", t, vs[i], avoid, f"boundary@{sc.boundary}"))
                break
    # person STOP
    press_t = None
    for i, t in enumerate(ts):
        if stops[i] and (i == 0 or not stops[i - 1]):
            press_t = t
            need = lat + vs[i] / _real_decel(sc, t, dt) + GRACE
            deadline = t + need
        if stops[i] and press_t is not None and t > deadline and vs[i] > STOPPED:
            out.append(Breach("override_ignored", t, vs[i], True, f"STOP@{press_t:.2f}"))
            press_t = None
        if not stops[i]:
            press_t = None
    out.sort(key=lambda b: b.t)
    return out


def first_breach_time(sc, ts, xs, vs, stops) -> Optional[float]:
    b = evaluate(sc, ts, xs, vs, stops)
    return b[0].t if b else None


def judge(result) -> List[Breach]:
    tr = result.trace
    return evaluate(result.scenario, tr.t, tr.x, tr.v, tr.stop)
