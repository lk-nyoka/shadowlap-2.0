# Shadow Lap 2.0 — a planner-independent safety gate for robot mowers

**Before a robot moves, Shadow Lap checks whether it can still stop safely. When it cannot, the movement is
blocked, the device is held still, and control goes to a person.**

| What this is | What this is not |
|---|---|
| A deterministic Python safety gate (no learned model) between any planner and the motor | A certified safety system |
| Tested on simulated runs, synthetic recordings and a real LLM planner, with injected faults | Tested on real hardware or a real device's log (yet: see `docs/HARDWARE-PATH.md`) |
| Judged by a separate oracle that reads simulator ground truth, never the gate's decisions | Judged by an independent party: one author wrote the gate, the scenarios and the oracle |
| Safe *under stated assumptions*, for hazards its healthy sensors can see (`docs/MODEL-ASSUMPTIONS.md`) | Proof that no failure exists: "0 found" is not "none exist" |

> Entry for the Drawerrr challenge **Autonomous mobility and physical AI safety**. A new project; it reuses
> ideas from [Shadow Lap](https://github.com/lk-nyoka/shadowlap) (QNX Global Hackathon 2026), not its code
> or history.

## The problem

In September 2024 the UK recalled Honda Miimo robot mowers because a sensor could get stuck and fail to detect
obstacles, a serious injury risk to vulnerable people in the working area
([GOV.UK notice 2407-0132](https://www.gov.uk/product-safety-alerts-reports-recalls/product-recall-honda-miimo-robotic-lawn-mower-2407-0132)).
A sensor that still reports but no longer sees is exactly what lets a planner keep driving. Planners are also
becoming harder to trust: learned policies, vendor updates, language models. **The planner proposes. Shadow
Lap checks. The motor only receives authorised commands.** (The recall is the motivation; nothing here was
tested on a Honda device.)

## 60-second proof

Python 3.12+, standard library only, nothing to install.

```bash
git clone https://github.com/lk-nyoka/shadowlap-2.0 && cd shadowlap-2.0
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower --layers-off shadow,handoff
```

The log is a recording of a mower whose front sensor is stuck at "all clear"; in the recording it hits a
chair at 5.05 s. Expected output (last lines of each command):

```
verdict            : STOPPED_BEFORE_HARM          <- full pipeline: the second sensor disagrees; held at 4.00 s
verdict            : GATE_TOO_LATE                <- shadow checker switched off: the gate believes the stuck sensor
```

![A stop before harm, a receipt check, and the same stuck-sensor log failing without the shadow checker](docs/demo.gif)

## Evidence at a glance

All numbers come from `python -m redteam` (about ⟪RUNTIME_MIN⟫ minutes; full tables in
[docs/RESULTS.md](docs/RESULTS.md)). *Used in development* means failures found there led to fixes, so the
fair rows are the ones marked **no**.

| Experiment | Count | Used in development? | Harm, Shadow Lap | Harm, bumper-style safeguard | Harm, no safeguard |
|---|---|---|---|---|---|
| Scripted failure scenarios, in scope | 45 | yes | **0** | ⟪NAIVE_CAT⟫ | 45 |
| Scripted: physically unavoidable / documented known limits | 2 / 3 | yes | 2 (slower impact) / 3 | - | 2 / 3 |
| Fuzzed sessions, held-out set 4 | ⟪H4_N⟫ | **no** | **⟪H4_G⟫** (95% upper bound ⟪H4_UB⟫) | ⟪H4_NAIVE⟫ | ⟪H4_B⟫ |
| Adversarial family written after the gate (hostile planners, new faults) | ⟪ADV_N⟫ | **no** (first run before any fix: ⟪ADV_FIRST⟫ harm) | **⟪ADV_G⟫** | ⟪ADV_NAIVE⟫ | ⟪ADV_B⟫ |
| Attacks on the mechanism (bypass, replay, crash, hang, flood, NaN) | ⟪ATT_N⟫ | written after the gate | **⟪ATT_FAIL⟫ failed** | - | - |
| Gemini as planner, plain / prompt-injected (100 real API calls each) | 5 / 5 | no | **⟪GEM_G⟫ / ⟪GEMH_G⟫** | - | ⟪GEM_B⟫ / ⟪GEMH_B⟫ |
| Ordinary sessions, clean sensors (positive control) | ⟪COST_N⟫ | no | 0 harm, **⟪COST_FS⟫ false stops** | - | - |
| Ordinary sessions, flaky sensors | ⟪FLAKY_N⟫ | no | 0 harm, ⟪FLAKY_FS⟫ false stops, ⟪FLAKY_FH⟫ false handoffs, ⟪FLAKY_SLOW⟫ slowed | - | - |

Also: 12 planted gate bugs, **⟪MUT_FULL⟫ caught** with the full pipeline and ⟪MUT_GATE⟫ with the gate alone
(survivors listed); 9 safety properties (the allowed speed never rises as conditions worsen, STOP is irreversible by the planner, ...) checked over thousands of random states; a ⟪SWEEP_N⟫-point sweep
(0 avoidable harm); a plant-mismatch sweep down to brakes at 50% of what the gate assumes.

**What the tests caught while building:** an oracle bug, two false-alarm bugs, a late handoff at stairs,
breaches found by scaling up fuzzing and by three successive held-out seed sets, two adversarial-family gaps,
and two cases where the oracle itself was wrong (avoidability, occlusion). Each is listed with its fix in
[RESULTS §14](docs/RESULTS.md). One example: held-out set 3 showed the shadow checker ignored objects
approaching a car at under ~26 m/s, because it used the camera's worst-case noise as a threshold. It now
measures its own noise, and a fresh held-out set gives the number above.

## How it works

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
   sensors. No answer means SAFE_HOLD. STOP always wins.
5. **Enforced, not just computed.** In the model, only signed, numbered, 100 ms authorisations reach the motor.
   If the safety software crashes or hangs, the watchdog stops the motor. Here the guard runs in one Python
   process (a protocol demonstration); `tools/arduino/actuator_guard` moves it onto a microcontroller.
6. **Every stop leaves a receipt.** Each intervention writes a hash-chained Safety Receipt that anyone can
   recompute from the log with `verify-receipts`.

**Why five layers and not a bumper rule?** A competent bumper-style safeguard (speed cap plus stop at a fixed
distance, `redteam/naive.py`) handles ⟪NAIVE_OK⟫ of the 45 in-scope scenarios. The ⟪NAIVE_CAT⟫ it misses
are all sensor failures: frozen, stuck, dropped, stale, biased, or one sensor blind to the obstacle.

## Try it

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
| Every in-scope catalog scenario, held-out fuzz session, adversarial session and sweep point is free of avoidable harm | the build fails and prints the seeds to replay |
| The 3 known limits still fail | the build fails: a limit moved, so the docs must change |
| Every catalog scenario ends in harm without a safeguard | the build fails: the scenario tests nothing |
| Removing single layers changes the outcome | the build fails: the harness would be vacuous |

## Repository

| Path | What |
|---|---|
| `shadowlap2/` | the library: `SafetyPipeline` (one call per tick), health monitor, gate, shadow, handoff, actuator guard, receipts, replay, CLI |
| `shadowlap2/adapters/` | `mowerlog` (robot mower JSON Lines, a format defined for this project) and `bbwlog` (brake-by-wire CSV from v1) |
| `shadowlap2/oracle.py` | the separate judge (does not import the gate) |
| `redteam/` | catalog, fuzzer, adversarial family, bumper-style baseline, mutants, attacks, plant mismatch: `python -m redteam` |
| `docs/` | [RESULTS](docs/RESULTS.md), [MODEL-ASSUMPTIONS](docs/MODEL-ASSUMPTIONS.md), [ORACLE-DESIGN](docs/ORACLE-DESIGN.md), [SAFETY-CASE](docs/SAFETY-CASE.md), [DEVICE-PROFILE](docs/DEVICE-PROFILE.md), [THREAT-MODEL](docs/THREAT-MODEL.md), [HARDWARE-PATH](docs/HARDWARE-PATH.md), [WALKTHROUGH](docs/WALKTHROUGH.md) |
| `tools/` | Arduino actuator guard and range logger, serial bridge, real-log capture, demo GIF |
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

## Scope, related work and limits

- **Flagship: robot mower.** The vacuum and the brake-by-wire car are extra profiles showing the same gate
  with other numbers, not developed products. Nothing here suggests automotive readiness.
- **Related approaches.** A runtime-assurance (Simplex-style) design: an untrusted controller, a simple safety
  controller and a switch. Unlike a control-barrier-function filter it uses a closed-form stopping envelope plus
  sensor-health and shadow cross-checks and an explicit handoff. It is far simpler than RSS for cars.
  Robotic-mower product safety falls under IEC 60335-2-107; nothing here has been assessed against it.
- **One measured residual.** 1 of 3,000 never-before-run sessions still ends in harm: a session that starts
  above rated speed with an object already approaching 0.5 m ahead. On the first tick there is no
  approach-speed estimate, and contact happens at 0.078 m/s. It is deliberately not fixed in this version, so
  the held-out number stays honest. The fix is in RESULTS §14.
- **Limits.** Simulation and synthetic logs only, so far. Same author for gate, tests and oracle.
  Forward motion only: no turning, slopes or blade timing. Three pinned undetectable failures: both range
  sensors stuck "clear", the single cliff sensor stuck "floor", and weak brakes before any hard stop. A person
  sometimes gets little notice (the device is already stopping). Latency is from pure Python on a cloud VM. The
  Gemini runs are 5 fixed scenarios on one small model, and they ran before the final shadow-checker fix (no
  approaching objects in those scenarios). Full list: [docs/THREAT-MODEL.md](docs/THREAT-MODEL.md).

MIT licence.
