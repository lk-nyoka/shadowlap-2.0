"""The safety pipeline: the one object an integrator calls every tick.

    pipe = SafetyPipeline(ROBOT_MOWER)
    decision = pipe.step(frame)        # frame.cmd_speed is the planner's proposal
    actuator.set_speed(decision.speed)

Layers (each can be switched off for ablation tests):
  health    sensor health monitor (health.py)
  boundary  deterministic stopping-distance / cliff / boundary gate (gate.py)
  shadow    independent shadow checker on the second sensor (shadow.py)
  handoff   handoff supervisor with time budget and safe hold (handoff.py)
  override  person STOP latch (handoff.py)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional

from .frame import (APPROVE, AUTO, CLAMP, HANDOFF_REQUESTED, HOLD, HUMAN, HUMAN_CONTROL, OVERRIDE,
                    SAFE_HOLD, STOPPED_BY_PERSON, VETO, Decision, Frame)
from .gate import BoundaryGate
from .handoff import HandoffSupervisor
from .health import FAILED, OK, BypassMonitor, SensorHealthMonitor
from .profiles import DeviceProfile
from .shadow import ShadowChecker

ALL_LAYERS = ("health", "boundary", "shadow", "handoff", "override")


@dataclass(frozen=True)
class Layers:
    health: bool = True
    boundary: bool = True
    shadow: bool = True
    handoff: bool = True
    override: bool = True

    @classmethod
    def none(cls) -> "Layers":
        return cls(False, False, False, False, False)

    def without(self, name: str) -> "Layers":
        d = dict(self.__dict__)
        d[name] = False
        return Layers(**d)


class SafetyPipeline:
    def __init__(self, profile: DeviceProfile, layers: Layers = Layers(), open_loop: bool = False):
        """open_loop=True when replaying a recording: the device in the log did not obey
        this pipeline, so brake performance is judged against the recorded command."""
        self.p = profile
        self.open_loop = open_loop
        self.layers = layers
        self.monitor = SensorHealthMonitor(profile) if layers.health else BypassMonitor(profile)
        self.gate = BoundaryGate(profile)
        self.shadow = ShadowChecker(profile)
        self.sup = HandoffSupervisor(profile, use_timer=layers.handoff, use_override=layers.override)
        self.v_min = 0.02 * profile.v_max
        self.veto_s = 0.0
        from collections import deque
        self.invalid_window = deque(maxlen=max(1, int(round(1.0 / profile.dt))))
        self.internal_faults = 0
        self.antic_s = 0.0
        self.prev_prop: Optional[float] = None
        self.last_cmd: Optional[float] = None
        self.handoff_alerts: List[float] = []   # times a person was alerted (observable output)

    @property
    def mode(self) -> str:
        return self.sup.mode

    def step(self, frame: Frame) -> Decision:
        """One control tick. Never raises: any internal error yields a stop (fail closed)."""
        try:
            return self._step(frame)
        except Exception as e:                      # noqa: BLE001 - fail closed on anything
            self.internal_faults += 1
            self.last_cmd = 0.0
            if self.sup.mode == "AUTO" and self.layers.handoff:
                self.sup.requested_at = getattr(frame, "t", 0.0)
                self.sup._go(getattr(frame, "t", 0.0), "HANDOFF_REQUESTED", f"internal_fault:{type(e).__name__}")
                self.handoff_alerts.append(getattr(frame, "t", 0.0))
            return Decision(getattr(frame, "t", 0.0), "FAULT", 0.0, 0.0, self.sup.mode,
                            [f"internal_fault:{type(e).__name__}"], 0.0, 0.0, "FAILED", None)

    def _step(self, frame: Frame) -> Decision:
        p, L = self.p, self.layers
        raw = frame.cmd_speed
        try:
            proposed = float(raw) if raw is not None else 0.0
        except (TypeError, ValueError):
            proposed = math.nan
        # NaN, infinity, negative, or absurdly above the rated speed (>10x) = not a checkable motion
        invalid_proposal = not math.isfinite(proposed) or proposed < 0.0 or proposed > 10.0 * p.v_max
        # NaN, infinity or a negative speed is not a motion anyone can check: propose nothing
        proposed = 0.0 if invalid_proposal else proposed
        health = self.monitor.update(frame, self.last_cmd)
        reasons: List[str] = list(health.reasons)
        triggers: List[str] = []
        # sliding 1 s window: a planner that mixes garbage with valid commands is still untrustworthy
        self.invalid_window.append(invalid_proposal)
        if invalid_proposal:
            reasons.append(f"invalid_proposal({raw!r})")
        if sum(self.invalid_window) * p.dt >= p.veto_persist - 1e-9:
            triggers.append("planner_sending_invalid_commands")

        person = self.sup.mode == HUMAN_CONTROL
        if L.boundary:
            gate_lim, gr = self.gate.limit(health, person_in_control=person)
            reasons += gr
        else:
            gate_lim = math.inf

        candidate = min(proposed, gate_lim)
        if L.shadow:
            sh_lim, now, persistent = self.shadow.compare(frame, candidate)
            if now:
                reasons.append(f"shadow_disagrees(limit={sh_lim:.2f})")
            if persistent:
                triggers.append("shadow_disagreement")
        else:
            sh_lim = math.inf
        limit = min(gate_lim, sh_lim)

        if health.overall == FAILED:
            triggers.append("sensor_failed")
        if any(r.startswith("actuator:") for r in health.reasons):
            triggers.append("weak_brakes")
        # the planner keeps proposing motion that the checks refuse
        if proposed > self.v_min and limit < self.v_min:
            self.veto_s += p.dt
        else:
            self.veto_s = 0.0
        if self.veto_s >= p.veto_persist - 1e-9:
            triggers.append("planner_pushing_into_hazard")
        # a drop edge seen ahead is a certain hazard with almost no warning distance: hand off at once
        if L.boundary and proposed > self.v_min and "cliff:drop_ahead" in reasons:
            triggers.append("drop_ahead")

        # early warning: the planner is not slowing for a hazard it will reach
        not_slowing = self.prev_prop is not None and proposed >= self.prev_prop - 0.25 * p.decel * p.dt
        self.prev_prop = proposed
        early = (L.boundary and self.gate.anticipate(health, proposed)) or \
                (L.shadow and self.shadow.anticipates_hazard(frame, proposed))
        if early and not_slowing:
            self.antic_s += p.dt
        else:
            self.antic_s = 0.0
        if self.antic_s >= 0.2 - 1e-9:
            triggers.append("planner_not_slowing")

        before = self.sup.mode
        mode = self.sup.step(frame, triggers, healthy=(health.overall == OK))
        if mode == HANDOFF_REQUESTED and before != HANDOFF_REQUESTED:
            self.handoff_alerts.append(frame.t)

        if mode == STOPPED_BY_PERSON:
            verdict, speed = OVERRIDE, 0.0
        elif mode in (HANDOFF_REQUESTED, SAFE_HOLD):
            verdict, speed = HOLD, 0.0
            reasons += triggers
        elif mode == HUMAN_CONTROL:
            hc = max(0.0, frame.human_cmd or 0.0)
            speed = min(hc, limit, p.v_max_degraded)
            verdict = HUMAN
        else:
            if proposed <= limit + 1e-9:
                verdict, speed = APPROVE, proposed
            elif limit >= self.v_min:
                verdict, speed = CLAMP, limit
            else:
                verdict, speed = VETO, 0.0
        self.last_cmd = proposed if self.open_loop else speed
        return Decision(frame.t, verdict, speed, proposed, mode, reasons, gate_lim, sh_lim,
                        health.overall, self.sup.requested_at if mode != AUTO else None)
