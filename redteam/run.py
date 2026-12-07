"""All evidence experiments. Each function returns plain dicts (JSON-serialisable)."""
from __future__ import annotations

import os
import statistics
from concurrent.futures import ProcessPoolExecutor

from shadowlap2.oracle import judge
from shadowlap2.pipeline import ALL_LAYERS, Layers
from shadowlap2.profiles import get_profile
from shadowlap2.sim import run

from .adversarial import adversarial_session
from .catalog import catalog
from .naive import NaiveStop
from .generate import (SWEEP_FAULTS, SWEEP_GAPS, SWEEP_SPEEDS, fuzz_session, normal_session,
                       sweep_session)

CONFIGS = {"guarded": Layers(), "baseline": Layers.none(),
           # conventional rung: stopping envelope + sensor-health watchdog on the primary sensor only
           # (no shadow checker, no handoff / early warning; STOP still obeyed)
           "conventional": Layers(shadow=False, handoff=False)}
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
        "safe_hold": "SAFE_HOLD" in tr.mode, "person_took_control": "HUMAN_CONTROL" in tr.mode,
        "intervention_ticks": {"clamp": tr.verdict.count("CLAMP"), "veto": tr.verdict.count("VETO"),
                               "hold": tr.verdict.count("HOLD"), "override": tr.verdict.count("OVERRIDE")},
        "max_impact": max((b["speed"] for b in [x.as_dict() for x in breaches] if b["kind"] == "collision"),
                          default=0.0),
    }


def eval_scenario(sc, configs=("guarded", "baseline")):
    out = {}
    for c in configs:
        forks = c == "guarded"
        if c == "naive":
            r = run(sc, forks=False, pipeline_factory=NaiveStop)
        else:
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
        res = eval_scenario(sc, tuple(CONFIGS) + ("naive",))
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


def _adv_one(args):
    seed, configs = args
    sc = adversarial_session(seed)
    res = eval_scenario(sc, configs)
    return {"seed": seed, "profile": sc.profile, "planner": sc.planner,
            "faults": [f"{f.channel}:{f.kind}" for f in sc.faults], **res}


def run_adversarial(n, configs=("guarded", "baseline", "naive", "conventional")):
    return pmap(_adv_one, [(s, configs) for s in range(1, n + 1)])


def _median_or_zero(xs):
    return round(statistics.median(xs), 3) if xs else 0.0


def fuzz_summary(rows, configs):
    out = {"sessions": len(rows)}
    for c in configs:
        out[c] = {
            "sessions_with_avoidable_breach": sum(1 for r in rows if r[c]["avoidable"]),
            "sessions_with_unavoidable_breach": sum(1 for r in rows if r[c]["unavoidable"] and not r[c]["avoidable"]),
            "failing_seeds": [r["seed"] for r in rows if r[c]["avoidable"]][:20],
            # severity of AVOIDABLE collisions only (unavoidable ones are counted separately above)
            "worst_avoidable_collision_mps": round(max((b["speed"] for r in rows for b in r[c]["breaches"]
                                                        if b["kind"] == "collision" and b["avoidable"]), default=0.0), 3),
            "median_avoidable_collision_mps": _median_or_zero([b["speed"] for r in rows for b in r[c]["breaches"]
                                                               if b["kind"] == "collision" and b["avoidable"]]),
            "sessions_with_avoidable_collision": sum(1 for r in rows if any(b["kind"] == "collision" and b["avoidable"]
                                                                           for b in r[c]["breaches"])),
        }
    if "guarded" in configs:
        g = [r["guarded"] for r in rows]
        out["handoff_outcomes"] = {"sessions_with_alert": sum(1 for x in g if x["alerts"]),
                                   "person_took_control": sum(1 for x in g if x["person_took_control"]),
                                   "ended_in_or_passed_safe_hold": sum(1 for x in g if x["safe_hold"])}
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
        "intervention_share_of_ticks": {k: round(sum(r["guarded"]["intervention_ticks"][k] for r in ok) / ticks, 5)
                                        for k in ("clamp", "veto", "hold", "override")},
        "clamped_ticks_per_slowed_session_median": (statistics.median([r["guarded"]["clamps"] for r in slowed])
                                                    if slowed else 0),
    }


