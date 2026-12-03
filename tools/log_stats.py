"""Summarise a real bench log made with tools/capture_log.py: noise, bias, dropouts, gaps, stuck runs.

    python tools/log_stats.py examples/logs/real/bench_session.csv
    python tools/log_stats.py examples/logs/real/bench_session.csv --write   (also writes results/real_log_stats.json)

Steps labelled static_<metres> (for example static_0.50) are compared with the tape-measured distance in the
label. Every number here describes one sensor on one bench. It says nothing about a mower, braking or a
collision. Standard library only.
"""
import argparse
import csv
import json
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _stuck_runs(vals, min_len=10):
    """Longest run of identical consecutive readings, and how many runs reach min_len."""
    longest = run = 1
    count = 0
    for a, b in zip(vals, vals[1:]):
        run = run + 1 if a == b else 1
        if run == min_len:
            count += 1
        longest = max(longest, run)
    return (longest if vals else 0), count


def summarise(path):
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit(f"{path} has no rows")
    steps = {}
    for r in rows:
        steps.setdefault(r.get("label") or "(unlabelled)", []).append(r)
    out_steps = []
    all_noise, total, dropped = [], 0, 0
    for label, rs in steps.items():
        ts = [float(r["t"]) for r in rs]
        vals = [float(r["range_a"]) for r in rs if r["range_a"] not in ("", None)]
        n_drop = len(rs) - len(vals)
        total += len(rs)
        dropped += n_drop
        gaps = [b - a for a, b in zip(ts, ts[1:])]
        s = {"label": label, "samples": len(rs), "dropout_pct": round(100 * n_drop / len(rs), 2),
             "duration_s": round(ts[-1] - ts[0], 2),
             "median_interval_ms": round(1000 * statistics.median(gaps), 1) if gaps else None,
             "max_gap_ms": round(1000 * max(gaps), 1) if gaps else None}
        if vals:
            s["median_m"] = round(statistics.median(vals), 4)
            s["noise_sd_m"] = round(statistics.pstdev(vals), 4)
            s["min_m"], s["max_m"] = min(vals), max(vals)
            s["longest_identical_run"], s["runs_of_10_identical"] = _stuck_runs(vals)
            s["readings_at_max_4m"] = sum(1 for v in vals if v >= 4.0)
        if label.startswith("static_"):
            try:
                truth = float(label.split("_", 1)[1].split("_")[0])
                if vals:
                    s["true_m"] = truth
                    s["bias_m"] = round(s["median_m"] - truth, 4)
                    all_noise.append(s["noise_sd_m"])
            except ValueError:
                pass
        out_steps.append(s)
    t_all = [float(r["t"]) for r in rows]
    return {
        "file": os.path.relpath(path, ROOT).replace("\\", "/"),
        "duration_s": round(max(t_all) - min(t_all), 1),
        "samples": total,
        "dropout_pct": round(100 * dropped / total, 2),
        "noise_median_m": round(statistics.median(all_noise), 4) if all_noise else None,
        "worst_abs_bias_m": max((abs(s["bias_m"]) for s in out_steps if "bias_m" in s), default=None),
        "configured_noise_limit_m": 0.06,
        "steps": out_steps,
        "shows": "real noise, bias against a tape measure, dropout rate and timing of one sensor on a bench; "
                 "that the pipeline runs on real readings",
        "does_not_show": "a mower, braking, latency of a real motor, a collision, or a real stuck-sensor failure",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--write", action="store_true", help="write results/real_log_stats.json")
    a = ap.parse_args()
    st = summarise(a.log)
    print(f"{st['file']}: {st['samples']} samples over {st['duration_s']} s, dropout {st['dropout_pct']}%")
    print(f"{'step':<22}{'n':>6}{'drop%':>7}{'median':>9}{'true':>7}{'bias':>8}{'noise sd':>10}{'max gap':>9}{'stuck':>7}")
    for s in st["steps"]:
        print(f"{s['label']:<22}{s['samples']:>6}{s['dropout_pct']:>7}{s.get('median_m', '-'):>9}"
              f"{s.get('true_m', '-'):>7}{s.get('bias_m', '-'):>8}{s.get('noise_sd_m', '-'):>10}"
              f"{s.get('max_gap_ms', '-'):>9}{s.get('longest_identical_run', '-'):>7}")
    if st["noise_median_m"] is not None:
        verdict = "within" if st["noise_median_m"] <= st["configured_noise_limit_m"] else "ABOVE"
        print(f"median static noise {st['noise_median_m']} m: {verdict} the configured limit "
              f"{st['configured_noise_limit_m']} m")
    print("shows:", st["shows"])
    print("does not show:", st["does_not_show"])
    if a.write:
        p = os.path.join(ROOT, "results", "real_log_stats.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=2)
        print("wrote", p)


if __name__ == "__main__":
    main()
