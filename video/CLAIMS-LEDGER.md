# Claims ledger: every fact on screen and where it comes from

Checked against commit `f677056`. If a number in `docs/RESULTS.md` changes, change it here and in
`scripts/render.py`, then render again.

| On screen | Source | How to check |
|---|---|---|
| 2024 UK recall of Honda Miimo robot mowers; a sensor could get stuck and fail to detect obstacles | GOV.UK OPSS notice 2407-0132 (models HRM1000 to HRM4000 Live) | `docs/DEVICE-PROFILE.md`; the film says "a robot-mower recall" and names no brand |
| A stuck sensor still reports, and reports "clear" | the failure mode of the recall; `examples/logs/mower_range_stuck_safe.csv` (range A sticks at 4.0 m from 1.0 s) | open the log |
| The planner proposes; the gate checks; the motor only takes signed orders | `shadowlap2/pipeline.py`, `shadowlap2/actuator.py` | `README.md`, "How it works" |
| Five checks: sensor health, stopping envelope, second sensor, stop then a person, signed orders | `shadowlap2/health.py`, `gate.py`, `shadow.py`, `handoff.py`, `actuator.py` | the code |
| Replay: held at 4.00 s, collision recorded at 5.05 s, 1.05 s early, verdict STOPPED_BEFORE_HARM | `data/replay_full.txt` (real output) | `python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower` |
| Without the second sensor: GATE_TOO_LATE | `data/replay_noshadow.txt` (real output) | the same command with `--layers-off shadow` |
| The animated mower stops 0.46 m short; without the check it hits at 0.6 m/s | `data/sim_trace.json`: closed-loop simulation of catalog scenario `mower_range_stuck_safe` | `python -m redteam.replay_seed mower_range_stuck_safe` |
| Signed, numbered, expires in 100 ms; 17 of 17 attacks on the motor path blocked | `shadowlap2/actuator.py`; `results/results-full.json` `boundary_attacks` | `docs/RESULTS.md` section 8 |
| Sealed set 6, 3,000 sessions, pre-registered, run once: no safeguard 1,792, fixed-distance stop 244, single sensor + health checks 130, Shadow Lap 0 | `results/results-full.json` `fuzz_holdout`; `docs/PREREGISTRATION.md` | `docs/RESULTS.md` section 1 |
| 0 of 1,354 mower sessions | the mower share of sealed set 6 | `SUBMISSION.md` |
| Earlier sealed sets each found one failure; reported, fixed, re-run | `docs/RESULTS.md` section 14 | |
| Simulation and synthetic logs only; not tested on a real mower; not certified; five known limits | `docs/THREAT-MODEL.md`, `README.md` limits | |

Everything shown is simulation or a synthetic log, and the film labels it so. No real mower, sensor or motor
appears; the mower is a drawn illustration.
