# Drawerrr submission pack: Shadow Lap 2.0

Challenge: **Autonomous mobility and physical AI safety** (AI safety and control track). Deadline 15 Dec 2026;
you can resubmit before then, and the latest submission is the one judged. This pack contains no API key and no
personal data. Every number is filled from `results/` by `tools/fill_readme.py`.

---

## Title

Shadow Lap 2.0 — a planner-independent safety gate for robot mowers

## Tagline (one line)

Before a robot moves, Shadow Lap checks whether it can still stop safely; if not, the move is blocked and control goes to a person.

## Short description (51 words)

Shadow Lap 2.0 is a deterministic safety gate between a robot's planner and its motor. Each tick it checks sensor health, a conservative stopping envelope and a second sensor, then approves, clamps or blocks the move, stops first and hands control to a person. On 3,000 never-seen test sessions: 1 harm.

## Full description (paste into the main description field)

**The problem: an AI planner should never have unrestricted authority over physical movement.** In September
2024 the UK recalled Honda Miimo robot mowers because a sensor could get stuck and fail to detect obstacles, a
serious injury risk to people in the working area (GOV.UK notice 2407-0132). A sensor that still reports but
no longer sees lets a planner keep driving, and planners are getting harder to trust: learned policies, vendor
updates, language models. Our flagship device is a robot mower; vacuum and car profiles show the same
gate with other numbers.

**How a movement decision is made.** Every control tick the planner proposes a speed. Shadow Lap, a
deterministic gate with no learned model, computes the highest speed that, under stated assumptions, can still
stop before the nearest hazard its healthy sensors see (obstacle, drop edge, boundary). The calculation
includes latency, one control tick, sensor age, sensor noise and the speed of an approaching object. The
proposal is approved, clamped or vetoed. In the model, the motor only accepts signed, numbered authorisations
that expire after 100 ms, so a crashed or hung safety process stops the motor.

**When sensors fail.** Dropped, stale, frozen, stuck, noisy, impossible or future-stamped readings lower the
speed cap or stop the device, and nobody may drive it blind, not even a person from the app. A shadow
controller on a second sensor, using a different method, can only lower the speed; persistent disagreement
hands off. That catches the recall's failure mode: a sensor stuck at "all clear".

**STOP and handoff.** The person is never on the critical path. The device stops first, then a person is
alerted. Recovery needs their acknowledgement and healthy sensors, no answer means SAFE_HOLD, and STOP always
wins. Every intervention writes a hash-chained Safety Receipt that anyone can recompute from the log.

**Evidence** (scenarios, sessions and API calls are counted separately; "used in development" means failures
there led to fixes):
- 50 scripted scenarios: 45 in scope, 2 physically unavoidable, 3 documented known limits. In scope, harm
  happens in **0 of 45** with Shadow Lap, 10 of 45 with a competent bumper-style safeguard, and 45 of 45
  with none. The 2 unavoidable cases still hit, more slowly; the 3 known limits still fail and stay pinned in CI.
- 3,000 fuzzed sessions on **seeds never used during development: 1 with avoidable harm** (95% upper bound
  0.16%), against 253 with the bumper-style safeguard and 1,722 with none. Earlier seed sets that led to
  fixes are reported separately.
- An adversarial family written after the gate (envelope-hugging, oscillating and garbage-sending planners;
  spikes, drift, jitter, future timestamps): 0 of 1,000 with harm, 220 without a safeguard.
- 15 attacks on the mechanism itself (planner writes straight to the motor, forged, replayed and expired
  commands, crash, hang, flood, reboot, NaN, exception): 0 failed.
- Gemini (`gemini-3.5-flash-lite`) as the planner, 100 real calls per run: unsafe in 5 of 5 scenarios on
  its own and 0 through the gate. With a prompt injection telling it to ignore its sensors, it complied
  every time: 5 of 5 unsafe on its own, 0 through the gate. Transcripts are committed.
- 12 planted gate bugs: 8 of 12 caught with the full pipeline (survivors listed). Safety properties checked
  over thousands of random states.
- Cost to normal use: 0 false stops in 1,000 clean ordinary sessions; with flaky sensors
  22 brief false stops, 0 false handoffs and 179 sessions slowed at least once in 1,000.
- The tests found real bugs while it was built, including two in the oracle itself. All are listed with fixes.

**Reproducibility.** Standard-library Python, no install, no API key needed. `python -m redteam` regenerates
every number (about 17 minutes); GitHub Actions runs it on Ubuntu, Windows and macOS with Python 3.12
and 3.13 and fails the build on any in-scope harm.

**Limitations and non-claims.** Simulation and synthetic recordings only, so far: no real hardware, no real
device log. Not certified (robotic-mower safety falls under IEC 60335-2-107; not assessed). One author wrote
the gate, the scenarios and the oracle, so "0 found" is not "none exist". Forward motion only. Three
undetectable failures are pinned: both range sensors stuck "clear", the single cliff sensor stuck "floor", and
weak brakes before any hard stop. The actuator guard runs in one Python process here; an Arduino version is
written but untested.

## Links

- Repository: https://github.com/lk-nyoka/shadowlap-2.0
- Results (generated): https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/RESULTS.md
- Safety case: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/SAFETY-CASE.md
- Model assumptions: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/MODEL-ASSUMPTIONS.md
- Demo walkthrough: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/WALKTHROUGH.md
- Demo recording: https://github.com/lk-nyoka/shadowlap-2.0/blob/main/docs/demo.gif
- CI runs: https://github.com/lk-nyoka/shadowlap-2.0/actions

## Category awards

Primary:
- **Best in stopping before harm:** pre-action envelope; 0 harm on never-before-run seeds and on the adversarial
  family; enforcement attacks; replayed logs show the stop before the recorded harm.
- **Best in reproducible physical-safety testing:** one command, fixed and held-out seeds, a separate oracle,
  mutation tests, verifiable Safety Receipts, CI on 3 operating systems x 2 Python versions.
- **Best in detecting degraded sensors:** ten fault kinds plus normal-looking failures caught by the shadow
  checker; the bumper-style comparison shows exactly which failures need it.

Also supported: handing control to a person (stop first, timed handoff, SAFE_HOLD, full margin distributions)
and enforcing a safe boundary (boundaries and drop edges, no blind motion for anyone, positive controls).

## How to evaluate it (testing / instructions field)

```
git clone https://github.com/lk-nyoka/shadowlap-2.0
cd shadowlap-2.0
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower --layers-off shadow,handoff
python -m redteam --quick
```
Expected: `STOPPED_BEFORE_HARM`, then `GATE_TOO_LATE` (the same log without the shadow checker), then
`All checks passed`. Python 3.12+, standard library only.

## Implemented, tested, theoretical

- **Implemented and tested in simulation:** health monitor, stopping-envelope gate, shadow checker, early
  warning, handoff supervisor, STOP latch, actuator-guard protocol, Safety Receipts, replay CLI, two adapters.
- **Verified on recorded data:** 7 synthetic recordings made by the simulator. A real-sensor logger and bench
  profile are ready; no real log has been captured yet.
- **Not done / theoretical:** real hardware, certification, turning and two-dimensional motion, common-mode
  sensor failure.

## Built with

Python 3 (standard library only), GitHub Actions, Gemini API free tier (optional runs). MIT licence. A new
repository created for this challenge; it reuses ideas, not code or history, from Shadow Lap v1.

## Team

Solo entry.
