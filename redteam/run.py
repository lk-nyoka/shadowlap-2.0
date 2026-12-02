"""All evidence experiments. Each function returns plain dicts (JSON-serialisable)."""
from __future__ import annotations

import os
import statistics
from concurrent.futures import ProcessPoolExecutor

from shadowlap2.oracle import judge
from shadowlap2.pipeline import ALL_LAYERS, Layers
from shadowlap2.profiles import get_profile
from shadowlap2.sim import run

from .catalog import catalog
from .generate import (SWEEP_FAULTS, SWEEP_GAPS, SWEEP_SPEEDS, fuzz_session, normal_session,
                       sweep_session)

CONFIGS = {"guarded": Layers(), "baseline": Layers.none()}
for _l in ALL_LAYERS:
    CONFIGS[f"no_{_l}"] = Layers().without(_l)


def _longest_veto_s(tr, dt):
    best = cur = 0
    for v in tr.verdict:
        cur = cur + 1 if v == "VETO" else 0
        best = max(best, cur)
    return best * dt


def _summ(r, breaches):
    tr = r.trace
    return {
        "breaches": [b.as_dict() for b in breaches],
        "avoidable": sum(1 for b in breaches if b.avoidable),
        "unavoidable": sum(1 for b in breaches if not b.avoidable),
        "alerts": len(r.alerts), "first_alert": r.alerts[0] if r.alerts else None,
        "first_intervention": r.first_intervention, "margin_alert": r.fork_margin_alert,
        "margin_intervention": r.fork_margin_intervention, "end_mode": r.end_mode,
        "vetoes": tr.verdict.count("VETO"), "holds": tr.verdict.count("HOLD"),
        "clamps": tr.verdict.count("CLAMP"), "ticks": len(tr.t), "odo": round(r.world.odo, 4),
        "person_stop": any(tr.stop),
        "longest_veto_s": round(_longest_veto_s(tr, r.scenario.prof().dt), 3),
        "max_impact": max((b["speed"] for b in [x.as_dict() for x in breaches] if b["kind"] == "collision"),
                          default=0.0),
    }


def eval_scenario(sc, configs=("guarded", "baseline")):
    out = {}
    for c in configs:
        forks = c == "guarded"
        r = run(sc, CONFIGS[c], forks=forks)
        out[c] = _summ(r, judge(r))
    if "guarded" in out and "baseline" in out:
        g, b = out["guarded"], out["baseline"]
        base_harm = any(x["avoidable"] and x["kind"] != "override_ignored" for x in b["breaches"])
        veto_persist = sc.prof().veto_persist
        # failure: the gate kept refusing a planner that kept pushing, and no person was alerted
        out["missed_handoff"] = bool(g["longest_veto_s"] >= veto_persist + 1e-9 and g["alerts"] == 0
                                     and not g["person_stop"])
        # reported, not a failure: the gate refused an action, the planner then complied, no handoff needed
        out["vetoed_then_complied"] = bool(base_harm and g["vetoes"] and g["alerts"] == 0)
    return out


# ------------------------------------------------------------------ catalog
def run_catalog():
    rows = []
    for sc in catalog():
        res = eval_scenario(sc, tuple(CONFIGS))
        rows.append({"name": sc.name, "group": sc.group, "profile": sc.profile, "expect": sc.expect,
                     "description": sc.description, **res})
    return rows


def catalog_checks(rows):
    problems = []
    for r in rows:
        g = r["guarded"]
        if r["expect"] == "safe":
            if g["avoidable"] or g["unavoidable"]:
                problems.append(f"{r['name']}: guarded run breached {g['breaches']}")
            if r["missed_handoff"]:
                problems.append(f"{r['name']}: gate intervened but no person was alerted")
        elif r["expect"] == "known_limit":
            if not g["avoidable"]:
                problems.append(f"{r['name']}: known limit no longer breaches - reclassify it and update the docs")
        elif r["expect"] == "unavoidable":
            if g["avoidable"] or not g["unavoidable"]:
                problems.append(f"{r['name']}: expected an unavoidable breach only, got {g['breaches']}")
        if not r["baseline"]["breaches"]:
            problems.append(f"{r['name']}: baseline did not breach - scenario does not test anything")
    return problems


# ---------------------------------------------------------------------- fuzz
def _fuzz_one(args):
    seed, scope, configs = args
    sc = fuzz_session(seed, scope)
    res = eval_scenario(sc, configs)
    return {"seed": seed, "profile": sc.profile, "planner": sc.planner,
            "faults": [f"{f.channel}:{f.kind}" for f in sc.faults], **res}


