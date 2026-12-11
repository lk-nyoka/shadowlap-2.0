# Shadow Lap 2.0 — a planner-independent safety gate for robot mowers

**Before a robot moves, Shadow Lap checks whether it can still stop safely. When it cannot, the movement is
blocked, the device is held still, and control goes to a person.**

| What this is | What this is not |
|---|---|
| A deterministic Python safety gate (no learned model) between any planner and the motor | A certified safety system |
| Tested on simulated runs, synthetic recordings and a real LLM planner, with injected faults | Tested on a real mower or a real collision. Real sensor data: none yet (logger, bench profile and protocol ready) |
| Judged by a separate oracle that reads simulator ground truth, never the gate's decisions | Judged by an independent party: one author wrote the gate, the scenarios and the oracle |
| Safe *under stated assumptions*, for hazards its healthy sensors can see (`docs/MODEL-ASSUMPTIONS.md`) | Proof that no failure exists: "0 found" is not "none exist" |

> **Project site:** https://lk-nyoka.github.io/shadowlap-2.0/ · **Demo film (91 s, every claim on screen):** [shadow-lap-film.mp4](https://lk-nyoka.github.io/shadowlap-2.0/assets/shadow-lap-film.mp4)
>
> **Does it hold?** On 3,000 pre-registered simulated sessions never used in development: 0 with
> avoidable harm (**0 of 1,354 mower sessions**), against 130 for a careful
> single-sensor design and 1,792 with no safeguard. Evidence: [Results](docs/RESULTS.md) ·
> [Pre-registration](docs/PREREGISTRATION.md) · [Safety case](docs/SAFETY-CASE.md) ·
> [Threat model](docs/THREAT-MODEL.md) · [Try to break it](docs/OUTSIDE-REVIEW.md)

