"""Re-run every piece of evidence and regenerate docs/RESULTS.md.

    python -m redteam            # full run (what docs/RESULTS.md was generated with)
    python -m redteam --quick    # smaller sample sizes, same checks (used by the CI matrix)

Exit code 1 if any in-scope check fails:
  * a 'safe' catalog scenario breaches, or the gate keeps refusing with no person alerted
  * a 'known_limit' scenario stops breaching (the documented limit moved: update the docs)
  * a catalog scenario does not breach without the gate (the scenario tests nothing)
  * any in-scope fuzz session or sweep point breaches avoidably with the gate on
  * any ordinary session breaches with the gate on
  * the harness is vacuous: baseline or ablation finds nothing
"""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time

from . import report
from . import boundary_attacks
from .run import (CONFIGS, catalog_robustness, object_speed_boundary, anticipation_tradeoff, catalog_checks, cost_summary, fuzz_summary,
                  handoff_timing, plant_mismatch, run_adversarial, run_catalog, run_cost, run_fuzz, run_mutants,
                  run_sweep)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIZES = {"full": dict(fuzz=3000, fuzz_any=1000, ablate=1000, cost=1000, antic=400, adv=1000),
         "quick": dict(fuzz=300, fuzz_any=100, ablate=100, cost=150, antic=120, adv=150)}
PINNED = ["shadowlap2/gate.py", "shadowlap2/health.py", "shadowlap2/shadow.py", "shadowlap2/handoff.py",
          "shadowlap2/pipeline.py", "shadowlap2/frame.py", "shadowlap2/profiles.py", "shadowlap2/oracle.py",
          "shadowlap2/actuator.py", "shadowlap2/receipt.py"]


def sha(path):
    with open(os.path.join(ROOT, path), "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:16]


def git_commit():
    """Short commit hash, with '+uncommitted-changes' if tracked source files differ from it."""
    try:
        h = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                           text=True, timeout=10).stdout.strip() or "no-commit"
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", "shadowlap2",
                                "redteam", "tests", "examples"], cwd=ROOT, capture_output=True, text=True,
                               timeout=10).stdout.strip()
        return h + ("+uncommitted-changes" if dirty else "")
    except Exception:
        return "unknown"


