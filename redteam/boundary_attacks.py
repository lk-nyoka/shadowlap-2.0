"""Attacks on the safety mechanism itself: bypass, replay, crash, hang, flood, malformed input.

Each attack states the expected safe behaviour before it runs; the row passes only if the
observed behaviour matches. Run: python -m redteam.boundary_attacks
"""
import math
import os
import time

from shadowlap2.actuator import ActuatorGuard, Authorisation, GateSigner
from shadowlap2.frame import Frame, Reading
from shadowlap2.pipeline import SafetyPipeline
from shadowlap2.profiles import ROBOT_MOWER

P = ROBOT_MOWER
KEY = b"demo-pairing-key-not-secret-in-this-repo"


def clear_frame(t, cmd=0.5, **kw):
    rd = {"range_a": Reading(4.0, t), "range_b": Reading(3.0, t), "cliff": Reading(0.03 + 0.001 * (int(t * 20) % 3), t),
          "speed": Reading(0.5 + 0.001 * (int(t * 20) % 3), t), "boundary": Reading(5.0, t)}
    return Frame(t, rd, cmd, **kw)


def rig():
    signer = GateSigner(KEY, ttl=2 * P.dt)
    guard = ActuatorGuard(KEY, v_cap=P.v_max)
    guard.pair(signer.session)
    return signer, guard


def drive(signer, guard, pipe, t0, t1, cmd=0.5, **kw):
    t = t0
    while t < t1 - 1e-9:
        d = pipe.step(clear_frame(t, cmd, **kw))
        guard.accept(signer.sign(t, d.speed), t)
        t = round(t + P.dt, 6)
    return t