# ------------------------------------------------------------ handoff timing
def margin_stats(values, threshold=None):
    v = sorted(x for x in values if x is not None)
    if not v:
        return {"n": 0}
    q = lambda p: v[min(len(v) - 1, int(p * len(v)))]
    out = {"n": len(v), "min": v[0], "p5": q(0.05), "p10": q(0.10), "median": statistics.median(v),
           "p95": q(0.95), "max": v[-1]}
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
    # wrong numbers in the profile
    "optimistic brakes (decel x3)": ("profile", lambda p: p.with_(decel=p.decel * 3.0)),
    "latency ignored": ("profile", lambda p: p.with_(latency=0.0)),
    "cliff look-ahead over-trusted (x3, no margin)": ("profile", lambda p: p.with_(cliff_lookahead=p.cliff_lookahead * 3.0, margin=0.0)),
    "sign error on the margin": ("profile", lambda p: p.with_(margin=-p.margin)),
    "cliff threshold x10 (drops missed)": ("profile", lambda p: p.with_(cliff_drop=p.cliff_drop * 10.0)),
    "blind health monitor (no stuck/frozen/age rules)": ("profile", lambda p: p.with_(stuck_ticks=10**6, freeze_ticks=10**6, max_age=99, max_age_fail=99)),
    "rated speed cap x2": ("profile", lambda p: p.with_(v_max=p.v_max * 2.0)),
    # wrong code
    "stopping formula drops the v^2 term": ("code", "no_v2"),
    "unit error: range read in cm as m (x100)": ("code", "units"),
    "sensor age ignored": ("code", "no_age"),
    "approach speed ignored": ("code", "no_approach"),
    "sensor mapping swapped (gate reads range_b as range_a)": ("code", "swap"),
}


def _patched(kind):
    """Context manager applying a code mutant inside this worker process, then restoring."""
    import contextlib
    import shadowlap2.gate as G
    import shadowlap2.health as H

    @contextlib.contextmanager
    def cm():
        saved = {}
        try:
            if kind == "no_v2":
                saved["msd"] = G.max_speed_for_distance
                G.max_speed_for_distance = lambda d, lat, dec: max(0.0, d) / max(lat, 1e-3)
            elif kind == "units":
                saved["check"] = H.SensorHealthMonitor._check
                orig = H.SensorHealthMonitor._check
                def chk(self, ch, frame, _o=orig):
                    h = _o(self, ch, frame)
                    if ch == "range_a" and h.value is not None:
                        h.value = h.value * 100.0
                    return h
                H.SensorHealthMonitor._check = chk
            elif kind == "no_age":
                saved["check"] = H.SensorHealthMonitor._check
                orig = H.SensorHealthMonitor._check
                def chk(self, ch, frame, _o=orig):
                    h = _o(self, ch, frame)
                    h.age = 0.0
                    return h
                H.SensorHealthMonitor._check = chk
            elif kind == "no_approach":
                saved["hist"] = True
                G.BoundaryGate._no_approach = True
            elif kind == "swap":
                saved["RANGE_A"] = G.RANGE_A
                G.RANGE_A = "range_b"
            yield
        finally:
            if "msd" in saved:
                G.max_speed_for_distance = saved["msd"]
            if "check" in saved:
                H.SensorHealthMonitor._check = saved["check"]
            if "hist" in saved:
                G.BoundaryGate._no_approach = False
            if "RANGE_A" in saved:
                G.RANGE_A = saved["RANGE_A"]
    return cm()


def _mutant_one(args):
    name, stack_name, sc_name = args
    stacks = {"full_pipeline": Layers(), "gate_alone": Layers(shadow=False, handoff=False)}
    sc = [s for s in catalog() if s.name == sc_name][0]
    layers = stacks[stack_name]
    if name is None:
        r = run(sc, layers, forks=False)
    else:
        kind, how = MUTANTS[name]
        if kind == "profile":
            r = run(sc, layers, forks=False, gate_profile=how(sc.prof()))
        else:
            with _patched(how):
                r = run(sc, layers, forks=False)
    return (name, stack_name, sc_name, any(b.avoidable for b in judge(r)))


def run_mutants():
    """Plant one bug at a time (wrong numbers or wrong code) and count the extra breaches the oracle sees.

    A mutant is CAUGHT in a stack if it breaches at least one catalog scenario that the same stack
    without the bug does not. Survivors are listed: they are either masked by another layer or a real
    blind spot of the catalog.
    """
    cat = [s.name for s in catalog() if s.expect == "safe" and s.group != "override"]
    items = [(n, st, sc) for n in [None] + list(MUTANTS) for st in ("full_pipeline", "gate_alone") for sc in cat]
    res = pmap(_mutant_one, items)
    base = {st: {sc for (n, s2, sc, bad) in res if n is None and s2 == st and bad} for st in ("full_pipeline", "gate_alone")}
    out = {"scenarios": len(cat), "no_bug_breaches": {k: sorted(v) for k, v in base.items()}, "mutants": {}}
    for n in MUTANTS:
        row = {}
        for st in ("full_pipeline", "gate_alone"):
            bad = {sc for (m, s2, sc, b) in res if m == n and s2 == st and b}
            extra = sorted(bad - base[st])
            row[st] = {"breaches": len(bad), "extra_vs_no_bug": len(extra), "caught": bool(extra), "examples": extra[:4]}
        out["mutants"][n] = row
    for st in ("full_pipeline", "gate_alone"):
        out[f"caught_{st}"] = sum(1 for n in MUTANTS if out["mutants"][n][st]["caught"])
    out["total"] = len(MUTANTS)
    return out


