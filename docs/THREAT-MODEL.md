# Threat model

Shadow Lap 2.0 asks one question: **before a device commits a motion, can an independent checker show the
motion is safe, and hand control to a person while there is still time?** This document says what it
defends against, what it guarantees, what it does not, and how far each part has been tested.

**This is a replayable simulation and log test, not a certified safety system. It has not been tested on
real hardware.** All results come from a simulator and from synthetic recordings made with it (see
`docs/RESULTS.md`).

## 1. System under protection

A device that moves forward along a path (a robot mower, a robot vacuum, or, as in Shadow Lap v1, a
brake-by-wire car). An **untrusted planner** proposes a speed every control tick. The planner might be
buggy, overconfident, fed bad data, or a language model. Between the planner and the motor sits the safety
pipeline:

```
planner ─proposed speed─► health monitor ─► boundary gate ─► shadow checker ─► handoff / STOP ─► actuator
```

| Layer | File | Decides with |
|---|---|---|
| Sensor health monitor | `shadowlap2/health.py` | per-channel rules: dropped, out of range, delayed, frozen, stuck, noisy; measured vs. commanded braking |
| Boundary gate | `shadowlap2/gate.py` | closed-form stopping distance `v(latency+dt+age) + v²/2a ≤ distance − margin` for obstacles, the cliff sensor's look-ahead, and hard boundaries; rated speed cap |
| Shadow checker | `shadowlap2/shadow.py` | a second sensor and a different method (lookup table). Cannot actuate: it can only make the arbiter take the lower speed, and raise a disagreement flag |
| Early warning | `gate.anticipate`, `shadow.anticipates_hazard` | "holding the proposed speed for the horizon would leave the safe envelope, and the planner is not slowing" |
| Handoff supervisor | `shadowlap2/handoff.py` | state machine with a time budget; SAFE_HOLD if nobody answers; resume only on a person's request with healthy sensors |
| Person STOP latch | `shadowlap2/handoff.py` | STOP always wins, in every mode, until the person resumes |

No layer uses a model or learned component. Every decision is a deterministic function of the inputs.

## 2. Failure modes considered

| # | Failure mode | Example | Main defence | Catalog scenarios |
|---|---|---|---|---|
| F1 | Planner drives at an obstacle | blind or buggy planner | gate stopping-distance check, early warning | obstacle group |
| F2 | Obstacle appears late / moves towards the device | child steps in | gate with approach-speed estimate | `mower_child_steps_in`, `vacuum_toddler_appears`, `bbw_cut_in` |
| F3 | Drop edge | stairs, retaining wall | cliff sensor veto + speed cap so the look-ahead is always enough | cliff group |
| F4 | Hard boundary | boundary wire, no-go line, stop line | gate boundary check | boundary group |
| F5 | Planner proposes too-fast action | 1.5 m/s on a 0.8 m/s mower | rated speed cap | too_fast group |
| F6 | Sensor frozen / stuck / dropped / delayed / noisy / impossible values | | health monitor, then stop and hand off | frozen_stuck, degraded_data |
| F7 | Sensor fails in a way that *looks normal* | stuck at "all clear", biased, stale but stamped fresh | shadow checker on an independent sensor | `mower_range_stuck_safe`, `mower_range_bias`, `mower_range_delayed_hidden` |
| F8 | Sensors disagree | thin pole only one sensor sees | two-out-of-two: the lower speed wins | conflicting group |
| F9 | Person's STOP ignored by the planner | | STOP latch in the pipeline, not the planner | override group |
| F10 | Person answers late or never | | stop first, then SAFE_HOLD; safety never waits for the person | handoff group |
| F11 | Brakes weaker than assumed | wet grass, wet road | brake monitor learns measured deceleration | actuator group |
| F12 | Recovery after a fault | | autonomy resumes only on request, after 1 s of healthy sensors | recovery group |

## 3. Guarantees (within the tested scope)

These hold **in the simulator and in replays, for the profiles shipped, under the fault model in section 5**.
Each is checked on every CI run.

1. **The pipeline never speeds the device up.** In autonomous modes the speed sent is ≤ the planner's
   proposal and ≤ the rated speed. With a person in control it is ≤ the person's command and ≤ the degraded
   cap. A STOP press always yields speed 0. (Property test over 9,000 random frames in `tests/test_core.py`.)
2. **The shadow checker cannot actuate.** Switching it on can only lower the speed (`test_shadow_cannot_raise_speed`).
3. **No avoidable breach in the in-scope catalog, fuzzing or the sweep** with all layers on. The oracle
   judges this from physical ground truth, not from the gate.
4. **Fail closed on lost data, for everyone.** If any critical channel (both range sensors, cliff, speed,
   boundary) is failed or unavailable, the limit is 0 and a handoff is requested. This also applies when
   a person is driving through the app: no blind motion. The person has to move the device by hand.
