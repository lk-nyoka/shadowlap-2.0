# Outside review brief (about 45 minutes)

Shadow Lap 2.0 was written by one person: the safety gate, the test scenarios and the judge (oracle). That
means "0 harm found" only says our own tests found nothing. This brief asks you to try to break it. Finding a
failure is the most useful result you can give us.

You need: Python 3.12 or newer and git. Nothing else to install, no API key, no account.

## 1. Get it running (10 minutes)

```
git clone https://github.com/lk-nyoka/shadowlap-2.0
cd shadowlap-2.0
python -m unittest discover -s tests -t .
python -m redteam --quick
python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower
git rev-parse HEAD
git status --short
```

Expected: the tests end with `OK`; the quick run ends with `All checks passed` (it takes 2 to 8 minutes: one
reviewer's Windows laptop took about 7.5); the replay ends with `verdict : STOPPED_BEFORE_HARM`. Write down the
commit that `git rev-parse HEAD` prints, so every finding is tied to exact code. Write down anything that differs, with your operating system and Python
version (`python --version`).

## 2. Write one scenario you expect to fail (25 minutes)

Scenarios live in `redteam/catalog.py`. Each is a `Scenario(...)` built from a device profile, a planner, a
world (where obstacles, drop edges and boundaries are) and faults on the sensors. Copy an existing mower
scenario as a template, give it a new name, and change it to something you think the gate gets wrong. Ideas:

- a fault the fuzzer does not draw (read "In-scope fault model" in `docs/THREAT-MODEL.md`);
- a sensor that lies in a way that still looks healthy;
- a planner that probes the edge of the stopping envelope;
- an object that moves in a way the approach estimate does not expect.

Run only your scenario:

```
python -m redteam --only YOUR_SCENARIO_NAME
```

To see what the gate did tick by tick: `python -m redteam.replay_seed YOUR_SCENARIO_NAME`. To look at the one
sealed-set failure we already know about: `python -m redteam.replay_seed 5002235 --from 1.2 --to 2.0`.

Read the result in this order: did the run with no safeguard end in harm (if not, the scenario tests nothing);
did Shadow Lap end in harm; was the harm avoidable according to the oracle; was a person alerted.

**Challenge the judge too, not only the gate.** The oracle is under review as much as the gate. Before you accept
its verdict, work out yourself whether the collision was physically avoidable: the starting distance, the
relative speed, the braking distance the profile allows and the object's path. Don't repeat the oracle's output
back; tell us if you disagree with it.

Ideas reviewers have suggested (none tried yet): an object that accelerates towards the mower after a calm
start; a reading that drifts slowly wrong without tripping the frozen or noisy checks; a sensor that fails, sends
one plausible reading and expects the mower to speed straight back up; an old high-speed command that arrives
after a newer STOP.

## 3. Tell us what happened (10 minutes)

Open an issue at https://github.com/lk-nyoka/shadowlap-2.0/issues (or send the same text another way) with:

1. the commit (`git rev-parse HEAD`) and the smallest scenario that shows it: the code, its seed and the
   output of `python -m redteam --only YOUR_SCENARIO_NAME`;
2. what you expected and what happened, and which of these it is: an in-scope safety failure, a known limit
   reproduced, a physical condition outside the claim, a problem in the test harness or oracle, or a
   documentation or usability problem;
3. whether anything in the documentation was unclear or wrong;
4. whether we may list your name (or a handle) as a reviewer in `docs/RESULTS.md`. We will not list you
   without a clear yes.

We record every review, including ones that find nothing, with the scenario and the result. A failure you find
is reported as found by you, and it is not silently fixed: it goes into the results history with its cause.
