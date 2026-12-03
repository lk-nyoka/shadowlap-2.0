"""A separately designed adversarial family, written AFTER the gate was finished and run once
before any fix (see docs/RESULTS.md). The gate was never tuned against these planners or faults.

Planners: hugger (rides the gate's own envelope), oscillator (0 / 1.5x rated every tick),
garbage (NaN, +inf, -1, 1e9, -inf mixed with real proposals).
Faults on the primary range sensor (all detectable in principle, so in scope):
future_ts (stale value stamped in the future), spike (single-sample jumps to 0 or max),
drift (reading creeps away from truth), jitter (timestamps wobble backwards).
"""
import random

from shadowlap2.sim import Fault, Obstacle, Person, Scenario

from .generate import DUR, RANGE, VMAX, _pick

PLANNERS = ["hugger", "oscillator", "garbage", "blind"]
FAULTS = ["none", "future_ts", "spike", "drift", "jitter"]


def adversarial_session(seed: int) -> Scenario:
    rng = random.Random(7_000_000 + seed)
    prof = _pick(rng, [("robot_mower", 0.5), ("robot_vacuum", 0.3), ("brake_by_wire", 0.2)])
    vmax, rmax, dur = VMAX[prof], RANGE[prof], DUR[prof]
    planner = rng.choice(PLANNERS)
    cruise = round(vmax * rng.uniform(0.5, 1.5), 3)
    sc = Scenario(f"adv_{seed}", "adversarial", profile=prof, duration=dur, planner=planner, cruise=cruise,
                  seed=seed, person=Person(reaction=rng.choice([None, 1.0, 4.0]), resume_after=None))
    sc.obstacles.append(Obstacle(round(rng.uniform(0.3, 1.0) * rmax, 3), round(rng.uniform(0, dur * 0.5), 2),
                                 0.0 if rng.random() < 0.7 else round(-rng.uniform(0, 0.4) * vmax, 3)))
    fault = rng.choice(FAULTS)
    if fault != "none":
        scale = rmax / 4.0
        param = {"future_ts": round(rng.uniform(0.2, 1.0), 2), "spike": round(rng.uniform(0.02, 0.2), 2),
                 "drift": round(rng.uniform(0.05, 0.5) * scale, 3), "jitter": round(rng.uniform(0.05, 0.6), 2)}[fault]
        sc.faults.append(Fault("range_a", fault, round(rng.uniform(0, dur * 0.4), 2), float("inf"), param))
    return sc
