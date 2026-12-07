# Safety case (structured argument)

Top claim: **within the stated assumptions (`docs/MODEL-ASSUMPTIONS.md`) and for hazards its healthy sensors
can see, Shadow Lap does not let an untrusted planner turn a bad proposal into harmful motion, and it brings
a person in while the device is held safe.** Each sub-claim lists its evidence and what is still missing.

| # | Claim | Evidence (in this repository) | Status | Missing |
|---|---|---|---|---|
| C1 | Unsafe motion is prevented within the supported model | catalog 0/50 harm in scope, each also safe under 50 sensor-noise draws (2,350 runs); no avoidable harm from objects up to each profile's measured `max_object_speed`; adversarial family 0/1,000; sweep 0/720; **sealed set 6 (pre-registered at the round-4 freeze): 0/3,000**, against 130 for the conventional rung; earlier sealed sets 4 and 5 each found 1/3,000, both reported, fixed in the next round and now regression tests (RESULTS 1, 14) | tested in simulation | real-device runs; outside reviewers |
| C2 | The allowed speed never rises as conditions worsen | property tests over thousands of random states (`tests/test_properties.py`) | tested | formal proof |
| C3 | Degraded sensors cannot silently authorise unsafe speed | seven health rules, shadow checker, the four-rung baseline ladder (the conventional rung has full health checks and still fails 7/50), ablation (RESULTS 4) | tested | the 3 known limits; real sensor noise |
| C4 | The planner cannot bypass the gate | signed single-writer guard, 16 bypass attacks including blade-left-on (RESULTS 8) | protocol tested in one process; Arduino guard written, not tested | the guard on separate hardware (`docs/HARDWARE-PATH.md`) |
| C5 | STOP stays effective during failures | STOP latch in the pipeline and in the guard; crash, hang, flood, reboot attacks (RESULTS 8) | protocol tested | hardware STOP circuit |
| C6 | A failure of the safety software stops the motor | exception -> stop and handoff; watchdog expiry; property `test_stop_cannot_be_reversed` | tested | worst-case timing on target hardware |
| C7 | A person can regain control, and is never on the critical path | stop first, then alert; SAFE_HOLD if nobody answers; resume needs healthy sensors (RESULTS 10) | tested in simulation | real alert delivery and acknowledgement |
| C8 | Ordinary safe movement is not unnecessarily blocked | positive controls: clean and flaky ordinary sessions (RESULTS 12) | tested | real-world nuisance rates |
| C9 | The evaluator can detect a wrong gate | mutation test (12 mutants, survivors explained), oracle independence test, pre-registered sealed set (RESULTS 5, docs/ORACLE-DESIGN.md, docs/PREREGISTRATION.md) | tested, partial independence | independent reviewers (the four so far are unnamed friends of the author, possibly AI-assisted; `docs/OUTSIDE-REVIEW.md`); an outside re-implementation |
| C10 | Every intervention can be explained and re-checked | hash-chained Safety Receipts, `verify-receipts` (README "Try it") | implemented and tested | - |

**Out of the argument (non-claims):** certification; real hardware; turning and side hazards; hazards no
healthy sensor sees; common-mode failure of both range sensors; a single stuck cliff sensor; brakes weaker
than assumed before any hard stop.

**Standards awareness, not compliance.** For robotic mowers the relevant product standard family is IEC
60335-2-107 (household robotic battery-powered lawnmowers; in the US, ANSI/OPEI 60335-2-107). Nothing here
has been assessed against it. A real product would map C1-C10 onto its requirements, for example obstacle
detection, lift and tilt sensing, and blade stop times, which this project does not model.

**Related approaches.** Shadow Lap is a runtime-assurance (Simplex-style) design: an untrusted controller,
a simple verified safety controller and a switch. It differs from a control-barrier-function filter, which
would minimally adjust each command inside a proven safe set, in that it uses a closed-form stopping
envelope, adds sensor-health and shadow cross-checks, and makes the handoff to a person explicit. It is
much simpler than Responsibility-Sensitive Safety (RSS) for cars, which models other road users' duties.
