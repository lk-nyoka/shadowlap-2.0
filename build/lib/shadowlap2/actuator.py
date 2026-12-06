"""Single-writer actuator guard: how the gate's decision is *enforced*, not just computed.

The guard models the small piece of firmware (or a microcontroller such as an
Arduino) that owns the motor driver. It accepts a speed only inside an
Authorisation that the safety pipeline signed, and it fails to zero on its own:

  * only signed commands move the motor: a planner with direct access but no key is ignored;
  * every authorisation carries a session id and a strictly increasing sequence number,
    so a replayed or reordered command is rejected;
  * every authorisation expires after `ttl` seconds: if the gate crashes, hangs or the link
    drops, the motor stops at the next watchdog check (no command stays valid forever);
  * a hardware STOP input latches zero output until a person resets it, whatever arrives;
  * the guard applies its own hard speed cap and rejects non-finite speeds;
  * after a reboot the guard is unpaired and outputs zero until a new session is paired
    while stopped; authorisations from before the reboot are void;
  * the blade (cutting motor) is enabled only while motion is authorised: STOP, watchdog
    expiry, reboot, a hold or a stop command all disable it. Blade run-down time after
    disable is a property of the real mower and is not modelled here.

Trust boundary. The pairing key is held by the safety pipeline (GateSigner) and the guard only.
The planner never receives it. Expiry is measured on the guard's own clock from when it accepts
a command (`now`, monotonic on real hardware: the Arduino sketch uses millis() + ttl on arrival),
so a delayed or replayed packet cannot revive an old command, and a rollback of the host's clock
does not matter. A signature proves a command came from the safety pipeline unaltered; it does
not prove the command was safe; that is the pipeline's job.

In this repository the guard runs in the same Python process as the planner, so it
*demonstrates* the protocol; it is not a real isolation boundary. A real boundary
needs the guard on separate hardware with the key out of the planner's reach,
plus a hardware pull-down on the driver's enable pin. See docs/HARDWARE-PATH.md and
tools/arduino/actuator_guard/actuator_guard.ino.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import os
from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class Authorisation:
    session: str
    seq: int
    issued_t: float
    expires_t: float
    speed: float
    mac: str

    def body(self) -> bytes:
        return f"{self.session}|{self.seq}|{self.issued_t:.6f}|{self.expires_t:.6f}|{self.speed:.6f}".encode()


class GateSigner:
    """Lives with the safety pipeline. Turns each decision into a short-lived signed authorisation."""

    def __init__(self, key: bytes, session: Optional[str] = None, ttl: float = 0.1):
        self._key = key
        self.session = session or os.urandom(6).hex()
        self.ttl = ttl
        self.seq = 0

    def sign(self, t: float, speed: float) -> Authorisation:
        self.seq += 1
        a = Authorisation(self.session, self.seq, t, t + self.ttl, float(speed), "")
        mac = hmac.new(self._key, a.body(), hashlib.sha256).hexdigest()
        return Authorisation(a.session, a.seq, a.issued_t, a.expires_t, a.speed, mac)


class ActuatorGuard:
    """The only writer to the motor. Everything it does not positively accept means speed 0."""

    def __init__(self, key: bytes, v_cap: float):
        self._key = key
        self.v_cap = v_cap
        self.session: Optional[str] = None
        self.last_seq = 0
        self.current: Optional[Authorisation] = None
        self.stop_latched = False
        self.rejections: dict = {}

    # ---------------------------------------------------------------- pairing
    def pair(self, session: str) -> bool:
        """Accept a new gate session. Only allowed while the motor is stopped."""
        if self.current is not None and self.current.speed > 0.0:
            return self._reject("pair_while_moving")
        self.session, self.last_seq, self.current = session, 0, None
        return True

    def reboot(self):
        """Power cycle: all state is lost; the guard is unpaired and outputs zero."""
        self.session, self.last_seq, self.current = None, 0, None

    # ------------------------------------------------------------------- STOP
    def press_stop(self):
        self.stop_latched = True
        self.current = None

    def person_reset_stop(self):
        self.stop_latched = False

    # -------------------------------------------------------------- commands
    def _reject(self, why: str) -> bool:
        self.rejections[why] = self.rejections.get(why, 0) + 1
        return False

    def accept(self, a, now: float) -> bool:
        if not isinstance(a, Authorisation):
            return self._reject("unsigned")
        good = hmac.new(self._key, a.body(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, a.mac):
            return self._reject("bad_signature")
        if self.session is None or a.session != self.session:
            return self._reject("wrong_session")
        if a.seq <= self.last_seq:
            return self._reject("replayed_or_reordered")
        if not (math.isfinite(a.speed) and a.speed >= 0.0):
            return self._reject("invalid_speed")
        if now > a.expires_t or a.issued_t > now + 1e-6:
            return self._reject("expired_or_future")
        self.last_seq = a.seq
        if self.stop_latched:
            return self._reject("stop_latched")
        self.current = a
        return True

    def blade_enabled(self, now: float) -> bool:
        """The cutting blade runs only while motion is authorised (speed > 0)."""
        return self.output(now)[0] > 0.0

    def output(self, now: float) -> Tuple[float, str]:
        """Speed actually sent to the motor driver at time `now`, and why."""
        if self.stop_latched:
            return 0.0, "stop_latched"
        if self.session is None:
            return 0.0, "unpaired"
        a = self.current
        if a is None:
            return 0.0, "no_authorisation"
        if now > a.expires_t:
            return 0.0, "watchdog_expired"
        return min(a.speed, self.v_cap), "authorised"