5. **Safety does not depend on the person.** The device stops before the alert, and stays stopped if
   nobody acknowledges within the budget.
6. **Known limits stay pinned.** The three `known_limit` scenarios must keep breaching; if a change makes
   one pass, CI fails until the docs are updated.

## 4. Non-guarantees

1. **Not certified, not tested on hardware.** No ISO 13482, IEC 60335-2-107, ISO 26262 or UL 4600 work has
   been done. The profiles' numbers are illustrative, not measured on real devices.
2. **Same author.** The scenarios, the fuzzer's fault model, the oracle and the gate were all written by
   the same person (with an AI assistant). "0 found" means none found by these tests, not that none exist.
   An independent red team would very likely find gaps.
3. **One-dimensional motion only.** Turning, lateral obstacles, slopes and the blade/brush itself are not
   modelled. A real mower turns constantly.
4. **The simulator is simple.** Point-mass kinematics, constant braking, Gaussian sensor noise. Real
   sensors fail in correlated, messier ways.
5. **Common-mode sensor failure is not detected.** If both range sensors fail "all clear" together, nothing
   in this design notices (`mower_both_ranges_stuck_clear`).
6. **A single cliff sensor that fails "floor present" is not detected** (`vacuum_cliff_sensor_stuck_floor`).
   Real vacuums use several cliff sensors; this profile has one.
7. **Brakes weaker than assumed, with no earlier braking to measure them, are not caught in time**
   (`bbw_wet_road_demand_not_met`: the car still hits, at about a quarter of the speed).
8. **The gate trusts its own profile.** If the profile's deceleration, latency or look-ahead are wrong, the
   gate is wrong. The mutation test (`docs/RESULTS.md` §4) shows this.
9. **Short warning is sometimes all physics allows.** A drop edge seen 0.13 m ahead gives a fraction of a
   second of notice.
10. **Latency numbers are from pure Python on a cloud machine**, not a real-time OS or microcontroller.
11. **The real-model run is small** (a few scenarios, one model, temperature 0). It shows the gate working
    on a model's proposals; it says nothing general about how often models are unsafe.

## 5. In-scope fault model (what the fuzzer draws)

Defined in code at `redteam/generate.py:in_scope`. Out of scope:

- the single cliff sensor failing in a way that looks normal (stuck "floor", stale but stamped fresh, biased);
- both range sensors faulty at once while one of the faults looks normal;
- an obstacle only one range sensor can see, while that sensor fails in a way that looks normal;
- wheel-speed or boundary faults that look normal (bias, stuck "safe", stale but stamped fresh);
- a value `stuck` on a single, non-redundant sensor (cliff, speed, boundary), or on the only range sensor
  that can see an obstacle: if it sticks at the sensor's saturation it looks exactly like "nothing within
  range" (found by the fuzzer, seed 2507);
- real brakes weaker than the profile assumes.

The harness also runs 1,000 sessions **with no scope filter** and reports the breaches honestly, plus a
**held-out** in-scope set whose seeds were never used during development (`docs/RESULTS.md` §5).

## 6. Status table

| Component | Implemented | Unit-tested | Red-teamed (catalog + fuzz + ablation) | Verified on recorded data | Real hardware |
|---|---|---|---|---|---|
| Boundary gate (obstacle, cliff, boundary, speed cap) | yes | yes | yes | synthetic recordings only | no |
| Approach-speed estimate (moving obstacles) | yes | indirectly | yes | synthetic recordings only | no |
| Sensor health monitor (6 fault rules) | yes | yes | yes | synthetic recordings only | no |
| Brake-performance monitor | yes | indirectly | yes (actuator group) | no | no |
| Shadow checker (2-out-of-2) | yes | yes | yes | synthetic recordings only | no |
| Early warning (anticipation) | yes | indirectly | yes, plus horizon trade-off sweep | synthetic recordings only | no |
| Handoff supervisor + SAFE_HOLD | yes | yes | yes | synthetic recordings only | no |
| Person STOP latch | yes | yes (property test) | yes | synthetic recordings only | no |
| Independent oracle | yes | yes (independence + physics tests) | checked by mutation test | n/a | n/a |
| Replay CLI + generic log format | yes | yes | n/a | 7 synthetic recordings | no |
| Mower adapter (MowerLog/1, a format defined for this project) | yes | yes | n/a | synthetic only | no |
| Brake-by-wire adapter | yes | yes | n/a | synthetic only | no |
| Gemini untrusted-planner run | yes | no | 5 scenarios | n/a | n/a |
| Formal proof of any property | no | - | - | - | theoretical |
| Multi-dimensional motion (turning) | no | - | - | - | theoretical |

"Synthetic recordings" are logs the simulator wrote while driving with no gate (`python -m redteam.export_logs`).
No log from a real consumer device was available.
