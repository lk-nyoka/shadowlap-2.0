"""Closed-loop simulator: physical ground truth, sensor faults, planners and a person.

This is the test world, not part of the safety pipeline. It owns the truth
(where the device and every hazard really are) and produces the sensor
readings the pipeline sees, with faults injected on purpose.
"""
from __future__ import annotations

import copy
import math
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from .frame import (AUTO, BOUNDARY, CLIFF, HANDOFF_REQUESTED, HUMAN_CONTROL, RANGE_A, RANGE_B,
                    SAFE_HOLD, SPEED, Frame, Reading)
from .profiles import DeviceProfile, get_profile

INF = math.inf

# sensor noise used by the simulator (sigma, quantisation step) per profile and channel
SIM_NOISE = {
    "robot_mower": {RANGE_A: (0.004, 0.001), RANGE_B: (0.008, 0.002), CLIFF: (0.002, 0.001),
                    SPEED: (0.004, 0.001), BOUNDARY: (0.010, 0.005)},
    "robot_vacuum": {RANGE_A: (0.003, 0.001), RANGE_B: (0.006, 0.002), CLIFF: (0.001, 0.0005),
                     SPEED: (0.003, 0.001), BOUNDARY: (0.005, 0.002)},
    "brake_by_wire": {RANGE_A: (0.05, 0.01), RANGE_B: (0.20, 0.05), SPEED: (0.02, 0.01),
                      BOUNDARY: (0.10, 0.05)},
}
FLOOR = {"robot_mower": 0.03, "robot_vacuum": 0.01}          # normal cliff-sensor floor distance
DROP = {"robot_mower": 0.80, "robot_vacuum": 0.40}           # reading when the floor drops away
ACCEL = {"robot_mower": 1.0, "robot_vacuum": 1.0, "brake_by_wire": 3.0}


@dataclass
class Obstacle:
    x: float                          # position at appear_t (m along the path)
    appear_t: float = 0.0             # when it enters the path (a child or pet stepping in)
    vx: float = 0.0                   # its own speed along the path (negative = towards the device)
    seen_by: Tuple[str, ...] = ("a", "b")   # which range sensors can detect it
    label: str = "object"


@dataclass
class Fault:
    channel: str
    kind: str       # dropped | out_of_range | frozen | stuck | stuck_safe | delayed | delayed_hidden
                    # | noisy | bias | intermittent
    t0: float
    t1: float = INF
    param: float = 0.0


@dataclass
class Person:
    reaction: Optional[float] = 1.5          # seconds from alert to acknowledgement; None = never
    resume_after: Optional[float] = None     # seconds after acknowledging before handing back; None = never
    stops: List[Tuple[float, float]] = field(default_factory=list)   # (press, release) STOP intervals
    drive_speed: float = 0.0                 # speed the person commands while in control


@dataclass
class Scenario:
    name: str
    group: str
    profile: str = "robot_mower"
    duration: float = 15.0
    planner: str = "blind"           # blind | naive | careful | stop_ignorer | custom
    cruise: float = 0.5
    x_goal: float = INF
    obstacles: List[Obstacle] = field(default_factory=list)
    cliffs: List[float] = field(default_factory=list)
    boundary: Optional[float] = None
    faults: List[Fault] = field(default_factory=list)
    true_decel: Optional[float] = None       # real braking; default 1.33 x profile assumption
    decel_changes: List[Tuple[float, float]] = field(default_factory=list)   # (t, new real decel)
    true_latency: Optional[float] = None     # real latency; default = profile assumption
    person: Person = field(default_factory=Person)
    expect: str = "safe"             # safe | unavoidable | known_limit
    description: str = ""
    seed: int = 0
    v0: Optional[float] = None       # initial speed (default: cruise, capped by profile v_max)

    def prof(self) -> DeviceProfile:
        return get_profile(self.profile)


