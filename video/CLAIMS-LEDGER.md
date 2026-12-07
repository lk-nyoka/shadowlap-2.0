# Claims ledger: every fact on screen and where it comes from

Checked against commit `2fa8831` (film source, results and implementation). If a number in `docs/RESULTS.md`
changes, change it here and in `data/claims.json`, then render again.

| On screen | Source | How to check |
|---|---|---|
| 2024 UK Honda Miimo recall; a sensor mounting-shaft defect could make it stick and fail to detect obstacles | [GOV.UK OPSS notice 2407-0132](https://www.gov.uk/product-safety-alerts-reports-recalls/product-recall-honda-miimo-robotic-lawn-mower-2407-0132) | `docs/DEVICE-PROFILE.md`; attribution and mechanism are stated separately from the simulation |
| In our simulation, range A sticks at 4.00 m and keeps reporting clear from 1.0 s | `examples/logs/mower_range_stuck_safe.csv` | SHA-256 `877b3f607791574aebff477b49eec09f4f4a2bf8ce563982254660b10328caf9`; `data/claims.json`; open the log |
| The planner proposes; five safety layers check; a separate actuator guard verifies HMAC-authenticated orders | `shadowlap2/pipeline.py`, `shadowlap2/actuator.py` | `docs/THREAT-MODEL.md`, `shadowlap2/actuator.py` |
| Five layers: sensor health, stopping-distance boundary gate, shadow checker, handoff supervisor, human STOP latch | `shadowlap2/health.py`, `gate.py`, `shadow.py`, `handoff.py` | `docs/THREAT-MODEL.md` |
| Replay: held at 4.00 s, collision recorded at 5.05 s, 1.05 s early, verdict STOPPED_BEFORE_HARM | `data/replay_full.txt` (real output) | `python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower` |
| With the shadow check disabled (range B still measures): GATE_TOO_LATE | `data/replay_noshadow.txt` (real output) | the same command with `--layers-off shadow` |
| The animated mower stops 0.46 m short; without the check it hits at 0.6 m/s | `data/sim_trace.json`: closed-loop simulation of catalog scenario `mower_range_stuck_safe` | `python -m redteam.replay_seed mower_range_stuck_safe` |
| HMAC-authenticated, numbered, expires in 100 ms; 17/17 defined actuator-path test cases passed | `shadowlap2/actuator.py`; `results/results-full.json` `boundary_attacks` | `docs/RESULTS.md` section 8; same-process protocol model only, not hardware isolation |
| Sealed set 6, 3,000 sessions, pre-registered, run once: no safeguard 1,792, fixed-distance stop 244, single sensor + health checks 130, Shadow Lap 0 | `results/results-full.json` `fuzz_holdout`; `docs/PREREGISTRATION.md` | `docs/RESULTS.md` section 1 |
| 0 of 1,354 mower sessions | the mower share of the 3,000-session sealed set 6 | `SUBMISSION.md`, `docs/RESULTS.md` |
| Earlier sealed sets each found one failure; reported, fixed, re-run | `docs/RESULTS.md` section 14 | |
| Simulation and synthetic logs only; not tested on a real mower; not certified; known limits remain | `docs/THREAT-MODEL.md`, `README.md` limits | |

Everything shown is simulation or a synthetic log, and the film labels it so. No real mower, sensor or motor
appears; the mower is a drawn illustration.
