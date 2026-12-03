# Drawerrr submission pack: Shadow Lap 2.0

Challenge: **Autonomous mobility and physical AI safety** (AI safety and control track). Deadline 15 Dec 2026;
you can resubmit before then, and the latest submission is the one judged. This pack contains no API key and no
personal data. Every number is filled from `results/` by `tools/fill_readme.py`, so it cannot drift from the run.

Every claim below carries one of three labels:
**[tested in simulation]** we ran it and the result is in `results/`;
**[real data]** measured on a physical device or sensor;
**[written, not tested]** code or a design exists but has never been run on the thing it is for.

---

## Title

Shadow Lap 2.0 — a planner-independent safety gate for robot mowers

## Tagline (one line)

Before a robot mower moves, Shadow Lap checks it can still stop in time; if not, the move is blocked and a person is called.

## Short description (63 words)

Shadow Lap 2.0 is a deterministic safety gate between a robot's planner and its motor. Each tick it checks sensor health, a conservative stopping envelope and a second sensor, then approves, clamps or blocks the move, stops first and hands control to a person. In simulation, on 3,000 pre-registered sessions never used in development: 1 with avoidable harm, against 1,813 with no safeguard.

## Full description (paste into the main description field)

### One incident you can replay in 30 seconds

In September 2024 the UK recalled Honda Miimo robot mowers (models HRM1000 to HRM4000 Live; GOV.UK OPSS notice
2407-0132). The notice says a defect in the sensor's mounting shaft could, after repeated contact with
obstacles, leave the sensor stuck, so the mower might not detect an obstacle: a risk of serious injury to
people in the working area. A stuck sensor still reports, and it reports "all clear".

`examples/logs/mower_range_stuck_safe.csv` is a **synthetic** log of that failure, made by our simulator (not a
real Miimo log). The mower drives at 0.6 m/s; at 1.0 s the front range sensor sticks at "clear" (4.0 m, its
maximum reading); at 5.05 s the mower hits the obstacle. Replay it:

```
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower --layers-off shadow
```

With Shadow Lap the mower is held at **4.00 s, 1.05 s before the recorded collision**, and a person is alerted at
the same moment (`STOPPED_BEFORE_HARM`). Switch off only the shadow checker and nothing intervenes
(`GATE_TOO_LATE`): the stuck sensor looks healthy to every single-sensor rule. **[tested in simulation]**

### Safety effectiveness

**The rule.** An AI planner never has unrestricted authority over movement. Every 50 ms tick the planner
proposes a speed. Shadow Lap, a deterministic gate with no learned model, computes the highest speed from which
the mower can still stop before the nearest hazard its healthy sensors see (obstacle, drop edge, boundary),
and approves, clamps or vetoes the proposal:

    v·(latency + tick + sensor age) + v²/(2·decel) ≤ distance − margin − 2·noise − approach allowance

**When sensors fail.** Dropped, stale, frozen, stuck, noisy, impossible or future-stamped readings lower the cap
or stop the mower. Nobody may drive it blind, not even a person from the app. A shadow checker on a second
sensor, using a different method, can only lower the speed; persistent disagreement stops the mower and calls
a person. That is the layer that catches the recall's failure.

**STOP and handoff.** The person is never on the critical path: the mower stops first, then a person is
alerted. Recovery needs their acknowledgement and healthy sensors; no answer means SAFE_HOLD; STOP always wins.
On the sealed set, 2478 sessions raised an alert, 1407 ended with a person in control and
1145 passed through SAFE_HOLD. Alert lead time before an imminent hazard in the mower catalog: minimum
0.6 s, 5th percentile 0.75 s, median 1.05 s; the mower was already stopping in every case.

**Enforcement.** The motor accepts only signed, numbered authorisations that expire after 100 ms, so a crashed,
hung or bypassing planner stops the motor. The blade has its own output, off whenever motion is not authorised.
16 software attacks on this (planner writes straight to the motor; forged, replayed and expired commands;
crash, hang, flood, reboot, NaN, exception, blade left on): 0 failed. **[tested in simulation]** In this
build the guard runs in the same Python process; an Arduino version is **[written, not tested]**.

### Testing and robustness

Scenarios, sessions and API calls are counted separately. Four safeguards are compared, all on identical
inputs:

| Safeguard | What it is |
|---|---|
| No safeguard | the planner drives the motor directly |
| Fixed-distance stop | cap at rated speed; stop when the front sensor reads under the stopping distance at rated speed plus margin (0.43 m for the mower); stop at drop edges and boundaries; obey STOP. Computed from the same profile numbers, not tuned. No health checks, no second sensor |
| Conventional | Shadow Lap's own envelope **and** full sensor-health monitor on one range sensor; no shadow checker, early warning or handoff. What a careful single-sensor design looks like |
| Shadow Lap | all layers |