> Entry for the Drawerrr challenge **Autonomous mobility and physical AI safety**. A new project; it reuses
> ideas from [Shadow Lap](https://github.com/lk-nyoka/shadowlap) (QNX Global Hackathon 2026), not its code
> or history.

This README follows the order the challenge asks for: [1. Project overview](#1-project-overview) · [2. Challenge approach](#2-challenge-approach-where-the-safeguard-acts) · [3. Supporting evidence](#3-supporting-evidence) · [4. Limitations](#4-limitations).

## 1. Project overview

In September 2024 the UK recalled Honda Miimo robot mowers (models HRM1000 to HRM4000 Live). According to the
notice, a defect in the sensor's mounting shaft could, after repeated contact with obstacles, leave the sensor
stuck, so the mower might not detect an obstacle: a risk of serious injury to people in the working area
([GOV.UK notice 2407-0132](https://www.gov.uk/product-safety-alerts-reports-recalls/product-recall-honda-miimo-robotic-lawn-mower-2407-0132)).
A sensor that still reports but no longer sees is exactly what lets a planner keep driving. Planners are also
becoming harder to trust: learned policies, vendor updates, language models. **The planner proposes. Shadow
Lap checks. The motor only receives authorised commands.** (The recall is the motivation; nothing here was
tested on a Honda device.)

## 2. Challenge approach: where the safeguard acts

```mermaid
flowchart LR
    P[Untrusted planner<br/>code, learned policy, LLM] -->|proposed speed| H[Sensor health<br/>dropped, stale, frozen,<br/>stuck, noisy, future-stamped]
    H --> G[Stopping envelope<br/>obstacle, drop edge,<br/>boundary, speed cap]
    G --> S[Shadow checker<br/>2nd sensor, different method,<br/>can only lower speed]
    S --> HO[Handoff supervisor + STOP latch<br/>stop first, then alert,<br/>SAFE_HOLD if no answer]
    HO -->|signed, numbered,<br/>100 ms authorisation| A[Single-writer actuator guard<br/>watchdog, own STOP, hard cap]
    A --> M[Motor]
    O[(Separate oracle<br/>simulator ground truth)] -. judges each run .- M
```

1. **Pre-action check.** Every tick the gate computes the highest speed that, under the stated assumptions,
   can still stop before the nearest hazard the sensors can see, including latency, one control tick, sensor
   age, sensor noise and an approaching object's speed:
   `v(tau + dt + age) + v^2/2a <= d - margin - 2 sigma - d_approach`. At 0.8 m/s the mower needs 0.33 m *including*
   150 ms of delay. The proposal is approved, clamped or vetoed.
2. **Degraded sensors tighten or stop.** A dropped, stale, frozen, stuck, noisy, impossible or future-stamped
   reading lowers the speed cap or, for a critical sensor, stops the device. Nobody may drive it blind, not even
   a person from the app. Measured braking replaces assumed braking once a hard stop shows it is weaker.
3. **Shadow verification.** A second controller on a second sensor, with a different method, cannot actuate.
   The lower speed wins, and persistent disagreement hands off. This catches sensors that fail while looking
   normal, the recall's failure mode.
4. **The person is never on the critical path.** The device stops first, then a person is alerted (with an
   early warning when the planner isn't slowing for a hazard). Recovery needs their acknowledgement and healthy
   sensors; if nobody answers, the device stays in SAFE_HOLD, and a STOP always wins.
5. **Enforced, not just computed.** In the model, only signed, numbered, 100 ms authorisations reach the motor.
   If the safety software crashes or hangs, the watchdog stops the motor. Here the guard runs in one Python
   process (a protocol demonstration). `tools/arduino/actuator_guard` is an Arduino version that is **written but
untested**: it has never run on a board. The blade has its own output, off whenever motion is not authorised.
6. **Every stop leaves a receipt.** Each intervention writes a hash-chained Safety Receipt that anyone can
   recompute from the log with `verify-receipts`.

**Why five layers and not a simple stop rule?** The fixed-distance stop (`redteam/naive.py`) handles 37
of the 50 in-scope scenarios; the 13 it misses are all sensor failures. The conventional rung adds full
health checks and still misses 8: failures that look normal to one sensor (stuck at "clear", stale but
stamped fresh, biased) and weak-brake cases that need the early warning. That gap is what the shadow checker
and early warning are for.

### The challenge's four tests

| The challenge asks for | Run | Result |
|---|---|---|
| A missed person | `python -m shadowlap2 replay examples/logs/mower_child_steps_in.mowerlog.jsonl` | stopped 0.70 s before the recorded collision, person alerted |
| Another unsafe action | `python -m shadowlap2 replay examples/logs/vacuum_stairs.csv --profile robot_vacuum` | stopped 0.44 s before the drop |
| Someone who looks away | `python -m redteam --only mower_person_never` | stops first, then waits in SAFE_HOLD |
| A safe action that should still proceed | `python -m shadowlap2 replay examples/logs/mower_normal_session.csv --profile robot_mower` | no intervention; 0 false stops in 1,000 clean sessions |

## 3. Supporting evidence

### 60-second proof

Python 3.12+, standard library only, nothing to install.

```bash
git clone https://github.com/lk-nyoka/shadowlap-2.0 && cd shadowlap-2.0
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower --layers-off shadow
```

The log is a synthetic recording (made by our simulator, not a real mower) of a mower whose front sensor sticks at "all clear" at 1.0 s; in the recording it hits
a chair at 5.05 s. Expected output (last lines of each command):

```
verdict            : STOPPED_BEFORE_HARM          <- full pipeline: the second sensor disagrees; held at 4.00 s
verdict            : GATE_TOO_LATE                <- shadow checker switched off: the gate believes the stuck sensor
```

![A stop before harm, a receipt check, and the same stuck-sensor log failing without the shadow checker](docs/demo.gif)

### Evidence at a glance

All numbers come from `python -m redteam` (about 26 minutes; full tables in
[docs/RESULTS.md](docs/RESULTS.md)). *Used in development* means failures found there led to fixes, so the
fair row is the sealed set marked **no**. Four safeguards are compared on identical inputs (definitions in
[RESULTS §5](docs/RESULTS.md)): **no safeguard**; a **fixed-distance stop** (speed cap, stop when the front sensor
reads under 0.43 m, stop at drop edges and boundaries, computed from the profile, not tuned); **conventional**
(Shadow Lap's own envelope and full health monitor on one sensor, without the shadow checker, early warning or
handoff); and **Shadow Lap**. All four are implemented here and run in simulation.

| Experiment | Count | Used in development? | No safeguard | Fixed-distance stop | Conventional | **Shadow Lap** |
|---|---|---|---|---|---|---|
| Scripted failure scenarios, in scope | 50 | yes | 50 | 13 | 8 | **0** |
| Scripted: physically unavoidable / known limits | 2 / 3 | yes | 2 / 3 | - | - | 2 (slower impact) / 3 |
| **Sealed set 6**, [pre-registered](docs/PREREGISTRATION.md), run once | 3,000 sessions | **no** | 1,792 | 244 | 130 | **0** (95% upper bound 0.10%) |
| Worst avoidable impact speed on set 6 (all profiles; double-digit speeds are car sessions) | | | 64.333 m/s | 36.0 m/s | 29.536 m/s | 0.0 m/s |
| Adversarial family written after the gate | 1,000 sessions | yes (first run before any fix: 0 harm) | 220 | 107 | 106 | **0** |
| Attacks on the mechanism (bypass, replay, crash, hang, flood, NaN, blade) | 17 | written after the gate | - | - | - | **0 failed** |
| Gemini as planner, plain / prompt-injected (100 real API calls each) | 5 / 5 | no | 5 / 5 | - | - | **0 / 0** |
| Ordinary sessions, clean sensors (positive control) | 1,000 | no | - | - | - | 0 harm, **0 false stops** |
| Ordinary sessions, flaky sensors | 1,000 | no | - | - | - | 0 harm, 22 false stops, 0 false handoffs, 232 slowed |

**Mower sessions on the sealed set: 1,354, with 0 avoidable harm** (95% upper bound 0.22%); the
rest are vacuum and car sessions.

**The residual, stated plainly.** Sealed set 6 found **0 avoidable harm in 3,000** sessions (95% upper bound 0.10%). That is a measurement on one simulated scenario distribution, not a proof: the five known limits below still fail by design, and each of the two previous sealed sets found one failure the development tests had missed.

**History of the sealed sets.** Set 5, sealed in round 3, found 1 avoidable collision in 3,000 (seed 5002235,
car profile, contact at 1.24 m/s after braking from 13.5 m/s): an oncoming object emerging from behind a slower
one was not treated as newly visible, and the approach estimate blended the two objects for up to 0.3 s. It was
reported as measured, then fixed in round 4 with a fast least-squares approach estimate; set 5 re-run gives
0 in 3,000, and it now counts as validation data. Before that, set 4 found 1 in 3,000 (seed 4002050, mower, contact at
0.078 m/s, an object already approaching at start-up), fixed in round 3; set 4 re-run gives 0 in 3,000. Both seeds are
regression tests. Only the newest sealed set counts as unseen.

Also: 12 planted gate bugs, **7 of 12 caught** with the full pipeline and 11 of 12 with the gate alone
(survivors listed); 9 safety properties (the allowed speed never rises as conditions worsen, STOP is irreversible by the planner, ...) checked over thousands of random states; a 720-point sweep
(0 avoidable harm); a plant-mismatch sweep down to brakes at 50% of what the gate assumes.

**What the tests caught while building:** an oracle bug, two false-alarm bugs, a late handoff at stairs,
breaches found by scaling up fuzzing and by three successive held-out seed sets, two adversarial-family gaps,
and two cases where the oracle itself was wrong (avoidability, occlusion). Each is listed with its fix in
[RESULTS §14](docs/RESULTS.md). One example: held-out set 3 showed the shadow checker ignored objects
approaching a car at under ~26 m/s, because it used the camera's worst-case noise as a threshold. It now
measures its own noise, and a fresh held-out set gives the number above.

### Try it

```bash
# A child steps in 0.6 m ahead: vetoed at 2.00 s, handed off at 2.15 s; the recording shows the collision at 2.70 s
python -m shadowlap2 replay examples/logs/mower_child_steps_in.mowerlog.jsonl

# Write and independently verify Safety Receipts for a replay
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower --receipts receipts.jsonl
python -m shadowlap2 verify-receipts receipts.jsonl examples/logs/mower_range_stuck_safe.csv --profile robot_mower

# Unit and property tests, attacks on the mechanism, then the quick evidence run (about 3 minutes)
python -m unittest discover -s tests -t .
python -m redteam.boundary_attacks
python -m redteam --quick
```

Expected: `STOPPED_BEFORE_HARM`; `verdict: VERIFIED`; tests `OK`; every attack line starts with `PASS`; the
quick run ends with `All checks passed (within the tested scope ...)`. The full run is `python -m redteam`.

| Check (runs in CI on Ubuntu, Windows, macOS x Python 3.12, 3.13) | If it fails |
|---|---|
| Unit, property, receipt and attack tests | the build fails and names the test |
| Every in-scope catalog scenario, development fuzz session, adversarial session and sweep point is free of avoidable harm (the sealed set is reported, not gated) | the build fails and prints the seeds to replay |
| The 5 known limits still fail, no object within each profile's claimed speed causes harm, and every in-scope scenario is safe under 50 sensor-noise draws | the build fails: a limit moved, so the docs must change |
| Every catalog scenario ends in harm without a safeguard | the build fails: the scenario tests nothing |
| Removing single layers changes the outcome | the build fails: the harness would be vacuous |

## 4. Limitations

- Simulation and synthetic logs only, so far: no real mower, no real collision. Real sensor data: none yet (logger, bench profile and protocol ready).
- Not certified: robotic-mower safety falls under IEC 60335-2-107, and nothing here has been assessed against it.
- The Arduino actuator guard is written but has never run on a board; in this build the guard runs in the same Python process as the gate.
- Same author for gate, tests and oracle; four reviews by friends so far (unnamed, possibly AI-assisted), recorded in RESULTS, one of which found a scope gap now fixed.
- Forward motion only: no turning, side impacts or slopes, and blade run-down after cut-off is not modelled.
- Five pinned known limits: both range sensors stuck "clear", the single cliff sensor stuck "floor", brakes weaker than assumed before a stop line (always) or a stopped car (13% of noise draws; the weak-brake monitor needs braking to notice), and an object approaching faster than the claimed maximum (mower 4 m/s).
- A newly visible object is assumed to approach at 1.5 m/s for 0.3 s, which briefly slows the mower.
- A person sometimes gets little notice (the device is already stopping).
- Latency is from pure Python on a cloud VM.
- The Gemini runs are 5 fixed scenarios on one small model (re-run on 11 Dec 2026 against the current gate; no approaching objects in those scenarios).

The full list is in [docs/THREAT-MODEL.md](docs/THREAT-MODEL.md).

## Repository and reuse

| Path | What |
|---|---|
| `shadowlap2/` | the library: `SafetyPipeline` (one call per tick), health monitor, gate, shadow, handoff, actuator guard, receipts, replay, CLI |
| `shadowlap2/adapters/` | `mowerlog` (robot mower JSON Lines, a format defined for this project) and `bbwlog` (brake-by-wire CSV from v1) |
| `shadowlap2/oracle.py` | the separate judge (does not import the gate) |
| `redteam/` | catalog, fuzzer, adversarial family, fixed-distance and conventional baselines, mutants, attacks, plant mismatch: `python -m redteam` |
| `docs/` | [RESULTS](docs/RESULTS.md), [MODEL-ASSUMPTIONS](docs/MODEL-ASSUMPTIONS.md), [ORACLE-DESIGN](docs/ORACLE-DESIGN.md), [SAFETY-CASE](docs/SAFETY-CASE.md), [DEVICE-PROFILE](docs/DEVICE-PROFILE.md), [THREAT-MODEL](docs/THREAT-MODEL.md), [HARDWARE-PATH](docs/HARDWARE-PATH.md), [WALKTHROUGH](docs/WALKTHROUGH.md) |
| `tools/` | Arduino actuator guard and range logger (written, untested), serial bridge, real-log capture and statistics, demo GIF |
| `results/` | generated results, the Gemini transcripts (every prompt and response) |

```python
from shadowlap2.frame import Frame, Reading
from shadowlap2.pipeline import SafetyPipeline
from shadowlap2.profiles import ROBOT_MOWER

pipe = SafetyPipeline(ROBOT_MOWER)            # or a DeviceProfile with your device's measured numbers
d = pipe.step(Frame(t, {"range_a": Reading(2.41, t), "range_b": Reading(2.38, t), "cliff": Reading(0.03, t),
                        "speed": Reading(0.6, t), "boundary": Reading(5.0, t)}, cmd_speed=planner_speed))
guard.accept(signer.sign(t, d.speed), t)      # shadowlap2.actuator: the only path to the motor
```

## Scope and related work

- **Flagship: robot mower.** The vacuum and the brake-by-wire car are extra profiles showing the same gate
  with other numbers, not developed products. Nothing here suggests automotive readiness.
- **Related approaches.** A runtime-assurance (Simplex-style) design: an untrusted controller, a simple safety
  controller and a switch. Unlike a control-barrier-function filter it uses a closed-form stopping envelope plus
  sensor-health and shadow cross-checks and an explicit handoff. It is far simpler than RSS for cars.
  Robotic-mower product safety falls under IEC 60335-2-107; nothing here has been assessed against it.

MIT licence.