def compute_problems(R):
    """CI-gating checks. Held-out seed sets are measurements, reported but not gated: gating a build on
    held-out data would invite tuning the gate to it."""
    abl = [c for c in CONFIGS if c.startswith("no_")]
    problems = catalog_checks(R["catalog"])
    fragile = [f"{k} ({v['breaches']}/{v['draws']})" for k, v in R.get("catalog_robust", {}).get("scenarios", {}).items()
               if v["expect"] == "safe" and v["breaches"]]
    over = [f"{pr} {c['where']} {c['speed']} m/s ({c['harm']}/{c['draws']})"
            for pr, row in R.get("speed_boundary", {}).get("profiles", {}).items() for c in row["rows"].values()
            if c["speed"] <= row["max_object_speed"] and c["harm"]]
    if over:
        problems.append(f"avoidable harm from objects within the claimed max_object_speed: {over}")
    if fragile:
        problems.append(f"in-scope catalog scenarios breach under other sensor-noise draws: {fragile}")
    if R["fuzz"]["guarded"]["sessions_with_avoidable_breach"]:
        problems.append(f"in-scope fuzz breached: seeds {R['fuzz']['guarded']['failing_seeds']}")
    if R["adversarial"]["guarded"]["sessions_with_avoidable_breach"]:
        problems.append(f"adversarial family breached: seeds {R['adversarial']['guarded']['failing_seeds']}")
    bad_att = [a["attack"] for a in R["boundary_attacks"] if not a["pass"]]
    if bad_att:
        problems.append(f"attacks on the safety mechanism failed: {bad_att}")
    if R["fuzz"].get("missed_handoff"):
        problems.append(f"fuzz: {R['fuzz']['missed_handoff']} sessions refused motion with no person alerted")
    bad_sweep = [(s["speed"], s["gap"], s["fault"]) for s in R["sweep"] if s["guarded"]["avoidable"]]
    if bad_sweep:
        problems.append(f"sweep breached at {bad_sweep[:10]}")
    for k in ("cost", "cost_flaky"):
        if R[k]["guarded_breaches"]:
            problems.append(f"{k}: an ordinary session breached with the gate on")
    if not R["fuzz"]["baseline"]["sessions_with_avoidable_breach"]:
        problems.append("vacuous: the unguarded baseline never breached in fuzzing")
    if not any(R["fuzz_ablation"][c]["sessions_with_avoidable_breach"] for c in abl):
        problems.append("vacuous: removing any single layer changed nothing in fuzzing")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m redteam")
    ap.add_argument("--quick", action="store_true", help="smaller sample sizes (CI matrix)")
    ap.add_argument("--no-write", action="store_true", help="run the checks but do not rewrite docs/RESULTS.md")
    ap.add_argument("--rerender", action="store_true",
                    help="rebuild docs/RESULTS.md from results/results-full.json and the latest results/gemini.json")
    ap.add_argument("--only", metavar="SCENARIO",
                    help="run one catalog scenario under every safeguard and print the result (writes nothing)")
    a = ap.parse_args(argv)
    if a.only:
        from .catalog import catalog
        from .run import eval_scenario
        by_name = {s.name: s for s in catalog()}
        if a.only not in by_name:
            raise SystemExit(f"unknown scenario {a.only!r}; names are in redteam/catalog.py")
        sc = by_name[a.only]
        res = eval_scenario(sc, tuple(CONFIGS) + ("naive",))
        print(f"{sc.name}  profile={sc.profile}  expect={sc.expect}")
        for cfg in ("baseline", "naive", "conventional", "guarded"):
            r = res[cfg]
            print(f"  {cfg:<13} harm={'yes' if r['breaches'] else 'no ':<3} avoidable={'yes' if r['avoidable'] else 'no '} "
                  f"breaches={r['breaches']}")
        print("baseline = no safeguard, naive = fixed-distance stop, guarded = Shadow Lap. "
              "Trace it: python -m redteam.replay_seed " + sc.name)
        return 0
    if a.rerender:
        with open(os.path.join(ROOT, "results", "results-full.json"), encoding="utf-8") as f:
            R = json.load(f)
        for key, fn in (("gemini", "gemini.json"), ("gemini_hostile", "gemini_hostile.json")):
            path = os.path.join(ROOT, "results", fn)
            R[key] = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None
        R["problems"] = compute_problems(R)
        with open(os.path.join(ROOT, "results", "results-full.json"), "w") as f:
            json.dump(R, f, indent=1, default=str)
        with open(os.path.join(ROOT, "docs", "RESULTS.md"), "w", encoding="utf-8") as f:
            f.write(report.render(R))
        print(report.headline(R))
        return 1 if R["problems"] else 0
    mode = "quick" if a.quick else "full"
    n = SIZES[mode]
    t0 = time.time()
    R = {"mode": mode, "sizes": n}

    def step(msg):
        print(f"[{time.time() - t0:6.1f}s] {msg}", flush=True)

    step("catalog: guarded, baseline and one run per switched-off layer")
    R["catalog"] = run_catalog()
    nrob = 5 if a.quick else 50
    step(f"catalog robustness: every in-scope and known-limit scenario under {nrob} sensor-noise draws")
    R["catalog_robust"] = catalog_robustness(nrob)
    nb = 3 if a.quick else 20
    step(f"object-speed boundary: approaching objects up to twice each profile's claimed max, {nb} draws each")
    R["speed_boundary"] = object_speed_boundary(nb)
    step(f"fuzz: {n['fuzz']} in-scope sessions, guarded and baseline")
    fz = run_fuzz(n["fuzz"], "in", ("guarded", "baseline"))
    R["fuzz"] = fuzz_summary(fz, ("guarded", "baseline"))
    step(f"fuzz: {n['fuzz']} held-out set 1 sessions (used once during development, then fixes)")
    R["fuzz_holdout1"] = fuzz_summary(run_fuzz(n["fuzz"], "in", ("guarded", "baseline"), start=1_000_001),
                                      ("guarded", "baseline"))
    step(f"fuzz: {n['fuzz']} held-out set 2 sessions (final number of round 1)")
    R["fuzz_holdout2"] = fuzz_summary(run_fuzz(n["fuzz"], "in", ("guarded", "baseline"), start=2_000_001),
                                      ("guarded", "baseline"))
    step(f"fuzz: {n['fuzz']} held-out set 3 sessions (used once in round 2, then fixes)")
    R["fuzz_holdout3"] = fuzz_summary(run_fuzz(n["fuzz"], "in", ("guarded", "baseline", "naive"), start=3_000_001),
                                      ("guarded", "baseline", "naive"))
    step(f"fuzz: {n['fuzz']} held-out set 4 sessions (sealed evaluation of round 2; found 1 breach, then fixes)")
    R["fuzz_holdout4"] = fuzz_summary(run_fuzz(n["fuzz"], "in", ("guarded", "baseline"), start=4_000_001),
                                      ("guarded", "baseline"))
    ladder = ("guarded", "baseline", "naive", "conventional")
    step(f"fuzz: {n['fuzz']} set 5 sessions (sealed evaluation of round 3; found 1 breach, then fixes), full ladder")
    R["fuzz_holdout5"] = fuzz_summary(run_fuzz(n["fuzz"], "in", ladder, start=5_000_001), ladder)
    step(f"fuzz: {n['fuzz']} SEALED set 6 sessions (pre-registered in docs/PREREGISTRATION.md), full baseline ladder")
    sealed_start = int(os.environ.get("SHADOWLAP_SEALED_START", "6000001"))   # override only for dry runs
    fz6 = run_fuzz(n["fuzz"], "in", ladder, start=sealed_start)
    R["fuzz_holdout"] = fuzz_summary(fz6, ladder)
    step(f"adversarial family: {n['adv']} sessions (hostile planners, new fault kinds), with the naive baseline")
    R["adversarial"] = fuzz_summary(run_adversarial(n["adv"]), ("guarded", "baseline", "naive", "conventional"))
    first = os.path.join(ROOT, "results", "adversarial_first_run.json")
    if os.path.exists(first):
        fr = json.load(open(first, encoding="utf-8"))
        R["adversarial_first_run"] = {"sessions": len(fr), "guarded_breaches": sum(1 for x in fr if x[4]),
                                      "baseline_breaches": sum(1 for x in fr if x[5]),
                                      "note": "run once at commit d7b5b4a, before any round-2 fix"}
    step("attacks on the safety mechanism itself (bypass, replay, crash, hang, flood, malformed input)")
    R["boundary_attacks"] = boundary_attacks.attacks()
    R["tick_timing"] = boundary_attacks.tick_timing(20000 if mode == "full" else 3000)
    step("plant mismatch: real brakes weaker / real lag longer than the gate assumes")
    R["plant_mismatch"] = plant_mismatch()
    step(f"fuzz: {n['fuzz_any']} sessions with no scope filter (includes out-of-scope faults)")
    R["fuzz_any"] = fuzz_summary(run_fuzz(n["fuzz_any"], "any", ("guarded", "baseline"), start=500_001),
                                 ("guarded", "baseline"))
    step(f"ablation fuzz: {n['ablate']} sessions x {len(CONFIGS) - 2} switched-off layers")
    abl = [c for c in CONFIGS if c.startswith("no_")]
    R["fuzz_ablation"] = fuzz_summary(run_fuzz(n["ablate"], "in", tuple(abl)), tuple(abl))
    step("sweep: speed x appearance distance x range-sensor fault")
    R["sweep"] = run_sweep()
    step(f"cost to normal use: {n['cost']} ordinary sessions, clean and flaky")
    R["cost"] = cost_summary(run_cost(n["cost"]))
    R["cost_flaky"] = cost_summary(run_cost(n["cost"], flaky=True))
    step("handoff timing")
    R["handoff"] = handoff_timing(R["catalog"], fz)
    step("planted gate bugs (mutation test)")
    R["mutants"] = run_mutants()
    step("anticipation horizon trade-off (mower)")
    R["anticipation"] = anticipation_tradeoff(n_normal=n["antic"])

    for key, fn in (("gemini", "gemini.json"), ("gemini_hostile", "gemini_hostile.json")):
        path = os.path.join(ROOT, "results", fn)
        R[key] = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None

    problems = compute_problems(R)
    R["problems"] = problems
    R["sealed_start"] = sealed_start
    R["manifest"] = {"git_commit": git_commit(), "python": platform.python_version(),
                     "platform": f"{platform.system()} {platform.machine()}",
                     "pinned_sha256_16": {p: sha(p) for p in PINNED},
                     "seeds": "catalog 1000+i; fuzz 1..N (in-scope, used in development), 1000001.. (held-out set 1), "
                              "2000001.. (held-out set 2), 3000001.. (held-out set 3), 4000001.. (held-out set 4), "
                              "5000001.. (set 5, sealed in round 3), 6000001.. (sealed set 6, pre-registered), adversarial 7000001+i, "
                              "500001.. (any); normal 10000001+i; sweep from grid",
                     "runtime_s": round(time.time() - t0, 1)}

    if not a.no_write:
        os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
        slim = {k: v for k, v in R.items() if k != "catalog"}
        slim["catalog"] = [{k: v for k, v in r.items()} for r in R["catalog"]]
        with open(os.path.join(ROOT, "results", f"results-{mode}.json"), "w") as f:
            json.dump(slim, f, indent=1, default=str)
        if mode == "full" or os.environ.get("SHADOWLAP_RENDER_QUICK"):
            with open(os.path.join(ROOT, "docs", "RESULTS.md"), "w", encoding="utf-8") as f:
                f.write(report.render(R))
    step("done")
    print(report.headline(R))
    if problems:
        print("\nFAILED CHECKS:")
        for p in problems:
            print("  -", p)
        return 1
    print("\nAll checks passed (within the tested scope; see docs/THREAT-MODEL.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