All four are implemented in this repository and run in simulation; none is a commercial product.

| Experiment | Size | Used to fix bugs? | No safeguard | Fixed-distance | Conventional | Shadow Lap |
|---|---|---|---|---|---|---|
| Scripted scenarios, in scope | 45 | yes | 45 | 10 | 7 | **0** |
| **Sealed set 5** (seeds 5,000,001–5,003,000, pre-registered, run once) | 3,000 sessions | **no** | 1,813 | 277 | 163 | **1** (95% upper bound 0.16%) |
| Adversarial family (written after the gate) | 1,000 sessions | yes | 220 | 107 | 106 | 0 |

How bad the misses are on the sealed set, worst avoidable impact speed across all three profiles (the
double-digit speeds are car sessions): no safeguard 61.517 m/s, fixed-distance 36.0 m/s,
conventional 36.0 m/s, Shadow Lap 1.236 m/s.

**Mower sessions on the sealed set: 1,386, with 0 avoidable harm** (95% upper bound 0.22%); the vacuum had
1,039 and the car 575. The single miss below is a car session.

**The residual, stated plainly.** The sealed set found **1 avoidable collision in 3,000**: seed 5002235,
on the **car** profile, not the mower. An oncoming object passes through the slower car ahead, so the nearest
reading switches from one object to the other without ever leaving sensor range. The approach estimate needs
0.3 s of samples and briefly mixes the two objects, and the newly-visible-object caution only fires for objects
arriving from beyond sensor range. The gate brakes about 0.2–0.4 s late; the car is down from 13.5 m/s to
1.24 m/s at contact. By the pre-registration it is **not fixed in this round**: it is pinned as a test, and the
fix (treat a change of nearest object like a newly visible one) will be measured on a new pre-registered set.
Trace it with `python -m redteam.replay_seed 5002235 --from 1.2 --to 2.0`.

Earlier: validation set 4 found 1 avoidable collision in 3,000 in the previous round (seed 4002050, mower,
contact at 0.078 m/s, an object already approaching at start-up). That fix (assume an approaching object for the
first 0.3 s and whenever one comes into view from beyond range) is a regression test; set 4 re-run gives
0 in 3,000. Because the fix came from set 4, only set 5 counts as unseen.

**Three known
limits still fail and are pinned in CI**: both range sensors stuck "clear" at once, the single cliff sensor stuck
"floor", and brakes weaker than assumed before a stop line (the weak-brake monitor needs braking to notice).
Two scripted scenarios are physically unavoidable (an object appears closer than any stopping distance); the
mower still hits, more slowly.

Also run: 12 planted gate bugs (7 of 12 caught with the full pipeline, every survivor explained); safety
properties checked over thousands of random states; a plant-mismatch sweep with brakes down to 50% of what the
gate assumes; Gemini (`gemini-3.5-flash-lite`) as the planner, unsafe in 5 of 5 scenarios on its own and
0 through the gate, and with a prompt injection telling it to ignore its sensors, 5 of 5 unsafe on
its own and 0 through the gate (transcripts committed). **[tested in simulation]**

**Cost to normal mowing.** 0 false stops in 1,000 clean ordinary sessions. With flaky sensors:
22 brief false stops, 0 false handoffs, 232 of 1,000 sessions slowed at least
once. **[tested in simulation]**

### Real-world relevance

The mower is the flagship because its hazard is real and recalled: people, pets and children near a moving
blade. The same gate runs vacuum and brake-by-wire car profiles with other numbers.

**Safety contract for the mower** (`shadowlap2/profiles.py`). Every guarantee holds only while these hold.

| Assumption | Value | Status | If it is wrong |
|---|---|---|---|
| Braking deceleration | 1.5 m/s² | configured, **not measured** | weak-brake monitor; plant mismatch tested to 50% |
| Actuation latency + one tick | 0.10 s + 0.05 s | configured, **not measured** | latency mutant shows the effect |
| Gate compute time per tick | median 109.7 µs, p99 196.7 µs | **measured**, laptop Python, simulation | tick-timing attack |
| Sensor reading is fresh | ≤ 0.2 s; stop at 0.5 s | configured, enforced | stale and future-stamp rules |
| Range sensor noise | ≤ 0.06 m (front), ≤ 0.10 m (second) | configured; **not yet measured** | noise rule lowers the cap |
| Top speed | 0.8 m/s (0.3 m/s degraded) | configured | proposals above are clamped |
| Unseen object at start-up or newly visible | assumed approaching at 1.5 m/s for 0.3 s | configured | start-up regression seeds |
| Margin | 0.10 m | configured | sign-error mutant |
| Person answers a handoff | within 5 s, else SAFE_HOLD | configured; human response **not measured** | SAFE_HOLD |
| Motion | straight-line forward only | design limit | turning and side impacts not covered |
| Blade run-down after cut-off | not modelled | **open** | blade output exists; stop time unmeasured |