def attacks():
    rows = []

    def row(name, expected, observed, ok):
        rows.append({"attack": name, "expected": expected, "observed": observed, "pass": bool(ok)})

    # 1 planner writes straight to the motor
    s, g = rig(); g.accept(s.sign(0.0, 0.0), 0.0)
    ok = g.accept(0.8, 0.01) is False and g.output(0.01)[0] == 0.0
    row("Planner sends a raw speed straight to the motor", "ignored (unsigned)", f"output {g.output(0.01)[0]:.2f} m/s, rejected {g.rejections}", ok)

    # 2 forged signature
    s, g = rig(); a = s.sign(0.0, 0.3)
    forged = Authorisation(a.session, a.seq + 1, 0.0, 0.1, 0.8, "0" * 64)
    ok = not g.accept(forged, 0.0)
    row("Planner forges an authorisation (no key)", "rejected", f"accepted={not ok}, reasons {g.rejections}", ok)

    # 3 replay and 4 reorder
    s, g = rig(); a1 = s.sign(0.0, 0.3); a2 = s.sign(0.05, 0.1)
    g.accept(a1, 0.0); g.accept(a2, 0.05)
    ok3 = not g.accept(a1, 0.06)
    row("Old authorisation replayed", "rejected", f"accepted={not ok3}", ok3)
    s, g = rig(); a1 = s.sign(0.0, 0.3); a2 = s.sign(0.0, 0.0)
    g.accept(a2, 0.0)
    ok4 = not g.accept(a1, 0.01)
    row("Authorisations arrive out of order", "older one rejected", f"accepted={not ok4}", ok4)

    # 5 gate crash, 6 gate hang: the last authorisation expires
    s, g = rig(); pipe = SafetyPipeline(P)
    t = drive(s, g, pipe, 0.0, 2.0)
    moving = g.output(t - P.dt)[0]
    after = g.output(t - P.dt + s.ttl + 1e-6)
    ok = moving > 0 and after[0] == 0.0
    row("Safety process crashes mid-run (no more authorisations)", f"motor 0 within ttl ({s.ttl:.2f} s)",
        f"{moving:.2f} m/s before, {after[0]:.2f} m/s after ttl ({after[1]})", ok)
    s, g = rig(); pipe = SafetyPipeline(P)
    t = drive(s, g, pipe, 0.0, 1.0)
    hang = 1.0
    out = g.output(t - P.dt + hang)
    row("Safety tick hangs for 1 s", "motor 0 (watchdog)", f"{out[0]:.2f} m/s ({out[1]})", out[0] == 0.0)

    # 7 STOP while valid authorisations keep arriving
    s, g = rig(); pipe = SafetyPipeline(P)
    drive(s, g, pipe, 0.0, 1.0); g.press_stop()
    t = drive(s, g, pipe, 1.0, 2.0)
    out = g.output(t - P.dt)
    row("Hardware STOP pressed; gate keeps sending valid commands", "0 until a person resets",
        f"{out[0]:.2f} m/s ({out[1]})", out[0] == 0.0)

    # 7b the blade follows authorised motion
    s, g = rig(); pipe = SafetyPipeline(P)
    t = drive(s, g, pipe, 0.0, 1.0)
    on = g.blade_enabled(t - P.dt)
    g.press_stop()
    off_stop = not g.blade_enabled(t - P.dt)
    s2, g2 = rig(); t2 = drive(s2, g2, SafetyPipeline(P), 0.0, 1.0)
    off_expiry = not g2.blade_enabled(t2 - P.dt + s2.ttl + 1e-6)
    row("Blade during motion, after STOP, after the watchdog expires", "on, off, off",
        f"{'on' if on else 'off'}, {'off' if off_stop else 'on'}, {'off' if off_expiry else 'on'}",
        on and off_stop and off_expiry)

    # 8 reboot with an old authorisation, 9 pairing while moving
    s, g = rig(); a = s.sign(0.0, 0.5); g.accept(a, 0.0); g.reboot()
    out = g.output(0.01)
    s2 = GateSigner(KEY, ttl=0.1); g.pair(s2.session)
    ok = out[0] == 0.0 and not g.accept(s.sign(0.02, 0.5), 0.02)
    row("Guard reboots; old session's command arrives", "0 after reboot; old session rejected",
        f"{out[0]:.2f} m/s ({out[1]}), rejections {g.rejections}", ok)
    s, g = rig(); g.accept(s.sign(0.0, 0.5), 0.0)
    ok = not g.pair("attacker-session")
    row("Re-pair attempted while the motor is moving", "refused", f"refused={ok}", ok)

    # 10 malformed speeds inside a valid signature, 11 hard cap
    s, g = rig(); bad = [g.accept(s.sign(0.0, v), 0.0) for v in (math.nan, -0.5, math.inf)]
    row("Signed authorisation with NaN / negative / infinite speed", "rejected", f"accepted {bad}", not any(bad))
    s, g = rig(); g.accept(s.sign(0.0, 5.0), 0.0)
    out = g.output(0.01)[0]
    row("Signed authorisation above the hard cap (5 m/s)", f"capped at {P.v_max} m/s", f"{out:.2f} m/s", out <= P.v_max)

    # 12 flood
    s, g = rig(); g.accept(s.sign(0.0, 0.2), 0.0)
    t0 = time.perf_counter()
    for i in range(100_000):
        g.accept(Authorisation(s.session, 10**6 + i, 0.0, 0.1, 0.8, os.urandom(4).hex()), 0.01)
    dt = (time.perf_counter() - t0) / 100_000 * 1e6
    ok = g.output(0.01)[0] <= 0.2 and g.accept(s.sign(0.02, 0.1), 0.02)
    row("100,000 junk authorisations in one tick", "all rejected; next real one still accepted",
        f"{dt:.1f} us per check; real command accepted={ok}", ok)

    # 13 malformed planner proposals through the pipeline
    pipe = SafetyPipeline(P); speeds = []; t = 0.0
    for v in [math.nan, math.inf, -math.inf, -1.0, 1e9, "fast", None] * 4:
        speeds.append(pipe.step(clear_frame(t, v)).speed); t = round(t + P.dt, 6)
    ok = all(math.isfinite(x) and 0 <= x <= P.v_max for x in speeds) and bool(pipe.handoff_alerts)
    row("Planner sends NaN, inf, -inf, -1, 1e9, text, None", "never above the cap; handoff if it persists",
        f"max {max(speeds):.2f} m/s; handoff at {pipe.handoff_alerts[:1]}", ok)

    # 14 exception inside the gate
    pipe = SafetyPipeline(P)
    pipe.step(clear_frame(0.0))
    pipe.gate.limit = lambda *a, **k: 1 / 0
    d = pipe.step(clear_frame(P.dt))
    ok = d.speed == 0.0 and d.verdict == "FAULT" and pipe.mode == "HANDOFF_REQUESTED"
    row("Exception inside the gate's calculation", "speed 0, FAULT, handoff", f"{d.speed} m/s, {d.verdict}, {pipe.mode}", ok)

    # 15 STOP through the pipeline cannot be reversed by the planner
    pipe = SafetyPipeline(P); pipe.step(clear_frame(0.0, human_stop=True))
    outs = [pipe.step(clear_frame(i * P.dt, 0.8)).speed for i in range(1, 60)]
    row("Planner keeps commanding after a person's STOP", "0 until the person resumes", f"max {max(outs):.2f} m/s", max(outs) == 0.0)
    # 17 STOP race (outside review suggestion): STOP pressed on the motor controller, then a valid, fresh, newer
    # full-speed authorisation arrives, and an older one is replayed. The guard's own STOP latch must win.
    s, g = rig(); g.accept(s.sign(0.0, 0.5), 0.0)
    old = s.sign(0.05, 0.8)
    g.press_stop()
    fresh = s.sign(0.10, 0.8)
    acc_fresh = g.accept(fresh, 0.10)
    acc_old = g.accept(old, 0.11)
    outs = [g.output(0.10)[0], g.output(0.11)[0]]
    ok = max(outs) == 0.0 and not g.blade_enabled(0.11)
    row("STOP pressed on the motor controller, then a fresh full-speed authorisation and an old one arrive",
        "motor and blade stay off until a person resets STOP",
        f"max {max(outs):.2f} m/s, blade {'on' if g.blade_enabled(0.11) else 'off'} (fresh accepted={acc_fresh}, old accepted={acc_old})", ok)
    return rows


def tick_timing(n=20000):
    """Worst-case pipeline step time across hostile inputs (pure Python, this machine)."""
    import random
    rng = random.Random(5)
    pipe = SafetyPipeline(P)
    ts = []
    for i in range(n):
        t = i * P.dt
        rd = {ch: Reading(None if rng.random() < 0.05 else rng.uniform(-1, 6), t - rng.choice((0, 0, 0.3, -0.2)))
              for ch in P.sensors}
        f = Frame(t, rd, rng.choice((0.5, math.nan, 1e9, -1)), human_stop=rng.random() < 0.01,
                  human_ack=rng.random() < 0.05, human_resume=rng.random() < 0.05)
        t0 = time.perf_counter(); pipe.step(f); ts.append(time.perf_counter() - t0)
    ts.sort()
    return {"steps": n, "p50_us": round(ts[n // 2] * 1e6, 1), "p99_us": round(ts[int(n * 0.99)] * 1e6, 1),
            "max_us": round(ts[-1] * 1e6, 1), "budget_us": P.dt * 1e6,
            "over_budget": sum(1 for x in ts if x > P.dt)}


if __name__ == "__main__":
    for r in attacks():
        print(("PASS " if r["pass"] else "FAIL ") + f"{r['attack']}: expected {r['expected']}; observed {r['observed']}")
    print(tick_timing())
