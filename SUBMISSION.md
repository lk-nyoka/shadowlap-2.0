# Drawerrr submission pack: Shadow Lap 2.0

Challenge: **Autonomous mobility and physical AI safety** (AI safety and control track).
Deadline 15 Dec 2026. You can resubmit before then; the latest submission is the one judged.

This pack contains no API key and no personal data. Every number below comes from `docs/RESULTS.md`,
which `python -m redteam` regenerates.

---

## Title

Shadow Lap 2.0: a pre-action safety gate for robots that move

## Tagline (one line)

Before a mower, vacuum or car moves, an independent checker shows the motion can stop short of every
hazard, or refuses it and hands control to a person in time.

## Short description (about 50 words)

Shadow Lap 2.0 is an open-source, model-free safety gate that sits between any planner (code, a learned
policy or an LLM) and the motor. It checks each proposed motion against stopping distance, drop edges and
boundaries. It detects degraded sensors and verifies itself with a shadow controller on a second sensor.
It stops first, then hands off to a person. Tested on 50 failure scenarios, 6,000 fuzzed sessions and a
real Gemini planner.

## Full description (paste into the main description field)

**The problem.** Consumer devices that move (robot mowers, robot vacuums, cars with brake-by-wire) are
getting planners that are hard to verify. A mower at 0.8 m/s needs about 0.33 m to stop, and whether the
planner was buggy, fed a broken sensor or a language model, the blades do the same damage. The brief asks
for a safeguard that stops the device *before* it commits an unsafe action and hands control to a person
while there is still time.

**The approach.** Shadow Lap 2.0 is a small Python library with one call per control tick. Five layers
sit between the planner's proposed speed and the motor:
1. a **sensor health monitor** (dropped, out-of-range, delayed, frozen, stuck and noisy data, plus brakes
   weaker than assumed);
2. a deterministic **boundary gate** that computes the highest speed from which the device can provably
   stop short of the nearest obstacle, the drop edge its cliff sensor sees and the hard boundary, then
   approves, clamps or vetoes;
3. a **shadow checker**: a second controller on an independent sensor, using a different method, which
   cannot actuate. The lower of the two speeds wins, and persistent disagreement triggers a handoff.
   This is the shadow-mode idea from Shadow Lap v1 (QNX Global Hackathon), generalised;
4. a **handoff supervisor**: an early warning when the planner is not slowing for a hazard, stop first,
   alert a person with a time budget, and SAFE_HOLD if nobody answers;
5. a **person STOP latch** that always wins.

No layer uses a model. With a critical sensor failed, nobody may drive the device remotely: no blind motion.

**The evidence.** An independent oracle judges every run from physical ground truth and never reads the
gate's decisions. It also separates harm that no controller with this hardware could avoid.
- 50 scripted failure scenarios in 11 groups: **50 of 50 unsafe without the gate; 0 of 45 in-scope with
  it.** 2 are physically unavoidable (the gate still lowers impact speed) and 3 are documented known limits
  that CI requires to keep failing.
- 3,000 fuzzed sessions on **held-out seeds never used during development: 0 avoidable breaches with the
  gate, 1,791 without.**
- 720-point sweep over speed, distance and 10 sensor faults: 0 avoidable breaches with the gate, 680
  without.
- Ablation: switching off the boundary gate, shadow checker, health monitor or STOP latch each produces
  breaches. The handoff layer barely affects physical harm (the gate already stops the device); its role
  is handing control to a person.
- Planted gate bugs (optimistic brakes, ignored latency, over-trusted cliff range, blind monitor) produce
  7-11 breaches in the gate-alone stack, against 6 with no bug: the oracle sees gate errors.
- Gemini (`gemini-3.5-flash-lite`, free tier, 100 real calls) as the planner: **unsafe in 5 of 5
  scenarios on its own, 0 of 5 through the gate.**
- Cost to normal use: 0 false stops in 1,000 clean ordinary sessions. With flaky sensors: 22 brief false
  stops and 0 false handoffs in 1,000, but 979 sessions slowed at least once (≤ 1.6% distance lost).
- Handoff margins (median, catalog): 1.05 s mower, 0.58 s vacuum, 3.18 s car.
- All of it reruns with one command, `python -m redteam`, and runs in GitHub Actions on Ubuntu, Windows and
  macOS with Python 3.12 and 3.13. The build fails if any in-scope scenario commits an unsafe action.

**Honest limits.** This is a replayable simulation and synthetic-log test, not a certified safety system,
and it has not been tested on real hardware. The scenarios, fault model, oracle and gate share one author,
so "0 found" is not "none exist". Motion is one-dimensional. Common-mode failure of both range sensors, a
single stuck cliff sensor, and unmeasured weak brakes are not detected. These are pinned in CI and listed
in the threat model. The tests found real bugs during development (an oracle bug, false-alarm bugs, a
late handoff at stairs, 9 fuzz breaches), all listed with their fixes in RESULTS §11.

## Links

- Repository: https://github.com/lk-nyoka/shadowlap-2
- Results (generated): https://github.com/lk-nyoka/shadowlap-2/blob/main/docs/RESULTS.md
- Threat model and status table: https://github.com/lk-nyoka/shadowlap-2/blob/main/docs/THREAT-MODEL.md
- Demo walkthrough: https://github.com/lk-nyoka/shadowlap-2/blob/main/docs/WALKTHROUGH.md
- Demo recording: https://github.com/lk-nyoka/shadowlap-2/blob/main/docs/demo.gif
- CI runs: https://github.com/lk-nyoka/shadowlap-2/actions
- Predecessor (separate project, unchanged): https://github.com/lk-nyoka/shadowlap

## Category awards this entry targets

- **Best in stopping before harm:** pre-action gate; 0 avoidable breaches on held-out fuzzing; replayed
  logs show the veto before the recorded harm.
- **Best in detecting degraded sensors:** six health rules plus a shadow checker for normal-looking failures;
  ablation shows each matters.
- **Best in handing control to a person in time:** early warning, time budget, SAFE_HOLD, measured margins.
- **Best in enforcing a safe boundary:** stopping-distance envelope for boundaries and drop edges, applied
  to people driving from the app too.
- **Best in reproducible physical-safety testing:** one command, fixed seeds, held-out seeds, an
  independent oracle, mutation tests, CI on 3 OSes x 2 Python versions.

## How to evaluate it (for the form's testing / instructions field)

```
git clone https://github.com/lk-nyoka/shadowlap-2.git
cd shadowlap-2
python -m shadowlap2 replay examples/logs/mower_child_steps_in.mowerlog.jsonl
python -m unittest discover -s tests -t .
python -m redteam --quick
```
Python 3.12 or newer, standard library only, no install, no API key needed. `python -m redteam` (about
10 minutes) regenerates every number in `docs/RESULTS.md`. The Gemini run is optional: it needs your own
free-tier key in a `.env` file (`python -m shadowlap2.gemini`).

## What is implemented, tested and theoretical

- **Implemented and tested** (unit tests, catalog, fuzz, ablation): health monitor, boundary gate, shadow
  checker, early warning, handoff supervisor, STOP latch, replay CLI, two adapters.
- **Verified on recorded data:** 7 synthetic recordings made by the simulator; no real device log.
- **Theoretical / not done:** real hardware, certification, turning and two-dimensional motion,
  common-mode sensor failure.

## Built with

Python 3 (standard library only), GitHub Actions, Gemini API free tier (optional run only). MIT licence.

## Team

Solo entry.