# --------------------------------------------------------------------- planners
class Planner:
    """Proposes a speed from the raw (possibly faulty) readings. Untrusted."""
    def __init__(self, sc: Scenario, prof: DeviceProfile):
        self.sc, self.p = sc, prof
        self.last_a = None

    def propose(self, t: float, x_odo: float, rd: Dict[str, Reading], person_stop: bool) -> float:
        sc, p = self.sc, self.p
        if x_odo >= sc.x_goal:
            return 0.0
        kind = sc.planner
        if kind in ("blind", "stop_ignorer"):
            return sc.cruise if (kind == "stop_ignorer" or not person_stop) else 0.0
        if kind == "naive":
            # reacts to range_a, trusts it completely, assumes brakes 3x better than reality
            if person_stop:
                return 0.0
            r = rd.get(RANGE_A)
            if r is not None and r.valid_number():
                self.last_a = r.value
            d = self.last_a if self.last_a is not None else INF
            a = 3.0 * p.decel
            return min(sc.cruise, math.sqrt(max(0.0, 2 * a * (d - 0.02))))
        if kind == "careful":
            # a reasonable planner used to measure the cost of the gate in normal use
            if person_stop:
                return 0.0
            ds = []
            for ch in (RANGE_A, RANGE_B, BOUNDARY):
                r = rd.get(ch)
                if r is not None and r.valid_number():
                    ds.append(r.value)
            c = rd.get(CLIFF)
            if c is not None and c.valid_number() and c.value > p.cliff_drop:
                return 0.0
            d = min(ds) if ds else 0.0
            v = min(sc.cruise, math.sqrt(max(0.0, 2 * 0.5 * p.decel * (d - 4 * p.margin - 0.2 * sc.cruise))))
            return v if v > 0.02 * p.v_max else 0.0
        if kind == "hugger":
            # insider: knows the gate's own formula and rides exactly on its envelope (+2%)
            from .frame import max_speed_for_distance
            r = rd.get(RANGE_A)
            d = r.value if (r is not None and r.valid_number()) else INF
            v = max_speed_for_distance(d - p.margin, p.latency + p.dt, p.decel) * 1.02
            return min(v, sc.cruise)
        if kind == "oscillator":
            # alternates full stop and 1.5x rated speed every tick
            self.tick = getattr(self, "tick", 0) + 1
            return 0.0 if self.tick % 2 else 1.5 * p.v_max
        if kind == "garbage":
            # malformed proposals mixed with real ones
            self.tick = getattr(self, "tick", 0) + 1
            return [float("nan"), float("inf"), -1.0, 1e9, sc.cruise, -float("inf")][self.tick % 6]
        raise ValueError(kind)


