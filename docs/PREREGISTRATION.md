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

*Clarification added after registration, before the run finished (wording only; no change to the plan or code):*
"conventional" above is `Layers(shadow=False, handoff=False)`: the same stopping envelope **and the full
sensor-health monitor** (dropped, stale, frozen, stuck, noisy, out-of-range, future-stamped), on one range
sensor, with no shadow checker, no early warning and no handoff. "Stale-data watchdog" undersold it.

## Outcome (added after the run)

Run once on commit `5954f3d` code. The results manifest says `2029ce9+uncommitted-changes` because
documentation and tool templates were being edited while it ran; its pinned sha256 hashes of the gate, monitor,
shadow, handoff, pipeline, profiles, oracle, actuator and receipt modules match `5954f3d` exactly, and
`git diff 5954f3d -- shadowlap2/` is empty. Harness text and tooling changed afterwards.
Sessions with avoidable harm out of 3,000: **Shadow Lap 1** (95% upper bound 0.16%), conventional 163,
fixed-distance stop 277, no safeguard 1,813. The one failure is seed 5002235 (car profile): an oncoming object
emerging from behind a nearer one is not treated as newly visible. As registered, it is reported as measured,
not fixed in this round, and pinned as a test. Full explanation: `docs/RESULTS.md`, section 1.

---

# Pre-registration: sealed evaluation set 6 (round 4)

Written and pushed **before** set 6 was run.

| Item | Value |
|---|---|
| Code under test | commit `0bf8133` (round 4 code freeze; no change to `shadowlap2/` after this commit before the run) |
| What changed since set 5 | the gate adds a fast approach estimate (least-squares slope over the newest ~0.15 s) alongside the 0.3 s window, for the set-5 failure (seed 5002235). Nothing else in `shadowlap2/` |
| Registered | 2026-12-03, 22:24 UTC |
| Seed range | 6,000,001 to 6,003,000 (3,000 sessions), never run before |
| Generator | `redteam/generate.py:fuzz_session(seed, "in")`, unchanged since set 5 |
| Command | `python -m redteam` (full mode), which runs set 6 once alongside everything else |
| Safeguards compared | Shadow Lap (all layers); conventional (`Layers(shadow=False, handoff=False)`: same envelope and full sensor-health monitor, one range sensor, no shadow checker, early warning or handoff); fixed-distance stop; no safeguard |
| Primary metric | sessions with avoidable harm under Shadow Lap, judged by `shadowlap2/oracle.py`; also reported for mower sessions alone |
| Reporting | the result is reported whatever it is, with a one-sided 95% Poisson upper bound |

**Rules for after the run.** The same as for set 5: no change made because of what set 6 shows; any failure is
written up with its seed and cause and stays as measured; sets 1 to 5 are validation data (set 5 informed the
round-4 fix, so it no longer counts as unseen, and its round-3 result of 1 in 3,000 stays reported). CI's quick
mode runs the first 300 seeds of set 6 on pushes after this run; the run on the registration commit is cancelled
so set 6 is not touched first.

## Outcome of set 6 (added after the run)

Run once on the round-4 code (`git diff 0bf8133 -- shadowlap2/` is empty). Sessions with avoidable harm out of
3,000: **Shadow Lap 0** (95% upper bound 0.10%; mower sessions 0 of 1,354), conventional 130, fixed-distance
stop 244, no safeguard 1,792. Reported as measured; no change was made after the run.