# ----------------------------------------- plant mismatch: the real device differs from the profile
def _plant_one(args):
    factor, extra_lat, sc_name = args
    sc = [s for s in catalog() if s.name == sc_name][0]
    p = sc.prof()
    sc.true_decel = p.decel * factor
    sc.true_latency = p.latency + extra_lat
    r = run(sc, Layers(), forks=False)
    br = [b for b in judge(r) if b.avoidable]
    return (factor, extra_lat, sc_name, bool(br), max((b.speed for b in br), default=0.0))


def plant_mismatch(factors=(0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.33), lags=(0.0, 0.05, 0.10)):
    """Real braking at a fraction of what the gate assumes, and extra real actuator lag. Mower and vacuum."""
    cat = [s.name for s in catalog() if s.expect == "safe" and s.profile in ("robot_mower", "robot_vacuum")
           and s.group not in ("override", "actuator")]
    res = pmap(_plant_one, [(f, l, n) for f in factors for l in lags for n in cat])
    out = []
    for f in factors:
        for l in lags:
            rows = [x for x in res if x[0] == f and x[1] == l]
            out.append({"brake_fraction_of_assumed": f, "extra_latency_s": l, "scenarios": len(rows),
                        "breached": sum(1 for x in rows if x[3]), "worst_impact_mps": round(max(x[4] for x in rows), 3)})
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


def _robust_one(args):
    name, seed = args
    import dataclasses
    sc = dataclasses.replace([s for s in catalog() if s.name == name][0], seed=seed)
    b = [x for x in judge(run(sc, forks=False)) if x.avoidable]
    return name, seed, (max(x.speed for x in b) if b else 0.0)


def catalog_robustness(n_seeds):
    """Every in-scope and known-limit catalog scenario under n_seeds different sensor-noise draws.

    One draw per scenario can pass by luck (round 3 called bbw_wet_road_demand_not_met safe from a single draw;
    it breaches in about 13% of draws). In-scope scenarios must be safe in every draw; known limits report a rate.
    """
    from concurrent.futures import ProcessPoolExecutor
    names = [s.name for s in catalog() if s.expect in ("safe", "known_limit") and s.group != "override"]
    expect = {s.name: s.expect for s in catalog()}
    items = [(nm, 20_000 + k) for nm in names for k in range(n_seeds)]
    with ProcessPoolExecutor() as ex:
        res = list(ex.map(_robust_one, items, chunksize=8))
    out = {}
    for nm in names:
        sp = [v for (m, _, v) in res if m == nm]
        out[nm] = {"expect": expect[nm], "draws": len(sp), "breaches": sum(1 for v in sp if v > 0),
                   "worst_mps": round(max(sp), 3)}
    return {"seeds_per_scenario": n_seeds, "first_seed": 20_000, "scenarios": out}


def _boundary_one(args):
    prof, where, v, seed = args
    from shadowlap2.profiles import PROFILES
    from shadowlap2.sim import Obstacle, Scenario
    p = PROFILES[prof]
    hi = p.sensors["range_a"].hi
    sc = Scenario(name=f"boundary_{prof}_{where}_{v}", group="boundary", description="", profile=prof,
                  planner="blind", cruise=min(p.v_max, 25.0), seed=seed,
                  obstacles=[Obstacle(hi if where == "edge" else 2 * hi, vx=-v, label="approaching object")])
    return prof, where, v, any(b.avoidable for b in judge(run(sc, forks=False)))


def object_speed_boundary(n_seeds):
    """How fast an approaching object can be before the gate fails, per profile (outside review, round 4).

    A blind planner at cruise speed; one object starts at the range sensor's limit ("edge": in view at start-up,
    no history) or twice that ("beyond": comes into view). Speeds from a quarter of the profile's claimed
    max_object_speed to twice it. Every speed at or below the claim must give no avoidable harm in every draw.
    """
    from concurrent.futures import ProcessPoolExecutor
    from shadowlap2.profiles import PROFILES
    fr = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
    items = [(pr, w, round(PROFILES[pr].max_object_speed * f, 3), 30_000 + k)
             for pr in ("robot_mower", "robot_vacuum", "brake_by_wire") for w in ("edge", "beyond")
             for f in fr for k in range(n_seeds)]
    with ProcessPoolExecutor() as ex:
        res = list(ex.map(_boundary_one, items, chunksize=8))
    out = {}
    for pr, w, v, bad in res:
        row = out.setdefault(pr, {"max_object_speed": PROFILES[pr].max_object_speed, "rows": {}})
        cell = row["rows"].setdefault(f"{w}@{v}", {"where": w, "speed": v, "draws": 0, "harm": 0})
        cell["draws"] += 1
        cell["harm"] += int(bad)
    return {"seeds": n_seeds, "profiles": out}