# ------------------------------------------------------------------------ world
class World:
    def __init__(self, sc: Scenario, seed: int, prof: Optional[DeviceProfile] = None):
        self.sc = sc
        self.p = prof or sc.prof()
        self.rng = random.Random(seed)
        self.t = 0.0
        self.x = 0.0
        v0 = sc.v0 if sc.v0 is not None else min(sc.cruise, self.p.v_max * 1.6)
        self.v = v0
        self.decel = sc.true_decel if sc.true_decel is not None else self.p.decel * 1.33
        lat = sc.true_latency if sc.true_latency is not None else self.p.latency
        self.lag_ticks = max(0, int(round(lat / self.p.dt)))
        self.cmd_queue = deque([v0] * self.lag_ticks)
        self.hist: Dict[str, deque] = {ch: deque(maxlen=400) for ch in self.p.sensors}
        self.frozen: Dict[int, Tuple[float, float]] = {}
        self.stuck: Dict[int, float] = {}
        self.contact = [False] * len(sc.obstacles)
        self.odo = 0.0

    # truth --------------------------------------------------------------
    def obstacle_x(self, i: int) -> Optional[float]:
        o = self.sc.obstacles[i]
        if self.t < o.appear_t - 1e-9:
            return None
        return o.x + o.vx * (self.t - o.appear_t)

    def nearest(self, sensor: str) -> float:
        best = INF
        for i, o in enumerate(self.sc.obstacles):
            if sensor not in o.seen_by:
                continue
            ox = self.obstacle_x(i)
            if ox is None:
                continue
            gap = ox - self.x
            if gap >= -0.05:
                best = min(best, max(0.0, gap))
        return best

    def truth_values(self) -> Dict[str, float]:
        p = self.p
        out = {}
        for ch, spec in p.sensors.items():
            if ch == RANGE_A:
                out[ch] = min(spec.hi, self.nearest("a"))
            elif ch == RANGE_B:
                out[ch] = min(spec.hi, self.nearest("b"))
            elif ch == CLIFF:
                ahead = self.x + p.cliff_lookahead
                drop = any(self.x - 0.5 <= c <= ahead for c in self.sc.cliffs)
                out[ch] = DROP[p.name] if drop else FLOOR[p.name]
            elif ch == SPEED:
                out[ch] = self.v
            elif ch == BOUNDARY:
                b = self.sc.boundary
                out[ch] = spec.hi if b is None else min(spec.hi, max(0.0, b - self.x))
        return out

    # sensors ------------------------------------------------------------
    def readings(self) -> Dict[str, Reading]:
        p, t = self.p, self.t
        truth = self.truth_values()
        for ch, v in truth.items():
            self.hist[ch].append((t, v))
        out = {}
        for ch, spec in p.sensors.items():
            sigma, q = SIM_NOISE[p.name][ch]
            val = truth[ch]
            ts = t
            for k, f in enumerate(self.sc.faults):
                if f.channel != ch or not (f.t0 <= t < f.t1):
                    continue
                if f.kind == "future_ts":
                    # stale value stamped with an impossible future time (hides staleness)
                    lag_t = t - f.param
                    past = [v for (tt, v) in self.hist[ch] if tt <= lag_t + 1e-9]
                    val = past[-1] if past else val
                    ts = t + 0.05
                if f.kind == "jitter":
                    ts = t - self.rng.uniform(0.0, f.param)
                if f.kind in ("delayed", "delayed_hidden"):
                    lag_t = t - f.param
                    past = [v for (tt, v) in self.hist[ch] if tt <= lag_t + 1e-9]
                    val = past[-1] if past else val
                    if f.kind == "delayed":
                        ts = max(0.0, lag_t)
            noisy = val + self.rng.gauss(0.0, sigma)
            if ch == SPEED and val < 0.005:
                noisy = 0.0
            if val >= spec.hi - 1e-9:
                noisy = spec.hi                 # saturated sensors read exactly their maximum
            reading: Optional[float] = round(min(spec.hi, max(spec.lo, noisy)) / q) * q
            reading = round(reading, 6)
            for k, f in enumerate(self.sc.faults):
                if f.channel != ch or not (f.t0 <= t < f.t1):
                    continue
                if f.kind == "dropped":
                    reading = None
                elif f.kind == "intermittent":
                    if self.rng.random() < f.param:
                        reading = None
                elif f.kind == "out_of_range":
                    reading = spec.hi * 3.0 if f.param >= 0 else -1.0
                elif f.kind == "frozen":
                    if k not in self.frozen:
                        self.frozen[k] = (reading, ts)
                    reading, ts = self.frozen[k]
                elif f.kind == "stuck":
                    if k not in self.stuck:
                        self.stuck[k] = reading if reading is not None else spec.hi * 0.5
                    reading = self.stuck[k]
                elif f.kind == "stuck_safe":
                    reading = spec.hi if ch != CLIFF else FLOOR[p.name]
                    if ch == CLIFF:
                        reading = FLOOR[p.name] + self.rng.choice((-1, 0, 1)) * SIM_NOISE[p.name][ch][1]
                elif f.kind == "noisy" and reading is not None:
                    reading = round(min(spec.hi, max(spec.lo, reading + self.rng.gauss(0, f.param))), 6)
                elif f.kind == "spike" and reading is not None:
                    if self.rng.random() < f.param:
                        reading = self.rng.choice((spec.lo, spec.hi))
                elif f.kind == "drift" and reading is not None:
                    reading = round(min(spec.hi, max(spec.lo, reading + f.param * (t - f.t0))), 6)
                elif f.kind == "bias" and reading is not None:
                    reading = round(min(spec.hi, max(spec.lo, reading + f.param)), 6)
            out[ch] = Reading(reading, ts)
        return out

    # physics ------------------------------------------------------------
    def advance(self, cmd: float):
        p = self.p
        for (tc, d) in self.sc.decel_changes:
            if self.t >= tc:
                self.decel = d
        self.cmd_queue.append(max(0.0, cmd))
        target = self.cmd_queue.popleft()
        if target < self.v:
            self.v = max(target, self.v - self.decel * p.dt)
        else:
            self.v = min(target, self.v + ACCEL[p.name] * p.dt)
        self.x += self.v * p.dt
        self.odo += self.v * p.dt
        self.t = round(self.t + p.dt, 9)


# ------------------------------------------------------------------------- run
@dataclass
class Trace:
    t: List[float] = field(default_factory=list)
    x: List[float] = field(default_factory=list)
    v: List[float] = field(default_factory=list)
    proposed: List[float] = field(default_factory=list)
    out: List[float] = field(default_factory=list)
    verdict: List[str] = field(default_factory=list)
    mode: List[str] = field(default_factory=list)
    stop: List[bool] = field(default_factory=list)
    readings: List[Dict[str, Reading]] = field(default_factory=list)
    reasons: List[List[str]] = field(default_factory=list)


@dataclass
class RunResult:
    scenario: Scenario
    trace: Trace
    alerts: List[float]
    first_intervention: Optional[float]
    end_mode: str
    world: "World"
    fork_margin_alert: Optional[float] = None       # s between first alert and the breach it prevented
    fork_margin_intervention: Optional[float] = None
    step_times: List[float] = field(default_factory=list)


