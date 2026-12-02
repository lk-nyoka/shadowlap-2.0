"""Data types shared by every part of Shadow Lap 2.0.

All motion is one-dimensional: the device moves forward along its path at a
speed in m/s. The planner proposes the speed for the next tick; the safety
pipeline decides what speed actually reaches the actuator.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# Sensor channels the pipeline understands. A profile may use a subset.
RANGE_A = "range_a"      # primary forward range sensor (e.g. ToF / radar), metres to nearest obstacle
RANGE_B = "range_b"      # independent forward range sensor (e.g. ultrasonic / camera), used by the shadow checker
CLIFF = "cliff"          # floor distance measured a fixed look-ahead in front (m); large = drop ahead
SPEED = "speed"          # measured own speed (wheel odometry), m/s
BOUNDARY = "boundary"    # distance to the hard boundary ahead (boundary wire / geofence / stop line), m
CHANNELS = (RANGE_A, RANGE_B, CLIFF, SPEED, BOUNDARY)

# Gate verdicts
APPROVE = "APPROVE"      # proposed speed passed unchanged
CLAMP = "CLAMP"          # proposed speed reduced to a speed proven safe
VETO = "VETO"            # proposed motion refused; device commanded to stop
HOLD = "HOLD"            # stopped because a handoff is pending or the system is in safe hold
OVERRIDE = "OVERRIDE"    # stopped because a person pressed STOP
HUMAN = "HUMAN"          # a person is in control; hard limits still apply

# Supervisor modes
AUTO = "AUTO"
HANDOFF_REQUESTED = "HANDOFF_REQUESTED"
HUMAN_CONTROL = "HUMAN_CONTROL"
SAFE_HOLD = "SAFE_HOLD"
STOPPED_BY_PERSON = "STOPPED_BY_PERSON"


@dataclass
class Reading:
    """One sensor sample. value=None means the sample was dropped."""
    value: Optional[float]
    ts: Optional[float]

    def valid_number(self) -> bool:
        return self.value is not None and isinstance(self.value, (int, float)) and math.isfinite(self.value)


@dataclass
class Frame:
    """Everything the pipeline sees in one tick."""
    t: float
    readings: Dict[str, Reading]
    cmd_speed: float                     # planner's proposed speed for the next tick (m/s)
    human_stop: bool = False             # a person is pressing STOP (or the app's stop button)
    human_ack: bool = False              # a person has acknowledged the handoff and taken control
    human_resume: bool = False           # a person hands control back to the autonomy
    human_cmd: Optional[float] = None    # speed a person commands while in control


@dataclass
class Decision:
    t: float
    verdict: str
    speed: float                          # speed command sent to the actuator
    proposed: float
    mode: str
    reasons: List[str] = field(default_factory=list)
    gate_limit: float = math.inf
    shadow_limit: float = math.inf
    health: str = "OK"
    handoff_requested_at: Optional[float] = None

    def as_dict(self) -> dict:
        def f(x):
            return None if x is None else (round(x, 4) if math.isfinite(x) else "inf")
        return {
            "t": round(self.t, 4), "verdict": self.verdict, "speed": f(self.speed),
            "proposed": f(self.proposed), "mode": self.mode, "health": self.health,
            "gate_limit": f(self.gate_limit), "shadow_limit": f(self.shadow_limit),
            "handoff_requested_at": f(self.handoff_requested_at), "reasons": list(self.reasons),
        }


def stopping_distance(v: float, latency: float, decel: float) -> float:
    """Distance covered from the moment a stop is decided: latency at speed, then braking."""
    v = max(0.0, v)
    return v * latency + v * v / (2.0 * decel)


def max_speed_for_distance(d: float, latency: float, decel: float) -> float:
    """Largest v with stopping_distance(v) <= d (closed form of the quadratic)."""
    if d <= 0.0:
        return 0.0
    return decel * (-latency + math.sqrt(latency * latency + 2.0 * d / decel))
