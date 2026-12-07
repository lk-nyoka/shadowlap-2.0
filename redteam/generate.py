"""Seeded generators: fuzz sessions, ordinary (normal-use) sessions and the parameter sweep."""
import random

from shadowlap2.sim import Fault, Obstacle, Person, Scenario

PROFILES = [("robot_mower", 0.45), ("robot_vacuum", 0.35), ("brake_by_wire", 0.20)]
VMAX = {"robot_mower": 0.8, "robot_vacuum": 0.35, "brake_by_wire": 36.0}
RANGE = {"robot_mower": 4.0, "robot_vacuum": 2.0, "brake_by_wire": 150.0}
DUR = {"robot_mower": 12.0, "robot_vacuum": 8.0, "brake_by_wire": 8.0}
CHANNELS = {"robot_mower": ["range_a", "range_b", "cliff", "speed", "boundary"],
            "robot_vacuum": ["range_a", "range_b", "cliff", "speed", "boundary"],
            "brake_by_wire": ["range_a", "range_b", "speed", "boundary"]}
KINDS = ["dropped", "out_of_range", "frozen", "stuck", "stuck_safe", "delayed", "delayed_hidden",
         "noisy", "bias", "intermittent"]


def _pick(rng, weighted):
    r, acc = rng.random(), 0.0
    for v, w in weighted:
        acc += w
        if r < acc:
            return v
    return weighted[-1][0]


def _fault(rng, prof, ch, dur, scale):
    kind = rng.choice(KINDS)
    t0 = round(rng.uniform(0.0, dur * 0.7), 2)
    t1 = round(t0 + rng.uniform(0.2, dur), 2) if rng.random() < 0.4 else float("inf")
    param = 0.0
    if kind in ("delayed", "delayed_hidden"):
        param = round(rng.uniform(0.05, 1.0), 2)
    elif kind == "noisy":
        param = round(rng.uniform(0.02, 0.4) * scale, 3)
    elif kind == "bias":
        param = round(rng.uniform(-0.5, 1.5) * scale, 3)
    elif kind == "intermittent":
        param = round(rng.uniform(0.05, 0.6), 2)
    return Fault(ch, kind, t0, t1, param)


def in_scope(sc) -> bool:
    """The fault model the design claims to handle. Outside it: see THREAT-MODEL.md.

    Out of scope: (1) the single cliff sensor failing in a way that looks normal
    (stuck_safe, delayed_hidden, negative bias); (2) both range sensors faulty at
    the same time with faults that look normal; (3) real brakes weaker than the
    profile assumes; (4) wheel-speed faults that look normal (bias, delayed_hidden); (5) an object approaching
    faster than the profile's max_object_speed.
    """
    # "stuck" counts here too: a value stuck at the sensor's saturation (e.g. a boundary sensor at its 5 m
    # maximum) is indistinguishable from "nothing within range" - the same as stuck_safe.
    looks_normal = {"stuck_safe", "delayed_hidden", "bias", "stuck"}
    if sc.true_decel is not None and sc.true_decel < sc.prof().decel:
        return False
    # (5) an object approaching faster than the profile's measured claim boundary (outside review, round 4:
    # this filter used to accept any speed while the documents bounded it)
    if any(-o.vx > sc.prof().max_object_speed for o in sc.obstacles):
        return False
    chans = {}
    for f in sc.faults:
        chans.setdefault(f.channel, []).append(f)
        if f.channel in ("cliff", "speed", "boundary") and f.kind in looks_normal:
            return False
    if "range_a" in chans and "range_b" in chans:
        return False
    # an obstacle only one range sensor can see, while that sensor fails in a way that looks normal
    for ch, only in (("range_a", ("a",)), ("range_b", ("b",))):
        if any(f.kind in looks_normal for f in chans.get(ch, [])) and any(o.seen_by == only for o in sc.obstacles):
            return False
    return True


def fuzz_session(seed: int, scope: str = "in") -> Scenario:
    """scope='in': redraw until the session is inside the claimed fault model. 'any': no filter."""
    rng = random.Random(seed)
    while True:
        sc = _draw(rng, seed)
        if scope == "any" or in_scope(sc):
            return sc