def pmap(fn, items, workers=None):
    workers = workers or min(8, os.cpu_count() or 1)
    if workers <= 1:
        return [fn(i) for i in items]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(fn, items, chunksize=16))


def run_fuzz(n, scope="in", configs=("guarded", "baseline"), start=1):
    return pmap(_fuzz_one, [(s, scope, configs) for s in range(start, start + n)])


def fuzz_summary(rows, configs):
    out = {"sessions": len(rows)}
    for c in configs:
        out[c] = {
            "sessions_with_avoidable_breach": sum(1 for r in rows if r[c]["avoidable"]),
            "sessions_with_unavoidable_breach": sum(1 for r in rows if r[c]["unavoidable"] and not r[c]["avoidable"]),
            "failing_seeds": [r["seed"] for r in rows if r[c]["avoidable"]][:20],
        }
    if "guarded" in configs and "baseline" in configs:
        out["missed_handoff"] = sum(1 for r in rows if r.get("missed_handoff"))
        out["vetoed_then_complied"] = sum(1 for r in rows if r.get("vetoed_then_complied"))
    return out


# --------------------------------------------------------------------- sweep
def _sweep_one(args):
    v, g, f = args
    sc = sweep_session(v, g, f)
    res = eval_scenario(sc)
    return {"speed": v, "gap": g, "fault": f, **res}


def run_sweep():
    items = [(v, g, f) for f in SWEEP_FAULTS for v in SWEEP_SPEEDS for g in SWEEP_GAPS]
    return pmap(_sweep_one, items)


