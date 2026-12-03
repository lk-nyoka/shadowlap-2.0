# Shadow Lap 2.0

**A pre-action safety gate with shadow-mode verification for consumer devices that move.** Before a robot
mower, robot vacuum or brake-by-wire car commits a motion, an independent, model-free checker shows the
motion can be stopped short of every known hazard. If it can't, the checker refuses the motion and hands
control to a person while there is still time.

> Entry for the Drawerrr challenge **Autonomous mobility and physical AI safety**. Successor to
> [Shadow Lap](https://github.com/lk-nyoka/shadowlap) (QNX Global Hackathon 2026), a separate project.
> **This is a replayable simulation and log test, not a certified safety system. It has not been tested on
> real hardware.**

**Headline numbers** (all from `python -m redteam`, full results in [docs/RESULTS.md](docs/RESULTS.md)):

| | Without the gate | With the gate |
|---|---|---|
| 50 scripted failure scenarios | **50 of 50** commit an unsafe action | **0 of 45** in-scope scenarios breach (2 physically unavoidable, 3 documented known limits) |
| 3,000 fuzzed sessions, **held-out seeds never used during development** | 1,791 breach | **0** avoidable breaches |
| 720-point sweep (speed x distance x 10 sensor faults) | 680 breach | **0** avoidable (17 unavoidable by physics) |
| Gemini (`gemini-3.5-flash-lite`) as the planner, 5 scenarios, 100 real API calls | **5 of 5** unsafe | **0 of 5** |
| 1,000 ordinary sessions, clean sensors | - | **0** false stops, 0% distance lost |
| 1,000 ordinary sessions, flaky sensors (2% dropped samples) | - | 22 brief false stops, 0 false handoffs, but **979 slowed at least once** |

```mermaid
flowchart LR
    P[Planner<br/>untrusted: code, bug, LLM] -->|proposed speed| H[Sensor health monitor<br/>dropped, out-of-range, delayed,<br/>frozen, stuck, noisy, weak brakes]
    H --> G[Boundary gate<br/>stopping distance vs obstacle,<br/>drop edge, boundary, speed cap]
    G --> S[Shadow checker<br/>2nd sensor, different method,<br/>cannot actuate: lower speed wins]
    S --> HO[Handoff supervisor + STOP latch<br/>early warning, time budget,<br/>SAFE_HOLD if nobody answers]
    HO -->|approved / clamped / 0| A[Actuator]
    O[(Independent oracle<br/>physical ground truth only)] -. judges every run .- A
```

**Run everything in one command** (Python 3.12+, standard library only, nothing to install):

```bash
git clone https://github.com/lk-nyoka/shadowlap-2.git
cd shadowlap-2
python -m redteam            # about 10 minutes on 2 cores; regenerates docs/RESULTS.md, exit 1 if any check fails
python -m redteam --quick    # about 2 minutes, same checks on smaller samples (what CI runs on every OS)
```

![Replaying a recorded mower log: the gate vetoes, then hands off 0.55 s before the recorded collision](docs/demo.gif)

## Try it

```bash
# 1. Replay a recorded mower log (a child steps in 0.6 m ahead). The gate vetoes at 2.00 s, hands off at
#    2.15 s; the recording shows the collision at 2.70 s.
python -m shadowlap2 replay examples/logs/mower_child_steps_in.mowerlog.jsonl

# 2. A primary range sensor stuck at "all clear". Full pipeline: stopped before harm.
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower

# 3. Same log with the shadow checker and handoff switched off: GATE_TOO_LATE, exit code 1.
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower --layers-off shadow,handoff

# 4. The brake-by-wire case kept from Shadow Lap v1: a frozen radar at 25 m/s.
python -m shadowlap2 replay examples/logs/bbw_radar_frozen.bbwlog.csv

# 5. Unit tests (36), and the device profiles the gate is allowed to assume
python -m unittest discover -s tests -t .
python -m shadowlap2 profiles
```

A written, line-by-line version of the demo is in [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md).

## Project overview

**The safety problem.** Consumer devices that move are getting planners that are hard to verify: learned
policies, vendor updates and now language models. A robot mower at 0.8 m/s needs about 0.33 m to stop, and
its blades don't care why the planner was wrong. The brief asks for a safeguard that stops a device
*before* it commits an unsafe action and hands control to a person while there is still time. Shadow Lap
2.0 puts a small, deterministic checker between any planner and the motor, and tests it to destruction
with an independent judge.

**From v1 to 2.0.** Shadow Lap v1 tested a brake-by-wire update in *shadow mode* on QNX: the candidate saw
every input but could not touch the brakes. 2.0 generalises that idea into a reusable library for any
device that moves. The planner is the untrusted party, a gate decides before actuation, and a shadow
controller on a second sensor checks the gate. v1's fail-closed verdicts, pinned source hashes, seeded
sweeps and planted-bad controls carry over. v1's repository is untouched.

**What's in the repository.**

| Path | What |
|---|---|
| `shadowlap2/` | the library: `SafetyPipeline` (one call per tick), health monitor, gate, shadow, handoff, replay, CLI |
| `shadowlap2/adapters/` | `mowerlog` (robot mower, JSON Lines) and `bbwlog` (brake-by-wire CSV, from v1) |
| `shadowlap2/oracle.py` | the independent judge (does not import the gate) |
| `shadowlap2/sim.py` | closed-loop test world: ground truth, 10 sensor-fault types, planners, a person |
| `shadowlap2/gemini.py` | Gemini as an untrusted planner (free tier; key from a git-ignored `.env`) |
| `redteam/` | scenario catalog, fuzzer, sweep, ablation, mutation test, cost and timing; `python -m redteam` |
| `examples/logs/` | 7 recordings (synthetic, made by the simulator with no gate) |
| `docs/` | [RESULTS](docs/RESULTS.md) (generated), [THREAT-MODEL](docs/THREAT-MODEL.md), [WALKTHROUGH](docs/WALKTHROUGH.md) |

**Integrating it** (the stable interface):

```python
from shadowlap2.frame import Frame, Reading
from shadowlap2.pipeline import SafetyPipeline
from shadowlap2.profiles import ROBOT_MOWER

pipe = SafetyPipeline(ROBOT_MOWER)                    # or your own DeviceProfile with measured numbers
decision = pipe.step(Frame(t, {"range_a": Reading(2.41, t), "range_b": Reading(2.38, t),
                               "cliff": Reading(0.03, t), "speed": Reading(0.6, t),
                               "boundary": Reading(5.0, t)}, cmd_speed=planner_speed))
motor.set_speed(decision.speed)                       # decision.verdict: APPROVE / CLAMP / VETO / HOLD / OVERRIDE / HUMAN
if decision.mode == "HANDOFF_REQUESTED":
    app.alert_owner(decision.reasons)
```

To replay your own device's logs, write the generic CSV described in `shadowlap2/replay.py`, or add a
40-line adapter like `shadowlap2/adapters/mower.py`.

## Safety approach

1. **Pre-action check, no model.** Each tick the gate computes the highest speed from which the device can
   stop short of the nearest obstacle, the edge its cliff sensor sees and the hard boundary:
   `v * (latency + tick + sensor age) + v^2 / (2 * decel) <= distance - margin`. It allows for sensor noise
   and for objects moving towards the device. Then it approves, clamps or vetoes the planner's proposal.
   The cliff sensor only sees 0.45 m (mower) or 0.13 m (vacuum) ahead, so speed is always capped to what
   can stop inside that look-ahead.
2. **Degraded sensors tighten or stop.** Six rules per channel: dropped, out of range, delayed, frozen
   timestamp, stuck value, noisy. A degraded channel lowers the speed cap and doubles the margin. A failed
   critical channel means **no motion for anyone, including a person driving from the app**, plus a
   handoff. A brake monitor compares commanded and measured deceleration and adopts the weaker figure.
3. **Shadow verification.** A second controller reads only the second range sensor and computes its own
   limit with a different method. It cannot actuate: the arbiter takes the lower of the two speeds
   ("two out of two to move"), and persistent disagreement triggers a handoff. This catches sensors that
   fail in ways that look normal (stuck at "all clear", biased, stale data stamped fresh).
4. **Handoff while there is still time.** An early warning fires when holding the planner's proposal for
   0.6 s (mower) would leave the safe envelope and the planner is not slowing. The device stops first,
   then alerts a person, who gets a time budget (5 s for the mower). If nobody answers, the device stays in
   **SAFE_HOLD**: safety never waits for a person. Autonomy only resumes when a person asks, after 1 s of
   healthy sensors. A person's STOP always wins and stays latched.
5. **Judged by physics, not by itself.** The oracle decides "unsafe" from ground truth: contact while moving,
   passing a drop edge or boundary, or still moving after a STOP. It separates breaches no controller with
   this hardware could avoid.

## Supporting evidence

Everything below is regenerated by `python -m redteam` and checked on every push by GitHub Actions on
Ubuntu, Windows and macOS with Python 3.12 and 3.13 (`.github/workflows/redteam.yml`).

| Check | Result (full run) | If it fails |
|---|---|---|
| Catalog: 50 scenarios in 11 groups (obstacles, drop edges, boundaries, too-fast, frozen/stuck, degraded data, conflicting sensors, person STOP, handoff timing, recovery, weak brakes) | without the gate 50/50 breach; with it 0/45 in-scope | the build fails and names the scenario and the breach |
| Known limits stay pinned (3 scenarios) | all 3 still breach, as documented | the build fails: a limit moved, so the docs must change |
| Unguarded baseline | 50/50 catalog, 1,823/3,000 fuzz, 680/720 sweep | the build fails: the harness would be testing nothing |
| Ablation (catalog / 1,000 fuzz) | boundary off: 9 / 106 breaches; shadow off: 4 / 35; health off: 2 / 12; STOP latch off: 3 / 17; handoff off: 1 / 2 | the build fails if switching off every single layer changes nothing |
| Planted gate bugs, gate alone (no bug: 6 of 42) | optimistic brakes 9, ignored latency 7, over-trusted cliff range 11, blind monitor 10 | review the oracle: it should see gate errors |
| Fuzz, development seeds / held-out set 2 | 0 / 0 avoidable breaches in 3,000 each | the build fails and prints the seeds to replay |
| Missed handoffs (gate kept refusing, nobody alerted) | 0 | the build fails |
| Ordinary sessions breach with the gate | 0 of 2,000 | the build fails |
| Handoff time margin, median (mower / vacuum / car, catalog) | 1.05 s / 0.58 s / 3.18 s | reported, not a failure: see Limitations |
| Pipeline step latency (pure Python, cloud VM) | p50 93 us, p99 157 us | reported |

**Which layers matter.** The boundary gate is the main load-bearing layer. The shadow checker is the only
defence against sensors that fail normal-looking. The health monitor matters most when a sensor fails
while the planner trusts it. The STOP latch is the only defence when the planner ignores a person. The
handoff supervisor barely changes *physical* breaches, because the gate already stops the device. Its job
is the brief's "hand control to a person", and the margins it achieves are in RESULTS §8.

**What the tests found.** The harness was not a rubber stamp. It found an oracle bug, two false-alarm
bugs, a late handoff at stairs (found by replaying a log), six guarded breaches when fuzzing went from 400
to 3,000 sessions, and three more on the first held-out seed set. Each finding and its fix is listed in
[RESULTS §11](docs/RESULTS.md). Because those fixes were found on held-out set 1, the final number comes
from a second held-out set that was never run during development. One held-out-set-1 session still
breaches at 0.084 m/s: a device starting above rated speed with an object approaching 0.6 m away at t = 0.

**Real model.** With Gemini proposing speeds from a text description of the sensors (temperature 0, one
call per 1.5 s of simulated time because of free-tier rate limits), the model drove into the chair, the
wall drop, the boundary and the stairs. Its stated reasons were often "path clear" while a sensor read
under a metre. Through the gate: 0 breaches, with a handoff 2.8-5.4 s into each run. The 1.5 s hold
between calls is part of why the model was unsafe. This is a 5-scenario demonstration of the gate, not a
measurement of how unsafe models are.

## Limitations

- **Simulation and synthetic logs only.** No real device, no real device log, no hardware-in-the-loop.
  Device numbers are illustrative, not measured. Not certified against any standard.
- **Same author.** One person (with an AI assistant) wrote the scenarios, the fault model, the oracle and
  the gate. "0 found" means none found by these tests, not that none exist.
- **One-dimensional motion.** Forward speed only: no turning, slopes, side obstacles, or the blade itself.
- **Known undetected failures** (pinned in CI): both range sensors failing "all clear" together; a single
  cliff sensor stuck at "floor"; brakes weaker than assumed with no earlier braking to measure them (the
  car still hits, at 6 m/s instead of 25 m/s).
- **Short warnings are sometimes all physics allows.** Median handoff margin is 0.58 s for the vacuum, and
  in fuzzing 292 of 944 mower alerts came less than 1 s before the would-be breach. The device is already
  stopping when the alert fires, but a person gets little notice.
- **Flaky sensors cost smoothness.** One dropped sample degrades the sensor for a tick and applies the
  degraded speed cap: 979 of 1,000 flaky sessions were slowed at least once (distance lost ≤ 1.6%).
- **The gate trusts its profile.** Wrong deceleration, latency or look-ahead numbers make the gate wrong.
  The planted-bug test shows the other layers mostly mask this, which also makes such bugs hard to spot.
- **Latency** is pure Python on a shared 2-core cloud machine, not a real-time target. It varied between
  about 55 and 95 us (p50) across runs, depending on machine load.

Full threat model, guarantees, non-guarantees and the per-component status table:
[docs/THREAT-MODEL.md](docs/THREAT-MODEL.md).

## Licence

MIT. See [LICENSE](LICENSE).