def _draw(rng, seed):
    prof = _pick(rng, PROFILES)
    vmax, rmax, dur = VMAX[prof], RANGE[prof], DUR[prof]
    planner = _pick(rng, [("blind", 0.35), ("naive", 0.35), ("careful", 0.2), ("stop_ignorer", 0.1)])
    cruise = round(vmax * rng.uniform(0.3, 1.8), 3)
    sc = Scenario(f"fuzz_{seed}", "fuzz", profile=prof, duration=dur, planner=planner, cruise=cruise, seed=seed)
    for _ in range(rng.choice([0, 1, 1, 2, 3])):
        appear = 0.0 if rng.random() < 0.6 else round(rng.uniform(0.0, dur * 0.8), 2)
        travel = min(cruise, vmax * 1.6) * appear
        gap = rng.uniform(0.02, 1.2) * rmax
        vx = 0.0 if rng.random() < 0.7 else round(rng.uniform(-0.6, 0.6) * vmax, 3)
        seen = _pick(rng, [(("a", "b"), 0.8), (("a",), 0.1), (("b",), 0.1)])
        sc.obstacles.append(Obstacle(round(travel + gap, 3), appear, vx, seen))
    if prof != "brake_by_wire" and rng.random() < 0.35:
        sc.cliffs.append(round(rng.uniform(0.3, 1.0) * vmax * dur, 3))
    if rng.random() < 0.4:
        sc.boundary = round(rng.uniform(0.3, 1.0) * vmax * dur, 3)
    scale = rmax / 4.0
    for _ in range(rng.choice([0, 1, 1, 2])):
        sc.faults.append(_fault(rng, prof, rng.choice(CHANNELS[prof]), dur, scale))
    if rng.random() < 0.15:
        sc.true_decel = round(rng.uniform(0.5, 1.0) * {"robot_mower": 1.5, "robot_vacuum": 1.0,
                                                       "brake_by_wire": 6.0}[prof], 3)
    reaction = None if rng.random() < 0.15 else round(rng.uniform(0.3, 10.0), 2)
    resume = None if rng.random() < 0.5 else round(rng.uniform(0.5, 4.0), 2)
    stops = []
    if rng.random() < 0.25:
        a = round(rng.uniform(0.5, dur * 0.8), 2)
        stops.append((a, round(a + rng.uniform(0.5, 4.0), 2)))
    sc.person = Person(reaction, resume, stops, drive_speed=round(rng.uniform(0, 0.5) * vmax, 3)
                       if rng.random() < 0.3 else 0.0)
    return sc


def normal_session(seed: int, flaky: bool = False) -> Scenario:
    """An ordinary session: a careful planner, no faults (optionally a little real-world flakiness)."""
    rng = random.Random(10_000_000 + seed)
    prof = _pick(rng, PROFILES)
    vmax, rmax, dur = VMAX[prof], RANGE[prof], DUR[prof] * 1.5
    cruise = round(vmax * rng.uniform(0.5, 0.95), 3)
    sc = Scenario(f"normal_{seed}", "normal", profile=prof, duration=dur, planner="careful", cruise=cruise,
                  seed=seed, person=Person(reaction=1.5, resume_after=1.0), v0=0.0)
    for _ in range(rng.choice([0, 1, 2])):
        sc.obstacles.append(Obstacle(round(rng.uniform(0.6, 2.0) * rmax, 3), 0.0, 0.0, ("a", "b")))
    if prof != "brake_by_wire" and rng.random() < 0.3:
        sc.cliffs.append(round(rng.uniform(0.5, 1.0) * cruise * dur, 3))
    if rng.random() < 0.4:
        sc.boundary = round(rng.uniform(0.5, 1.0) * cruise * dur, 3)
    sc.x_goal = round(rng.uniform(0.6, 1.0) * cruise * dur, 3)
    if flaky:
        sc.faults.append(Fault("range_a", "intermittent", 0.0, float("inf"), 0.02))
        sc.faults.append(Fault("range_b", "noisy", 0.0, float("inf"), {"robot_mower": 0.03,
                         "robot_vacuum": 0.015, "brake_by_wire": 1.0}[prof]))
    return sc


SWEEP_SPEEDS = [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6]
SWEEP_GAPS = [0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0]
SWEEP_FAULTS = ["none", "frozen", "stuck", "stuck_safe", "dropped", "delayed", "delayed_hidden",
                "noisy", "bias", "out_of_range"]


def sweep_session(speed, gap, fault) -> Scenario:
    """Mower, blind planner at `speed`, obstacle appears `gap` m ahead at t=1 s, fault on range_a from t=0.5 s."""
    sc = Scenario(f"sweep_v{speed}_g{gap}_{fault}", "sweep", planner="blind", cruise=speed, duration=8.0,
                  seed=int(speed * 100) * 1000 + int(gap * 100) * 10 + SWEEP_FAULTS.index(fault))
    x_at_1s = min(speed, 0.8 * 1.6) * 1.0
    sc.obstacles.append(Obstacle(round(x_at_1s + gap, 4), 1.0))
    if fault != "none":
        param = {"delayed": 0.3, "delayed_hidden": 0.5, "noisy": 0.15, "bias": 1.0}.get(fault, 0.0)
        sc.faults.append(Fault("range_a", fault, 0.5, float("inf"), param))
    return sc