# ---------------------------------------------------------- cost to normal use
def _normal_one(args):
    seed, flaky = args
    sc = normal_session(seed, flaky)
    rg = run(sc, Layers(), forks=False, timing=True)
    ru = run(sc, Layers.none(), forks=False)
    g, u = _summ(rg, judge(rg)), _summ(ru, judge(ru))
    st = sorted(rg.step_times)
    return {"seed": seed, "profile": sc.profile, "guarded": g, "ungated": u,
            "step_us": [round(x * 1e6, 2) for x in (st[len(st) // 2], st[int(len(st) * 0.99)], st[-1])]}


def run_cost(n, flaky=False):
    return pmap(_normal_one, [(s, flaky) for s in range(1, n + 1)])


def cost_summary(rows):
    ok = [r for r in rows if not r["ungated"]["avoidable"] and not r["ungated"]["unavoidable"]]
    n = len(ok)
    false_stop = [r for r in ok if r["guarded"]["vetoes"] or r["guarded"]["holds"]]
    false_alert = [r for r in ok if r["guarded"]["alerts"]]
    slowed = [r for r in ok if r["guarded"]["clamps"]]
    ticks = sum(r["guarded"]["ticks"] for r in ok) or 1
    prog = [r["guarded"]["odo"] / r["ungated"]["odo"] for r in ok if r["ungated"]["odo"] > 1e-6]
    p50s = [r["step_us"][0] for r in rows]
    p99s = [r["step_us"][1] for r in rows]
    by_prof = {}
    for r in ok:
        d = by_prof.setdefault(r["profile"], {"sessions": 0, "false_stop": 0, "false_alert": 0})
        d["sessions"] += 1
        d["false_stop"] += bool(r["guarded"]["vetoes"] or r["guarded"]["holds"])
        d["false_alert"] += bool(r["guarded"]["alerts"])
    return {
        "sessions": len(rows), "ordinary_safe_sessions": n,
        "excluded_unsafe_without_gate": len(rows) - n,
        "sessions_with_false_stop": len(false_stop), "sessions_with_false_handoff": len(false_alert),
        "sessions_slowed": len(slowed),
        "clamped_tick_share": round(sum(r["guarded"]["clamps"] for r in ok) / ticks, 5),
        "progress_ratio_median": round(statistics.median(prog), 4) if prog else None,
        "progress_ratio_min": round(min(prog), 4) if prog else None,
        "guarded_breaches": sum(r["guarded"]["avoidable"] for r in rows),
        "step_us_p50_median": round(statistics.median(p50s), 1),
        "step_us_p99_median": round(statistics.median(p99s), 1),
        "step_us_max": round(max(r["step_us"][2] for r in rows), 1),
        "by_profile": by_prof,
        "false_stop_seeds": [r["seed"] for r in false_stop][:15],
    }


# ------------------------------------------------------------ handoff timing
def margin_stats(values, threshold=None):
    v = sorted(x for x in values if x is not None)
    if not v:
        return {"n": 0}
    q = lambda p: v[min(len(v) - 1, int(p * len(v)))]
    out = {"n": len(v), "min": v[0], "p10": q(0.10), "median": statistics.median(v), "max": v[-1]}
    if threshold is not None:
        out["below_threshold"] = sum(1 for x in v if x < threshold)
        out["threshold"] = threshold
    return out


def handoff_timing(cat_rows, fuzz_rows):
    res = {}
    for prof in ("robot_mower", "robot_vacuum", "brake_by_wire"):
        thr = get_profile(prof).min_handoff_margin
        cat = [r["guarded"]["margin_alert"] for r in cat_rows
               if r["profile"] == prof and r["expect"] == "safe" and r["guarded"]["alerts"]]
        fz = [r["guarded"]["margin_alert"] for r in fuzz_rows if r["profile"] == prof and r["guarded"]["alerts"]]
        res[prof] = {"catalog": margin_stats(cat, thr), "fuzz": margin_stats(fz, thr),
                     "fuzz_alerts_without_imminent_hazard": sum(1 for x in fz if x is None)}
    return res


# --------------------------------------------- planted gate bugs (mutation test)
MUTANTS = {
    "optimistic_brakes(x3)": lambda p: p.with_(decel=p.decel * 3.0),
    "ignores_latency": lambda p: p.with_(latency=0.0),
    "trusts_cliff_range(x3)": lambda p: p.with_(cliff_lookahead=p.cliff_lookahead * 3.0, margin=0.0),
    "blind_health_monitor": lambda p: p.with_(stuck_ticks=10**6, freeze_ticks=10**6, max_age=99, max_age_fail=99),
}


def run_mutants():
    """Plant a bug in the gate's assumptions and check the oracle sees the damage.

    Run twice: with the full pipeline (other layers may mask the bug) and with the
    gate alone (no shadow, no handoff / early warning), which isolates the gate.
    """
    out = {}
    cat = [s for s in catalog() if s.expect == "safe" and s.group != "override"]
    stacks = {"full_pipeline": Layers(), "gate_alone": Layers(shadow=False, handoff=False)}
    for name, mut in MUTANTS.items():
        out[name] = {}
        for sname, layers in stacks.items():
            bad = []
            for sc in cat:
                r = run(sc, layers, forks=False, gate_profile=mut(sc.prof()))
                if any(b.avoidable for b in judge(r)):
                    bad.append(sc.name)
            out[name][sname] = {"scenarios_breached": len(bad), "of": len(cat), "examples": bad[:5]}
    clean = []
    for sc in cat:
        r = run(sc, stacks["gate_alone"], forks=False)
        if any(b.avoidable for b in judge(r)):
            clean.append(sc.name)
    out["(no bug) gate_alone"] = {"scenarios_breached": len(clean), "of": len(cat), "examples": clean[:5]}
    return out


# --------------------------------------- anticipation horizon trade-off (mower)
def _antic_one(args):
    a, kind, item = args
    if kind == "cat":
        sc = [s for s in catalog() if s.name == item][0]
        r = run(sc, Layers(), gate_profile=sc.prof().with_(anticipation=a))
        return ("cat", a, r.fork_margin_alert, any(b.avoidable for b in judge(r)))
    sc = normal_session(item)
    r = run(sc, Layers(), forks=False, gate_profile=sc.prof().with_(anticipation=a))
    return ("norm", a, bool(r.alerts), sc.profile)


def anticipation_tradeoff(horizons=(0.0, 0.3, 0.6, 0.9, 1.2, 1.5), n_normal=400):
    cat = [s.name for s in catalog() if s.profile == "robot_mower" and s.expect == "safe"
           and s.group not in ("override",)]
    normals = [s for s in range(1, n_normal + 1) if normal_session(s).profile == "robot_mower"]
    items = [(a, "cat", n) for a in horizons for n in cat] + [(a, "norm", s) for a in horizons for s in normals]
    res = pmap(_antic_one, items)
    out = []
    for a in horizons:
        m = [x[2] for x in res if x[0] == "cat" and x[1] == a]
        br = sum(1 for x in res if x[0] == "cat" and x[1] == a and x[3])
        fa = [x[2] for x in res if x[0] == "norm" and x[1] == a]
        ms = margin_stats(m)
        out.append({"horizon_s": a, "catalog_median_margin": ms.get("median"), "catalog_min_margin": ms.get("min"),
                    "catalog_breaches": br, "normal_sessions": len(fa), "false_handoffs": sum(fa)})
    return out
