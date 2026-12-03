"""Fill README.md and SUBMISSION.md from their templates in tools/ and the generated results, so the numbers cannot drift.

    python tools/fill_readme.py
"""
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
    vals = {
        "RUNTIME_MIN": round(R["manifest"]["runtime_s"] / 60),
        "NAIVE_CAT": naive_bad, "NAIVE_OK": len(safe) - naive_bad,
        "H4_N": f"{h['sessions']:,}", "H4_G": h["guarded"]["sessions_with_avoidable_breach"],
        "H4_UB": f"{100 * {0: 3.0, 1: 4.74, 2: 6.30}[h['guarded']['sessions_with_avoidable_breach']] / h['sessions']:.2f}%", "H4_NAIVE": f"{h['naive']['sessions_with_avoidable_breach']:,}",
        "H4_B": f"{h['baseline']['sessions_with_avoidable_breach']:,}",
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
             f"blocks the move, stops first and hands control to a person. On 3,000 never-seen test sessions: {vals['H4_G']} harm.")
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
