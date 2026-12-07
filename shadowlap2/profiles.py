"""Device profiles: the numbers the gate is allowed to assume about a device.

Every number is illustrative. They are chosen to be plausible for the device
class, not taken from any manufacturer's datasheet. A real integration must
replace them with measured values (see docs/THREAT-MODEL.md).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Dict, Tuple

from .frame import BOUNDARY, CLIFF, RANGE_A, RANGE_B, SPEED


@dataclass(frozen=True)
class SensorSpec:
    lo: float                # smallest physically valid reading
    hi: float                # largest physically valid reading (saturation)
    critical: bool           # FAILED on this channel => stop and hand off. range_b is critical
                             # too: losing it blinds the device to hazards only it can see
    noise_limit: float       # robust spread of sample-to-sample change above which the channel is NOISY
    can_be_constant: Tuple[float, ...] = ()   # values that may legitimately repeat exactly (saturation, 0 m/s)
    stuck_check: bool = True                  # False only for a declared constant stand-in (bench logs)


@dataclass(frozen=True)
class DeviceProfile:
    name: str
    dt: float                         # control period, s
    v_max: float                      # rated top speed, m/s
    v_max_degraded: float             # top speed while any sensor is degraded
    decel: float                      # braking deceleration the gate may assume, m/s^2 (conservative)
    latency: float                    # decide-to-brake latency the gate assumes, s
    margin: float                     # distance kept from any hazard, m
    cliff_lookahead: float            # how far ahead the cliff sensor looks, m
    cliff_drop: float                 # cliff reading (floor distance) above which a drop is ahead, m
    max_age: float                    # sample older than this is DELAYED (degraded)
    max_age_fail: float               # sample older than this is FAILED
    freeze_ticks: int                 # timestamp not advancing this many ticks => FROZEN
    stuck_ticks: int                  # value bit-identical this many ticks => STUCK
    handoff_budget: float             # time a person gets to acknowledge before SAFE_HOLD, s
    veto_persist: float               # planner keeps pushing into a veto this long => hand off, s
    shadow_tol: float                 # speed difference tolerated between gate and shadow, m/s
    shadow_persist: float             # disagreement lasting this long => hand off, s
    resume_healthy: float             # sensors must be healthy this long before autonomy resumes, s
    min_handoff_margin: float         # a handoff with less time margin than this is reported as "late"
    anticipation: float = 0.6         # look this far ahead at the planner's proposed speed, s
    startup_object_speed: float = 1.5 # assumed approach speed of an object before it can be measured, m/s
    # The claim's boundary, not a gate input: the fastest approaching object the safety claim covers. Measured by
    # redteam.run.object_speed_boundary (objects entering at the sensor's range limit, many noise draws) and set
    # below the speed where the first avoidable collision appears. Faster objects are outside the claim.
    max_object_speed: float = 4.0
    sensors: Dict[str, SensorSpec] = field(default_factory=dict)

    def with_(self, **kw) -> "DeviceProfile":
        return replace(self, **kw)


ROBOT_MOWER = DeviceProfile(
    name="robot_mower", dt=0.05, v_max=0.8, v_max_degraded=0.3, decel=1.5, latency=0.10,
    margin=0.10, cliff_lookahead=0.45, cliff_drop=0.10, max_age=0.20, max_age_fail=0.50,
    freeze_ticks=4, stuck_ticks=10, handoff_budget=5.0, veto_persist=0.5, shadow_tol=0.05,
    shadow_persist=0.25, resume_healthy=1.0, min_handoff_margin=1.0, anticipation=0.6,
    sensors={
        RANGE_A: SensorSpec(0.0, 4.0, True, 0.06, (4.0,)),
        RANGE_B: SensorSpec(0.0, 3.0, True, 0.10, (3.0,)),
        CLIFF: SensorSpec(0.0, 1.0, True, 0.05, (1.0,)),
        SPEED: SensorSpec(0.0, 2.0, True, 0.08, (0.0,)),
        BOUNDARY: SensorSpec(0.0, 5.0, True, 0.10, (5.0,)),
    },
)

ROBOT_VACUUM = DeviceProfile(
    name="robot_vacuum", max_object_speed=2.5, dt=0.02, v_max=0.35, v_max_degraded=0.15, decel=1.0, latency=0.05,
    margin=0.02, cliff_lookahead=0.13, cliff_drop=0.06, max_age=0.10, max_age_fail=0.25,
    freeze_ticks=6, stuck_ticks=20, handoff_budget=30.0, veto_persist=0.5, shadow_tol=0.04,
    shadow_persist=0.20, resume_healthy=1.0, min_handoff_margin=0.5, anticipation=0.5,
    sensors={
        RANGE_A: SensorSpec(0.0, 2.0, True, 0.04, (2.0,)),
        RANGE_B: SensorSpec(0.0, 1.5, True, 0.06, (1.5,)),
        CLIFF: SensorSpec(0.0, 0.5, True, 0.03, (0.5,)),
        SPEED: SensorSpec(0.0, 1.0, True, 0.05, (0.0,)),
        BOUNDARY: SensorSpec(0.0, 3.0, True, 0.06, (3.0,)),   # virtual no-go line
    },
)

# Kept from Shadow Lap v1: a brake-by-wire car. The "obstacle" is a stopped
# vehicle ahead, the boundary is a stop line. No cliff sensor.
BRAKE_BY_WIRE = DeviceProfile(
    name="brake_by_wire", dt=0.01, v_max=36.0, v_max_degraded=14.0, decel=6.0, latency=0.15,
    margin=2.0, cliff_lookahead=0.0, cliff_drop=0.0, max_age=0.05, max_age_fail=0.15,
    freeze_ticks=5, stuck_ticks=25, handoff_budget=2.0, veto_persist=0.3, shadow_tol=0.5,
    shadow_persist=0.10, resume_healthy=1.0, min_handoff_margin=1.5, anticipation=1.0, startup_object_speed=15.0, max_object_speed=22.0,
    sensors={
        RANGE_A: SensorSpec(0.0, 150.0, True, 1.5, (150.0,)),    # radar
        RANGE_B: SensorSpec(0.0, 100.0, True, 2.5, (100.0,)),    # camera range estimate
        SPEED: SensorSpec(0.0, 60.0, True, 0.8, (0.0,)),
        BOUNDARY: SensorSpec(0.0, 200.0, True, 2.5, (200.0,)),   # stop line from map
    },
)

# For real bench logs (tools/capture_log.py): one real range sensor; the speed column is a declared
# constant stand-in (the sensor sits still on a bench), so it is exempt from the stuck rule. No cliff,
# boundary or second range sensor, so no shadow checker: this profile tests the health monitor and the
# gate against real sensor noise and dropouts, nothing more.
BENCH_RANGE = ROBOT_MOWER.with_(name="bench_range", sensors={
    RANGE_A: SensorSpec(0.0, 4.0, True, 0.06, (4.0,)),
    SPEED: SensorSpec(0.0, 2.0, True, 0.08, (0.0,), stuck_check=False),
})

PROFILES = {p.name: p for p in (ROBOT_MOWER, ROBOT_VACUUM, BRAKE_BY_WIRE, BENCH_RANGE)}


def get_profile(name: str) -> DeviceProfile:
    try:
        return PROFILES[name]
    except KeyError:
        raise SystemExit(f"unknown profile {name!r}; choose one of {sorted(PROFILES)}")