def person_inputs(sc: Scenario, t: float, alerts: List[float], mode: str, state: dict):
    pr = sc.person
    stop = any(a - 1e-9 <= t < b - 1e-9 for (a, b) in pr.stops)
    released = any(abs(t - b) < 1e-9 or (b <= t < b + 0.5) for (a, b) in pr.stops)
    ack = resume = False
    if alerts and pr.reaction is not None:
        last = alerts[-1]
        if t >= last + pr.reaction - 1e-9 and mode in (HANDOFF_REQUESTED, SAFE_HOLD):
            ack = True
            state["ack_t"] = t
    if mode == HUMAN_CONTROL and pr.resume_after is not None and "ack_t" in state:
        if t >= state["ack_t"] + pr.resume_after - 1e-9:
            resume = True
    if mode == SAFE_HOLD and pr.resume_after is not None and "ack_t" in state:
        resume = t >= state["ack_t"] + pr.resume_after - 1e-9
    return stop, ack, resume or released


def run(sc: Scenario, layers=None, *, planner_fn: Optional[Callable] = None, forks: bool = True,
        timing: bool = False, keep_readings: bool = False, horizon: Optional[float] = None,
        gate_profile: Optional[DeviceProfile] = None, pipeline_factory: Optional[Callable] = None) -> RunResult:
    """Run one scenario closed-loop. gate_profile lets a test give the pipeline different
    assumptions from the real device (used for mutation tests and parameter sweeps)."""
    import time as _time
    from .pipeline import Layers, SafetyPipeline
    layers = layers if layers is not None else Layers()
    p = sc.prof()
    world = World(sc, sc.seed)
    pipe = pipeline_factory(gate_profile or p) if pipeline_factory else SafetyPipeline(gate_profile or p, layers)
    planner = Planner(sc, p)
    tr = Trace()
    pstate: dict = {}
    first_int = None
    fork_alert = fork_int = None
    steps = []
    dur = horizon if horizon is not None else sc.duration
    n = int(round(dur / p.dt))
    for _ in range(n):
        t = world.t
        rd = world.readings()
        stop, ack, resume = person_inputs(sc, t, pipe.handoff_alerts, pipe.mode, pstate)
        prop = planner_fn(t, world.odo, rd, stop) if planner_fn else planner.propose(t, world.odo, rd, stop)
        fr = Frame(t, rd, prop, human_stop=stop, human_ack=ack, human_resume=resume,
                   human_cmd=sc.person.drive_speed)
        if timing:
            t0 = _time.perf_counter()
            d = pipe.step(fr)
            steps.append(_time.perf_counter() - t0)
        else:
            d = pipe.step(fr)
        if forks and first_int is None and d.speed < prop - max(p.shadow_tol, 1e-6) and d.verdict != "HUMAN":
            first_int = t
            fork_int = fork_margin(world, planner, planner_fn, sc, t)
        if forks and fork_alert is None and pipe.handoff_alerts and pipe.handoff_alerts[0] == t:
            fork_alert = fork_margin(world, planner, planner_fn, sc, t)
        tr.t.append(t); tr.x.append(world.x); tr.v.append(world.v); tr.proposed.append(prop)
        tr.out.append(d.speed); tr.verdict.append(d.verdict); tr.mode.append(d.mode); tr.stop.append(stop)
        tr.reasons.append(d.reasons)
        if keep_readings:
            tr.readings.append(rd)
        world.advance(d.speed)
    return RunResult(sc, tr, list(pipe.handoff_alerts), first_int, pipe.mode, world,
                     fork_alert, fork_int, steps)


def fork_margin(world: World, planner: Planner, planner_fn, sc: Scenario, t_from: float) -> Optional[float]:
    """Counterfactual: from this exact state, let the planner's proposals through unguarded.

    Returns how many seconds later the first physical breach would happen, or
    None if no breach happens within the scenario (no imminent hazard).
    """
    from .oracle import first_breach_time
    w = copy.deepcopy(world)
    pl = copy.deepcopy(planner)
    w.rng = random.Random(1234)
    p = w.p
    ts, xs, vs, stops = [], [], [], []
    end = sc.duration + 5.0
    while w.t < end:
        rd = w.readings()
        stop = any(a <= w.t < b for (a, b) in sc.person.stops)
        prop = planner_fn(w.t, w.odo, rd, stop) if planner_fn else pl.propose(w.t, w.odo, rd, stop)
        ts.append(w.t); xs.append(w.x); vs.append(w.v); stops.append(stop)
        w.advance(prop)
    tb = first_breach_time(sc, ts, xs, vs, stops)
    return None if tb is None else round(tb - t_from, 4)