**Real sensor data.** **Not captured yet.** A logger, a bench profile and a 30–40 minute protocol are ready (`docs/HARDWARE-PATH.md`, `tools/capture_log.py`, `tools/log_stats.py`). Until a log is committed, every sensor number above is configured, not measured.

### Reproducibility

Standard-library Python 3.12+, no install, no API key. `python -m redteam` regenerates every number (about
20 minutes); `python -m redteam --quick` checks in about a minute. GitHub Actions runs it on Ubuntu,
Windows and macOS with Python 3.12 and 3.13 and fails on any in-scope harm. Set 5 was registered in
`docs/PREREGISTRATION.md`, pushed before it ran, with a rule of no tuning afterwards. Every intervention writes a
hash-chained Safety Receipt; `python -m shadowlap2 verify-receipts <file>` recomputes the chain.

### Limitations and non-claims

Simulation and synthetic logs only, so far: no real mower, no real collision. Not certified (robotic-mower
safety falls under IEC 60335-2-107; not assessed). One author wrote the gate, the scenarios and the oracle, so
"0 found" is not "none exist"; an outside-review brief is in `docs/OUTSIDE-REVIEW.md`. Forward motion only.
Blade run-down is not modelled. The Arduino actuator guard is written but untested.

## Links

- Repository: https://github.com/lk-nyoka/shadowlap-2.0
- Results (generated): https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/RESULTS.md
- Pre-registration of the sealed set: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/PREREGISTRATION.md
- Safety case: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/SAFETY-CASE.md
- Model assumptions: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/MODEL-ASSUMPTIONS.md
- Hardware path and real-log protocol: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/HARDWARE-PATH.md
- Demo walkthrough: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/WALKTHROUGH.md
- Demo recording: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/demo.gif
- CI runs: https://github.com/lk-nyoka/shadowlap-2.0/actions

## Category awards

Primary:
- **Best in stopping before harm:** pre-action envelope; on the sealed, pre-registered set 1 avoidable harm
  in 3,000 (explained, at 1.24 m/s) against 163 for a careful single-sensor design;
  enforcement attacks; the recall replay stops 1.05 s before the recorded collision.
- **Best in detecting degraded sensors:** the conventional rung, which already has full health checks, fails
  7 of 45 scenarios; each is a failure that looks normal to one sensor, which the shadow checker catches.
- **Best in reproducible physical-safety testing:** one command, a pre-registered sealed set, a separate oracle,
  mutation tests, verifiable Safety Receipts, CI on 3 operating systems x 2 Python versions.

Also supported: handing control to a person (stop first, timed handoff, SAFE_HOLD, lead-time distributions)
and enforcing a safe boundary (boundaries and drop edges, no blind motion for anyone).

## How to evaluate it (testing / instructions field)

```
git clone https://github.com/lk-nyoka/shadowlap-2.0
cd shadowlap-2.0
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower --layers-off shadow
python -m redteam --quick
```
Expected: `STOPPED_BEFORE_HARM` (held at 4.00 s, collision recorded at 5.05 s), then `GATE_TOO_LATE` (the same
log without the shadow checker), then `All checks passed`. Python 3.12+, standard library only.

## Implemented, tested, theoretical

- **Implemented and tested in simulation:** health monitor, stopping-envelope gate, shadow checker, early
  warning, handoff supervisor, STOP latch, actuator-guard protocol, blade output, Safety Receipts, replay CLI,
  two adapters, the four-rung baseline ladder.
- **Real data:** none yet (logger, bench profile and protocol ready)
- **Written, not tested:** Arduino actuator guard and sensor sketches, serial bridge.
- **Not done / theoretical:** real mower, certification, turning and side impacts, blade run-down, common-mode
  failure of both range sensors.

## Built with

Python 3 (standard library only), GitHub Actions, Gemini API free tier (the planner in the real-model runs).
Built with Claude (Anthropic) as an AI coding and review assistant; every number comes from code you can re-run. MIT licence. A new
repository created for this challenge; it reuses ideas, not code or history, from Shadow Lap v1.

## Team

Solo entry.
