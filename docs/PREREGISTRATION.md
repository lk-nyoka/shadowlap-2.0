# Pre-registration: sealed evaluation set 5

Written and pushed **before** set 5 was run, so the commit timestamp shows the plan came first.

| Item | Value |
|---|---|
| Code under test | commit `5954f3d` (round 3 code freeze; no change to `shadowlap2/` after this commit before the run) |
| Registered | 2026-12-03, 20:38 UTC |
| Seed range | 5,000,001 to 5,003,000 (3,000 sessions), never run before |
| Generator | `redteam/generate.py:fuzz_session(seed, "in")`, the same in-scope fault model as every earlier set |
| Command | `python -m redteam` (full mode), which runs set 5 once alongside everything else |
| Safeguards compared | Shadow Lap (all layers), conventional (stopping envelope + stale-data watchdog), fixed-distance stop, no safeguard |
| Primary metric | sessions with avoidable harm under Shadow Lap, judged by `shadowlap2/oracle.py` |
| Secondary metrics | the same for each baseline; avoidable-collision impact speeds; handoff outcomes |
| Reporting | the result is reported whatever it is, with a one-sided 95% Poisson upper bound |

**Rules for after the run.**

1. No change to the gate, monitor, shadow, handoff, oracle or generator is made because of what set 5 shows.
2. If set 5 finds harm, the seed and root cause are written up in `docs/RESULTS.md` section 14 and the result stays
   as measured. Any fix belongs to a later round and is measured on a new, separately pre-registered set.
3. Sets 1 to 4 are validation data: each was run during development and informed fixes (set 4 found 1 breach in
   3,000 in round 2, now a regression test). Only set 5 is sealed.
4. CI's quick mode runs the first 300 seeds of set 5 on every push *after* this run. That does not change the
   result, because the code is frozen for this round.
