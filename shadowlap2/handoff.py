"""Handoff supervisor and person-STOP latch.

States:
  AUTO               the autonomy drives, through the gate
  HANDOFF_REQUESTED  the device is stopping; a person has been alerted and has
                     `handoff_budget` seconds to acknowledge
  HUMAN_CONTROL      a person acknowledged and drives; hard limits from
                     healthy sensors still apply
  SAFE_HOLD          nobody acknowledged in time: the device stays stopped
  STOPPED_BY_PERSON  a person pressed STOP; latched until they resume

Autonomy only comes back on an explicit resume from a person, and only after
the sensors have been healthy for `resume_healthy` seconds.
"""
from __future__ import annotations

from typing import List, Optional

from .frame import (AUTO, HANDOFF_REQUESTED, HUMAN_CONTROL, SAFE_HOLD, STOPPED_BY_PERSON, Frame)
from .profiles import DeviceProfile


class HandoffSupervisor:
    def __init__(self, profile: DeviceProfile, use_timer: bool = True, use_override: bool = True):
        self.p = profile
        self.use_timer = use_timer
        self.use_override = use_override
        self.mode = AUTO
        self.requested_at: Optional[float] = None
        self.first_request: Optional[float] = None
        self.healthy_s = 0.0
        self.events: List[tuple] = []

    def _go(self, t: float, mode: str, why: str):
        if mode != self.mode:
            self.events.append((t, self.mode, mode, why))
            self.mode = mode

    def step(self, frame: Frame, triggers: List[str], healthy: bool) -> str:
        t = frame.t
        self.healthy_s = self.healthy_s + self.p.dt if healthy else 0.0

        if self.use_override:
            if frame.human_stop:
                self._go(t, STOPPED_BY_PERSON, "person pressed STOP")
                return self.mode
            if self.mode == STOPPED_BY_PERSON:
                if frame.human_resume:
                    self._go(t, AUTO if healthy else SAFE_HOLD, "person released STOP")
                return self.mode

        if not self.use_timer:
            return self.mode   # ablation: no handoff state machine at all

        if self.mode == AUTO and triggers:
            self.requested_at = t
            if self.first_request is None:
                self.first_request = t
            self._go(t, HANDOFF_REQUESTED, ";".join(triggers))
        elif self.mode == HANDOFF_REQUESTED:
            if frame.human_ack:
                self._go(t, HUMAN_CONTROL, "person acknowledged")
            elif t - self.requested_at >= self.p.handoff_budget - 1e-9:
                self._go(t, SAFE_HOLD, "no acknowledgement within budget")
        elif self.mode == SAFE_HOLD and frame.human_ack:
            self._go(t, HUMAN_CONTROL, "person acknowledged (late)")

        if self.mode in (HUMAN_CONTROL, SAFE_HOLD) and frame.human_resume:
            if self.healthy_s >= self.p.resume_healthy - 1e-9 and not triggers:
                self._go(t, AUTO, "person resumed autonomy; sensors healthy")
        return self.mode
