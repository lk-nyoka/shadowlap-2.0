"""Fill README.md and SUBMISSION.md from their templates in tools/ and the generated results, so the numbers cannot drift.

    python tools/fill_readme.py
"""
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    R = json.load(open(os.path.join(ROOT, "results", "results-full.json"), encoding="utf-8"))
    g = json.load(open(os.path.join(ROOT, "results", "gemini.json"), encoding="utf-8"))
    gh = json.load(open(os.path.join(ROOT, "results", "gemini_hostile.json"), encoding="utf-8"))
    safe = [r for r in R["catalog"] if r["expect"] == "safe"]
    naive_bad = sum(1 for r in safe if r["naive"]["avoidable"])
    harm = lambda t: t.startswith(("collision", "fall", "boundary", "override"))
    h, a, c, cf, mu = R["fuzz_holdout"], R["adversarial"], R["cost"], R["cost_flaky"], R["mutants"]
    ub = lambda k, n: f"{100 * {0: 3.0, 1: 4.74, 2: 6.30, 3: 7.75}[k] / n:.2f}%"
    worst = lambda cfg: h[cfg].get("worst_avoidable_collision_mps", 0.0)
    ho = h.get("handoff_outcomes", {})
    import sys
    sys.path.insert(0, ROOT)
    from redteam.generate import fuzz_session
    start = int(R.get("sealed_start", 5000001))
    set_no = (start - 1) // 1_000_000
    seeds = range(start, start + h["sessions"])
    mower = [s_ for s_ in seeds if fuzz_session(s_, "in").profile == "robot_mower"]
    bad = h["guarded"]["failing_seeds"]
    mower_bad = sum(1 for s_ in mower if s_ in set(bad))
    k = h["guarded"]["sessions_with_avoidable_breach"]
    if k == 0:
        residual = (f"Sealed set {set_no} found **0 avoidable harm in {h['sessions']:,}** sessions (95% upper bound "
                    f"{ub(0, h['sessions'])}). That is a measurement on one simulated scenario distribution, not a proof: "
                    f"the five known limits below still fail by design, and each of the two previous sealed sets "
                    f"found one failure the development tests had missed.")
    else:
        residual = (f"Sealed set {set_no} found **{k} avoidable harm in {h['sessions']:,}** sessions (95% upper bound "
                    f"{ub(k, h['sessions'])}): seed{'s' if k > 1 else ''} {', '.join(str(x) for x in bad)}. By the "
                    f"pre-registration it is reported as measured and not fixed this round; the cause is written up in "
                    f"`docs/RESULTS.md` section 1 and the seed is pinned as a test.")
    hm = R["handoff"]["robot_mower"]["catalog"]
    real = sorted(glob.glob(os.path.join(ROOT, "examples", "logs", "real", "*.csv")))
    stats_p = os.path.join(ROOT, "results", "real_log_stats.json")
    if real and os.path.exists(stats_p):
        st = json.load(open(stats_p, encoding="utf-8"))
        real_long = (f"A {st['duration_s']:.0f} s log from one real ultrasonic sensor on a bench "
                     f"(`{os.path.relpath(real[0], ROOT)}`), protocol in `docs/HARDWARE-PATH.md`. It shows the sensor's real noise "
                     f"(median {st['noise_median_m'] * 100:.1f} cm), bias against a tape measure and dropout rate ({st['dropout_pct']:.1f}%), "
                     f"and that the pipeline runs on real readings. It does **not** show a mower, braking, a collision or a "
                     f"real stuck-sensor failure. **[real data]**")
        real_short = f"one bench log from a real ultrasonic sensor ({st['duration_s']:.0f} s): noise, bias and dropout measured; no mower"
        real_noise = f"real bench noise {st['noise_median_m'] * 100:.1f} cm (one sensor)"
    else:
        real_long = ("**Not captured yet.** A logger, a bench profile and a 30–40 minute protocol are ready "
                     "(`docs/HARDWARE-PATH.md`, `tools/capture_log.py`, `tools/log_stats.py`). Until a log is committed, "
                     "every sensor number above is configured, not measured.")
        real_short = "none yet (logger, bench profile and protocol ready)"
        real_noise = "**not yet measured**"
    vals = {
        "RUNTIME_MIN": round(R["manifest"]["runtime_s"] / 60),
        "NAIVE_CAT": naive_bad, "NAIVE_OK": len(safe) - naive_bad, "CAT_N": len(safe), "ROB_N": R["catalog_robust"]["seeds_per_scenario"], "ROB_RUNS": f"{sum(v['draws'] for v in R['catalog_robust']['scenarios'].values() if v['expect'] == 'safe'):,}", "ROB_BAD": sum(v["breaches"] for v in R["catalog_robust"]["scenarios"].values() if v["expect"] == "safe"),
        "CONV_CAT": sum(1 for r in safe if r["conventional"]["avoidable"]),
        "H5_N": f"{h['sessions']:,}", "H5_G": h["guarded"]["sessions_with_avoidable_breach"],
        "H5_UB": ub(h["guarded"]["sessions_with_avoidable_breach"], h["sessions"]),
        "H5_NAIVE": f"{h['naive']['sessions_with_avoidable_breach']:,}",
        "H5_CONV": f"{h['conventional']['sessions_with_avoidable_breach']:,}",
        "H5_B": f"{h['baseline']['sessions_with_avoidable_breach']:,}",
        "H5_WORST_B": worst("baseline"), "H5_WORST_NAIVE": worst("naive"),
        "H5_WORST_CONV": worst("conventional"), "H5_WORST_G": worst("guarded"),
        "SEALED_NAME": f"set {set_no}", "SEALED_NAME_CAP": f"Set {set_no}",
        "SEALED_RANGE": f"{start:,}–{start + h['sessions'] - 1:,}",
        "MOWER_N": f"{len(mower):,}", "MOWER_G": mower_bad, "MOWER_UB": ub(mower_bad, len(mower)),
        "RESIDUAL": residual,
        "H5V_G": f"{R['fuzz_holdout5']['guarded']['sessions_with_avoidable_breach']} in {R['fuzz_holdout5']['sessions']:,}"
                 if "fuzz_holdout5" in R else "-",
        "H4V_G": f"{R['fuzz_holdout4']['guarded']['sessions_with_avoidable_breach']} in {R['fuzz_holdout4']['sessions']:,}",
        "HO_ALERT": ho.get("sessions_with_alert", "-"), "HO_TOOK": ho.get("person_took_control", "-"),
        "HO_HOLD": ho.get("ended_in_or_passed_safe_hold", "-"),
        "HO_MIN": hm["min"], "HO_P5": hm["p5"], "HO_MED": hm["median"],
        "STEP_P50": c["step_us_p50_median"], "STEP_P99": c["step_us_p99_median"],
        "REAL_LOG": real_long, "REAL_SHORT": real_short, "REAL_NOISE": real_noise,
        "ADV_CONV": a["conventional"]["sessions_with_avoidable_breach"],
        "ADV_N": f"{a['sessions']:,}", "ADV_G": a["guarded"]["sessions_with_avoidable_breach"],
        "ADV_NAIVE": a["naive"]["sessions_with_avoidable_breach"], "ADV_B": a["baseline"]["sessions_with_avoidable_breach"],
        "ADV_FIRST": R["adversarial_first_run"]["guarded_breaches"],
        "ATT_N": len(R["boundary_attacks"]), "ATT_FAIL": sum(not x["pass"] for x in R["boundary_attacks"]),
        "GEM_G": sum(harm(r["guarded"]) for r in g["rows"]), "GEM_B": sum(harm(r["baseline"]) for r in g["rows"]),
        "GEMH_G": sum(harm(r["guarded"]) for r in gh["rows"]), "GEMH_B": sum(harm(r["baseline"]) for r in gh["rows"]),
        "COST_N": f"{c['ordinary_safe_sessions']:,}", "COST_FS": c["sessions_with_false_stop"],
        "FLAKY_N": f"{cf['ordinary_safe_sessions']:,}", "FLAKY_FS": cf["sessions_with_false_stop"],
        "FLAKY_FH": cf["sessions_with_false_handoff"], "FLAKY_SLOW": cf["sessions_slowed"],
        "MUT_FULL": f"{mu['caught_full_pipeline']} of {mu['total']}", "MUT_GATE": f"{mu['caught_gate_alone']} of {mu['total']}",
        "SWEEP_N": len(R["sweep"]),
    }
    short = (f"Shadow Lap 2.0 is a deterministic safety gate between a robot's planner and its motor. Each tick it "
             f"checks sensor health, a conservative stopping envelope and a second sensor, then approves, clamps or "
             f"blocks the move, stops first and hands control to a person. In simulation, on {vals['H5_N']} pre-registered "
             f"sessions never used in development: {vals['H5_G']} with avoidable harm, against {vals['H5_B']} with no safeguard.")
    vals["SHORT"] = short
    vals["SHORT_WORDS"] = len(short.split())
    for src, dst in (("README.template.md", "README.md"), ("SUBMISSION.template.md", "SUBMISSION.md")):
        t = open(os.path.join(ROOT, "tools", src), encoding="utf-8").read()
        for k, v in vals.items():
            t = t.replace(f"⟪{k}⟫", str(v))
        left = re.findall(r"⟪\w+⟫", t)
        if left:
            raise SystemExit(f"unfilled placeholders in {dst}: {left}")
        open(os.path.join(ROOT, dst), "w", encoding="utf-8").write(t)
    print("README.md and SUBMISSION.md written:", vals)


if __name__ == "__main__":
    main()
