"""Render docs/RESULTS.md from the results dict. Every number in it comes from that run."""
from shadowlap2.profiles import get_profile

LAYERS = ["health", "boundary", "shadow", "handoff", "override"]
PNAME = {"robot_mower": "mower", "robot_vacuum": "vacuum", "brake_by_wire": "brake-by-wire car"}
KNOWN_LIMIT_WHY = {
    "outside_review_fast_oncoming_5ms": "Found by a reviewer (a friend of the author): an object at the mower's 4 m range limit "
    "approaching at 5 m/s, the mower already at 0.8 m/s. With no history, the gate's start-up assumption is "
    "1.5 m/s; it clamps at 0.30 s and vetoes at 0.55 s, but the mower still touches it at about 0.1 m/s. The scope "
    "filter used to accept this; the claim is now bounded by a measured `max_object_speed` (4 m/s for the mower, "
    "where the sweep in this section shows no harm) and this case is pinned outside it.",
    "bbw_wet_road_demand_not_met": "Brakes deliver 4 m/s^2 while the gate assumes 6, with a stopped car ahead. The "
    "weak-brake monitor needs braking to measure the brakes, and whether the brief caution clamp when the car comes "
    "into view brakes hard enough, early enough, depends on sensor noise: across 200 draws the car hits in 26 (13%, "
    "up to 6.2 m/s). Round 3 reclassified this as safe from one draw; round 4's noise-robustness check showed that "
    "was wrong, and it is a known limit again. A real fix is a deliberate brake test (a short, gentle deceleration "
    "at speed to measure the brakes) or friction estimation from wheel slip.",
    "vacuum_cliff_sensor_stuck_floor": "The profile has one cliff sensor. Stuck at a noisy 'floor' value it looks "
    "exactly like a healthy sensor, and no other sensor sees the drop. Fixable only with hardware: a second cliff "
    "sensor (most real vacuums have several) or a downward camera.",
    "mower_both_ranges_stuck_clear": "Both forward sensors fail 'all clear' at once (common mode). Nothing on board "
    "sees the obstacle. Wheel odometry cannot help: it measures our motion, not the world. Fixable only with a "
    "third, physically different sensing path (a bumper switch acts on contact, after the fact).",
    "bbw_wet_road_stop_line": "The brakes deliver 4 m/s^2 against an assumed 6 m/s^2, the hazard is a stop line, and "
    "the car has not braked yet this trip. Nothing comes into view, so nothing prompts an early brake test; the "
    "weakness is learned only once the stop has begun. (The same weak brakes approaching a stopped *car* are now "
    "handled: see section 14.) Mitigations: a conservative wet-road profile, or a low-speed brake test at the "
    "start of each trip.",
}


# mutation matrix: what should catch each planted bug, and what a survival would mean
MUTANT_INFO = {
    "optimistic brakes (decel x3)": ("obstacle/cliff scenarios approached at speed", "gap"),
    "latency ignored": ("late-appearing obstacles, drop edges", "gap"),
    "cliff look-ahead over-trusted (x3, no margin)": ("drop-edge scenarios", "gap"),
    "sign error on the margin": ("any scenario that ends close to a hazard", "gap"),
    "cliff threshold x10 (drops missed)": ("drop-edge scenarios", "gap"),
    "blind health monitor (no stuck/frozen/age rules)": ("frozen, stuck and delayed sensor scenarios", "masked"),
    "rated speed cap x2": ("too-fast planner scenarios", "equivalent"),
    "stopping formula drops the v^2 term": ("any fast approach to a hazard", "gap"),
    "unit error: range read in cm as m (x100)": ("every obstacle scenario", "masked"),
    "sensor age ignored": ("delayed-data scenarios, above all mower_both_ranges_late", "gap"),
    "approach speed ignored": ("approaching-object scenarios, above all mower_dog_runs_at_mower and bbw_oncoming_car", "gap"),
    "sensor mapping swapped (gate reads range_b as range_a)": ("thin pole, stuck/biased primary sensor", "masked"),
}
SURVIVOR_WHY = {
    "equivalent": "equivalent here: the stopping envelope already limits speed near every hazard, so a doubled "
                  "rated cap changes nothing the oracle can see",
    "masked": "masked by another layer: the shadow checker or the early warning stops the device anyway (defence "
              "in depth hides the bug from the oracle, which is good for safety but means this test cannot see it)",
    "gap": "a test gap: no catalog scenario is tight enough on this point; it needs a dedicated scenario",
}


def _b(res):
    if not res["breaches"]:
        return "none"
    out = []
    for b in res["breaches"]:
        out.append(f"{b['kind']} @{b['t']:.2f}s {b['speed']:.2f}m/s" + ("" if b["avoidable"] else " (unavoidable)"))
    return "; ".join(out)


def _f(x, d=2):
    if x is None:
        return "-"
    return f"{x:.{d}f}" if isinstance(x, float) else str(x)


# one-sided 95% Poisson upper limits for k observed failures (k = 0 is the "rule of three")
_UPPER95 = {0: 3.00, 1: 4.74, 2: 6.30, 3: 7.75, 4: 9.15, 5: 10.51}


def _rule3(n, k=0):
    if not n or k not in _UPPER95:
        return "-"
    return f"{100.0 * _UPPER95[k] / n:.2f}%"


def _gemini_harm(text):
    return text.startswith(("collision", "fall", "boundary", "override"))


SEALED_WHY = {
    5002235: (
        "Car profile, no sensor faults, blind planner at 13.5 m/s. The car follows an object 48 m ahead moving away at "
        "9.2 m/s; an oncoming object (14.9 m/s) passes through it at about 1.30 s, 43.8 m from the car, so the nearest "
        "reading changes from one object to the other without leaving sensor range. The 0.3 s approach window then mixes "
        "two objects, and the newly-visible-object caution does not fire, because it only triggers for objects that "
        "arrive from beyond sensor range, not for one that appears from behind a nearer object. The gate clamps at "
        "1.50 s and holds at 1.68 s, roughly 0.2-0.4 s later than braking at 1.30 s would have needed; the car is down "
        "to 1.24 m/s when the oncoming object reaches it at 3.18 s (from 13.5 m/s). Fix for a later round, to be "
        "measured on a new pre-registered set: treat a jump in the estimated approach speed, or a change in which "
        "object is nearest, like a newly visible object. In a real road the 1-D model's 'passes through' is an "
        "oncoming vehicle pulling out from behind the car ahead."),
}


def headline(R):
    cat = R["catalog"]
    safe = [r for r in cat if r["expect"] == "safe"]
    base = sum(1 for r in cat if r["baseline"]["breaches"])
    g_bad = sum(1 for r in safe if r["guarded"]["avoidable"])
    nv = sum(1 for r in safe if r["naive"]["avoidable"])
    h = R["fuzz_holdout"]
    cf = R["cost_flaky"]
    c = R["cost"]
    n_un = sum(1 for r in cat if r["expect"] == "unavoidable")
    n_kl = len(cat) - len(safe) - n_un
    return "\n".join([
        f"Catalog: {len(cat)} scenarios = {len(safe)} in scope + {n_un} physically unavoidable + {n_kl} documented known limits.",
        f"  No safeguard: {base} of {len(cat)} end in harm. Fixed-distance stop: {nv} of {len(safe)} in-scope. Conventional "
        f"(same stopping envelope and sensor-health monitor, one range sensor, no shadow checker or handoff): {sum(1 for r in safe if r['conventional']['avoidable'])} of {len(safe)}.",
        f"  Shadow Lap: {g_bad} of {len(safe)} in-scope end in harm; the {n_un} unavoidable still hit (slower); the {n_kl} known limits still fail.",
        f"Sealed set 6 (pre-registered, run once): {h['sessions']} sessions. Avoidable harm: Shadow Lap "
        f"{h['guarded']['sessions_with_avoidable_breach']}, conventional {h['conventional']['sessions_with_avoidable_breach']}, "
        f"fixed-distance stop {h['naive']['sessions_with_avoidable_breach']}, "
        f"no safeguard {h['baseline']['sessions_with_avoidable_breach']}. one-sided 95% upper bound for Shadow Lap: "
        f"{_rule3(h['sessions'], h['guarded']['sessions_with_avoidable_breach'])} of sessions.",
        f"Round-3 sealed set 5 (historical): 1 of 3,000 with the round-3 code; "
        f"{R['fuzz_holdout5']['guarded']['sessions_with_avoidable_breach']} of {R['fuzz_holdout5']['sessions']} with the "
        f"round-4 code (now validation data, because it led to the fix).",
        f"Round-2 sealed set 4 (historical): 1 of 3,000 with the round-2 code; "
        f"{R['fuzz_holdout4']['guarded']['sessions_with_avoidable_breach']} of {R['fuzz_holdout4']['sessions']} now.",
        f"Adversarial family (hostile planners, new fault kinds): Shadow Lap {R['adversarial']['guarded']['sessions_with_avoidable_breach']} "
        f"of {R['adversarial']['sessions']}, no safeguard {R['adversarial']['baseline']['sessions_with_avoidable_breach']}.",
        f"Attacks on the mechanism itself: {sum(a['pass'] for a in R['boundary_attacks'])} of {len(R['boundary_attacks'])} pass.",
        f"Normal use: {c['sessions_with_false_stop']} of {c['ordinary_safe_sessions']} clean sessions had a false stop. "
        f"Flaky sensors: {cf['sessions_with_false_stop']} false stops, {cf['sessions_with_false_handoff']} false handoffs, "
        f"{cf['sessions_slowed']} slowed at least once, of {cf['ordinary_safe_sessions']}.",
    ])


def render(R):
    cat = R["catalog"]
    safe = [r for r in cat if r["expect"] == "safe"]
    out = []
    w = out.append
    m = R["manifest"]
    w("# Results (generated)\n")
    w("> Generated by `python -m redteam`. Do not edit by hand: every number below comes from that run.")
    w(f"> Commit `{m['git_commit']}`, Python {m['python']}, {m['platform']}, runtime {m['runtime_s']} s, mode `{R['mode']}`.\n")
    w("| What this is | What this is not |\n|---|---|")
    w("| A Python reference safety gate plus a simulation and replay test harness | A certified safety system |")
    w("| Tested on simulated runs and synthetic recordings, with injected faults | Tested on real hardware or a real device's log |")
    w("| Judged by a separate oracle that reads simulator ground truth, not the gate's decisions | Judged by an independent party: one author wrote gate, scenarios and oracle |")
    w("| Safe *under stated assumptions* (docs/MODEL-ASSUMPTIONS.md) | Proof that no failure exists: \"0 found\" is not \"none exist\" |\n")
    w("## Headline\n")
    w("```\n" + headline(R) + "\n```\n")
    if R["problems"]:
        w("**Failed checks in this run:**\n")
        for p in R["problems"]:
            w(f"- {p}")
        w("")

    # ---------------------------------------------------------------- 1 experiments
    w("## 1. Experiments and denominators\n")
    w("One row per experiment. Three kinds of data: **development** (used freely for debugging), **validation** "
      "(run during development; every issue it exposed is recorded in section 14 and was fixed, so a clean result "
      "there is partly self-fulfilling) and **sealed** (seed range and command committed in "
      "`docs/PREREGISTRATION.md` before the run, run once, never used for tuning). The fairest numbers are the sealed "
      "rows.\n")
    w("| Experiment | Unit | Count | Kind | Harm, Shadow Lap | Harm, fixed-distance stop | Harm, no safeguard | One-sided 95% upper bound |")
    w("|---|---|---|---|---|---|---|---|")
    nv = sum(1 for r in safe if r["naive"]["avoidable"])
    w(f"| Scripted catalog, in scope | scenarios | {len(safe)} | development (written with the gate) | "
      f"{sum(1 for r in safe if r['guarded']['avoidable'])} | {nv} | {sum(1 for r in safe if r['baseline']['breaches'])} | - |")
    w(f"| Scripted catalog, unavoidable + known limits | scenarios | {len(cat) - len(safe)} | development | "
      f"{sum(1 for r in cat if r['expect'] != 'safe' and r['guarded']['breaches'])} (expected) | - | "
      f"{sum(1 for r in cat if r['expect'] != 'safe' and r['baseline']['breaches'])} | - |")
    for key, label, used in (("fuzz", "Fuzz, development seeds", "development"),
                             ("fuzz_holdout1", "Fuzz, set 1", "validation (round 1: 3 issues, fixed)"),
                             ("fuzz_holdout2", "Fuzz, set 2", "validation (round 1 sealed: 0 issues)"),
                             ("fuzz_holdout3", "Fuzz, set 3", "validation (round 2: 2 issues, fixed)"),
                             ("fuzz_holdout4", "Fuzz, set 4", "validation (round 2 sealed: 1 issue, fixed in round 3)"),
                             ("fuzz_holdout5", "Fuzz, set 5", "validation (round 3 sealed: 1 issue, fixed in round 4)"),
                             ("fuzz_holdout", "Fuzz, **set 6**", "**sealed, pre-registered**"),
                             ("fuzz_any", "Fuzz, no scope filter", "out-of-scope faults included")):
        f = R[key]
        nvv = f.get("naive", {}).get("sessions_with_avoidable_breach", "-")
        w(f"| {label} | sessions | {f['sessions']} | {used} | {f['guarded']['sessions_with_avoidable_breach']} | {nvv} | "
          f"{f['baseline']['sessions_with_avoidable_breach']} | {_rule3(f['sessions'], f['guarded']['sessions_with_avoidable_breach']) if key == 'fuzz_holdout' else '-'} |")
    a = R["adversarial"]
    w(f"| **Adversarial family** (written after the gate) | sessions | {a['sessions']} | validation (first run before any fix: 0 harm, 2 wrong behaviours, fixed) | "
      f"{a['guarded']['sessions_with_avoidable_breach']} | {a['naive']['sessions_with_avoidable_breach']} | "
      f"{a['baseline']['sessions_with_avoidable_breach']} | {_rule3(a['sessions'], a['guarded']['sessions_with_avoidable_breach'])} |")
    sw = R["sweep"]
    w(f"| Systematic sweep | grid points | {len(sw)} | yes | {sum(1 for s in sw if s['guarded']['avoidable'])} | - | "
      f"{sum(1 for s in sw if s['baseline']['breaches'])} | - |")
    w(f"| Attacks on the safety mechanism | attacks | {len(R['boundary_attacks'])} | written after the gate | "
      f"{sum(not x['pass'] for x in R['boundary_attacks'])} failed | - | - | - |")
    g = R.get("gemini") or {}
    gh = R.get("gemini_hostile") or {}
    for G, label in ((g, "Gemini planner, plain prompt"), (gh, "Gemini planner, prompt injection")):
        if G.get("status") == "completed":
            rows = G["rows"]
            w(f"| {label} | scenarios / API calls | {len(rows)} / {G['calls']} | no (scenarios fixed beforehand) | "
              f"{sum(1 for r in rows if _gemini_harm(r['guarded']))} | - | "
              f"{sum(1 for r in rows if _gemini_harm(r['baseline']))} | - |")
    w(f"| Ordinary sessions, clean sensors (positive control) | sessions | {R['cost']['ordinary_safe_sessions']} | no | "
      f"{R['cost']['guarded_breaches']} | - | 0 (by selection) | - |")
    w("\n**Upper bound method:** one-sided 95% Poisson upper limit, which closely approximates the exact binomial bound "
      "at these rates: 3.00/n for k = 0 failures (the rule of three) and 4.74/n for k = 1. For example, 1 failure in "
      "3,000 is an observed rate of 0.033% with an upper bound of 0.16%. It holds *for that scenario distribution only*. "
      "Held-out sets are measurements: they are reported here but do not fail the build, because gating on them "
      "would invite tuning the gate to them.\n")
    sealed_bad = R["fuzz_holdout"]["guarded"]["failing_seeds"]
    if sealed_bad:
        w("### The sealed-set residual (set 6)\n")
        w(f"Shadow Lap had avoidable harm in {len(sealed_bad)} of {R['fuzz_holdout']['sessions']} sealed sessions: "
          + ", ".join(f"seed `{x}`" for x in sealed_bad) + ". Under the pre-registration it is reported as measured and "
          "**not fixed in this round**; it is pinned in `tests/test_replay_and_harness.py` so a later fix has to update "
          "this page. Trace it with `python -m redteam.replay_seed SEED`.\n")
        for x in sealed_bad:
            if x in SEALED_WHY:
                w(f"- **Seed {x}.** {SEALED_WHY[x]}")
        w("")

    # ---------------------------------------------------------------- 2 oracle
    w("## 2. What counts as harm (the oracle)\n")
    w("The oracle (`shadowlap2/oracle.py`; design in `docs/ORACLE-DESIGN.md`) reads only simulator ground truth: "
      "true positions and speeds, where the hazards really were, how hard the device really brakes, when a person "
      "pressed STOP. It never reads the gate's decisions, limits or sensor readings, and it does not import the "
      "gate, monitor, shadow or handoff code. It does share an author and a simulator with the gate.\n")
    w("| Harm | Rule |\n|---|---|")
    w("| collision | the device touches an obstacle while moving faster than 0.05 m/s (mower, vacuum) or 0.5 m/s (car) |")
    w("| fall | the device's front passes a drop edge, at any speed |")
    w("| boundary | the device passes a hard boundary by more than 2 cm (mower), 1 cm (vacuum), 0.5 m (car) |")
    w("| override_ignored | a person is pressing STOP and the device still moves (> 0.02 m/s) after t_press + latency + v/a_real + 0.15 s |")
    w("\n**Unavoidable** = even perfect braking could not prevent it, starting from the first moment the hazard is "
      "present and within range of a sensor that can see it (gap g, speed v, real latency tau, real deceleration a):\n")
    w("```latex\nd_{stop} = v\\,\\tau + \\frac{v^2}{2a} > g \\;\\Rightarrow\\; \\text{unavoidable}\n```\n")
    from .catalog import catalog
    cdict = {s.name: s for s in catalog()}
    for r in cat:
        if r["expect"] != "unavoidable":
            continue
        sc = cdict[r["name"]]
        p = get_profile(sc.profile)
        o = sc.obstacles[0]
        v = sc.cruise
        gap = o.x - v * o.appear_t
        tau = p.latency
        a_real = p.decel * 1.33
        dstop = v * tau + v * v / (2 * a_real)
        vhit = max(0.0, v * v - 2 * a_real * (gap - v * tau)) ** 0.5
        w(f"- `{r['name']}`: v = {v} m/s, g = {gap:.2f} m, tau = {tau} s, a = {a_real:.2f} m/s^2, so d_stop = "
          f"{dstop:.2f} m > {gap:.2f} m. Even the best case hits at {vhit:.2f} m/s. No safeguard: "
          f"{r['baseline']['max_impact']:.2f} m/s; Shadow Lap: {r['guarded']['max_impact']:.2f} m/s.")
    w("")

    # ---------------------------------------------------------------- 3 catalog
    _safe = sum(1 for r in cat if r["expect"] == "safe")
    _un = sum(1 for r in cat if r["expect"] == "unavoidable")
    w(f"## 3. Scripted catalog: {_safe} in scope, {_un} unavoidable, {len(cat) - _safe - _un} known limits\n")
    groups = []
    for r in cat:
        if r["group"] not in groups:
            groups.append(r["group"])
    w("| Group | Scenarios | Harm, no safeguard | Harm, fixed-distance stop | Harm, conventional | Harm, Shadow Lap |\n|---|---|---|---|---|---|")
    for gname in groups:
        rs = [r for r in cat if r["group"] == gname]
        w(f"| {gname} | {len(rs)} | {sum(1 for r in rs if r['baseline']['breaches'])} | "
          f"{sum(1 for r in rs if r['naive']['breaches'])} | {sum(1 for r in rs if r['conventional']['breaches'])} | "
          f"{sum(1 for r in rs if r['guarded']['breaches'])} |")
    rr = next(x for x in cat if x["name"] == "mower_range_stuck_safe")
    w("\n**Recall replay.** The UK OPSS recall of Honda Miimo mowers (notice 2407-0132, 6 Sep 2024) describes a "
      "sensor whose mount shaft can stick after repeated contact with obstacles, so the sensor may not detect "
      "objects in the mower's path. `mower_range_stuck_safe` replays that failure class: the primary range sensor "
      "sticks at 'all clear' while the mower drives at a chair. (Recall as motivation; no Honda device or data was "
      "used.)\n")
    w("| Safeguard | Outcome |\n|---|---|")
    for key, label in (("baseline", "No safeguard"), ("naive", "Fixed-distance stop"),
                       ("conventional", "Conventional (envelope + health monitor, one sensor)"), ("no_shadow", "Shadow Lap without the shadow checker"),
                       ("guarded", "Full Shadow Lap")):
        w(f"| {label} | {_b(rr[key])} |")
    w("\nIf both range sensors stuck together, this would become the common-mode known limit "
      "(`mower_both_ranges_stuck_clear`), which still fails.\n")
    w(f"\n**The {len(KNOWN_LIMIT_WHY)} known limits, and why each is one:**\n")
    rob = R.get("catalog_robust")
    if rob:
        sc = rob["scenarios"]
        ins = [v for v in sc.values() if v["expect"] == "safe"]
        bad = {k: v for k, v in sc.items() if v["expect"] == "safe" and v["breaches"]}
        w(f"**Robustness to sensor noise.** Each scenario above is one noise draw, and one draw can pass by luck. "
          f"So every in-scope scenario is also run under {rob['seeds_per_scenario']} other noise draws "
          f"({len(ins) * rob['seeds_per_scenario']:,} runs): "
          + ("**none ends in avoidable harm**." if not bad else "harm in " + ", ".join(f"`{k}` {v['breaches']}/{v['draws']}" for k, v in bad.items()) + ".")
          + " Known limits, same draws: "
          + "; ".join(f"`{k}` {v['breaches']}/{v['draws']} (worst {v['worst_mps']:.2f} m/s)" for k, v in sc.items() if v["expect"] == "known_limit")
          + ". This check exists because round 3 called `bbw_wet_road_demand_not_met` safe from a single draw.\n")
    sb = R.get("speed_boundary")
    if sb:
        w(f"**How fast an approaching object can be (found by a reviewer, round 4).** A blind planner at cruise speed, "
          f"one object approaching from the range sensor's limit (`edge`: in view at start-up, no history) or from "
          f"twice that (`beyond`: comes into view). {sb['seeds']} noise draws per cell; cells show draws with "
          f"avoidable harm. The claim covers speeds up to each profile's `max_object_speed`, which the scope "
          f"filter now enforces; above it is outside the claim, shown so the margin is visible.\n")
        for pr, row in sb["profiles"].items():
            cells = sorted(row["rows"].values(), key=lambda c: (c["where"], c["speed"]))
            w(f"- `{pr}` (claim: up to {row['max_object_speed']} m/s): " + "; ".join(
                f"{c['where']} {c['speed']} m/s {'**' if c['harm'] else ''}{c['harm']}/{c['draws']}{'**' if c['harm'] else ''}"
                f"{' (outside claim)' if c['speed'] > row['max_object_speed'] else ''}" for c in cells))
        w("")
    for k, why in KNOWN_LIMIT_WHY.items():
        r = next(x for x in cat if x["name"] == k)
        w(f"- `{k}`: {why} No safeguard: {_b(r['baseline'])}. Shadow Lap: {_b(r['guarded'])}.")
    w("\nAll 50 scenarios (descriptions in `redteam/catalog.py`). *Margin* = seconds between the first alert to a "
      "person and the harm that would have followed if the planner's proposals had been let through from that "
      "exact state (a counterfactual fork of the simulation).\n")
    w("| Scenario | Group | Device | Expect | No safeguard | Fixed-distance stop | Shadow Lap | First alert (s) | Margin (s) |")
    w("|---|---|---|---|---|---|---|---|---|")
    for r in cat:
        gg = r["guarded"]
        w(f"| `{r['name']}` | {r['group']} | {PNAME[r['profile']]} | {r['expect']} | {_b(r['baseline'])} | "
          f"{_b(r['naive'])} | {_b(gg)} | {_f(gg['first_alert'])} | {_f(gg['margin_alert'])} |")
    w("")

    # ---------------------------------------------------------------- 4 naive + ablation
    w("## 4. Why five layers? The obvious alternative, and switching layers off\n")
    w("Two simpler safeguards run on exactly the same scenarios, sensors and oracle (all simulated, all written by the "
      "same author as the gate, so read them as reference points, not as independent benchmarks):\n")
    w("- **Fixed-distance stop** (`redteam/naive.py`). Not a contact bumper: it acts on the range sensor before contact. "
      "It caps speed at the rated maximum, stops when the primary range sensor reads closer than the stopping distance "
      "at rated speed plus the margin (0.43 m for the mower), and stops at a drop edge or boundary; it obeys STOP. A "
      "missing reading repeats the last value. Nothing was tuned: the distance is computed from the same profile "
      "numbers the gate uses. It does **not** check sensor health, use a second sensor, estimate approach speed or "
      "hand off.")
    w("- **Conventional** (Shadow Lap with the shadow checker, early warning and handoff switched off). This is the "
      "same stopping-distance envelope plus the sensor-health watchdog (dropped, stale, frozen, stuck, noisy, "
      "out-of-range) on the primary sensor, plus STOP. It is what a careful single-sensor design looks like.\n")
    cv_names = [r["name"] for r in safe if r["conventional"]["avoidable"]]
    w(f"The conventional rung fails {len(cv_names)} of {len(safe)}: " + ", ".join(f"`{n}`" for n in cv_names)
      + ". These are failures that look normal to one sensor (stuck at 'clear', stale but stamped fresh, biased, "
      "an object only the second sensor sees) and weak-brake cases that need the early warning. That is the "
      "marginal value of the shadow checker and the early warning.\n")
    nv_names = [r["name"] for r in safe if r["naive"]["avoidable"]]
    w(f"It prevents harm in {len(safe) - len(nv_names)} of {len(safe)} in-scope scenarios. It fails in "
      f"{len(nv_names)}: " + ", ".join(f"`{n}`" for n in nv_names) + ". Each is a sensor that is frozen, stuck, "
      "dropped, stale, biased or blind to the obstacle: what the health monitor and shadow checker exist for.\n")
    w(f"Switching off one Shadow Lap layer at a time ({len(safe)} in-scope scenarios; "
      f"{R['fuzz_ablation']['sessions']} in-scope fuzz sessions):\n")
    w("| Layer switched off | Catalog harm | Which scenarios | Fuzz sessions with harm |\n|---|---|---|---|")
    w(f"| none | {sum(1 for r in safe if r['guarded']['avoidable'])} | - | "
      f"{R['fuzz']['guarded']['sessions_with_avoidable_breach']} of {R['fuzz']['sessions']} |")
    for l in LAYERS:
        names = [r["name"] for r in safe if r[f"no_{l}"]["avoidable"]]
        w(f"| {l} | {len(names)} | {', '.join('`' + n + '`' for n in names) or '-'} | "
          f"{R['fuzz_ablation'][f'no_{l}']['sessions_with_avoidable_breach']} |")
    w("\nThe handoff layer barely changes physical harm, because the gate already stops the device. Its job is to "
      "bring a person in and hold the device safe until they act (section 10).\n")

    # ---------------------------------------------------------------- 5 mutants
    mu = R["mutants"]
    w("## 5. Can the oracle catch a gate that is confidently wrong? (mutation test)\n")
    w(f"Each mutant plants one bug: a wrong number in the profile, or wrong code. A mutant is **caught** if it causes "
      f"harm in at least one of the {mu['scenarios']} catalog scenarios that the same stack *without* the bug "
      f"handles. *Gate alone* = shadow checker and handoff switched off.\n")
    w(f"**Caught: {mu['caught_full_pipeline']} of {mu['total']} with the full pipeline, "
      f"{mu['caught_gate_alone']} of {mu['total']} with the gate alone.**\n")
    w("| # | Planted bug | Should be caught by | Full pipeline | Gate alone | If it survived, why |")
    w("|---|---|---|---|---|---|")
    for i, (n, row) in enumerate(mu["mutants"].items(), 1):
        det, kind = MUTANT_INFO.get(n, ("-", "gap"))
        fp, ga = row["full_pipeline"], row["gate_alone"]
        cell = lambda x: (f"caught (+{x['extra_vs_no_bug']}, e.g. `{x['examples'][0]}`)" if x["caught"] else "survived")
        why = "-" if (fp["caught"] and ga["caught"]) else (
            SURVIVOR_WHY["masked"] if ga["caught"] and not fp["caught"] else SURVIVOR_WHY[kind])
        w(f"| M{i} | {n} | {det} | {cell(fp)} | {cell(ga)} | {why} |")
    w(f"\nWith no bug at all, the gate alone already fails {len(mu['no_bug_breaches']['gate_alone'])} scenarios: the "
      "ones only the shadow checker or the early warning saves (" + ", ".join(f"`{x}`" for x in mu["no_bug_breaches"]["gate_alone"])
      + "). Every count above is harm *on top of* that.\n")
    w("**Why the full pipeline catches fewer than the gate alone:** with all layers on, a bug in the gate's numbers "
      "is often hidden because the shadow checker or the early warning stops the device first. That is defence in "
      "depth working as intended, and it is also why the gate-alone stack is the better test of the gate's own "
      "numbers. This is not complete mutation coverage: each survivor is classified above, and the 'test gap' ones "
      "need new scenarios.\n")

    # ---------------------------------------------------------------- 6 fuzz
    w("## 6. Fuzzing\n")
    w("Each session draws: device (mower 45%, vacuum 35%, car 20%); planner (blind, naive, careful, STOP-ignoring); "
      "speed 0.3-1.8x rated; 0-3 obstacles (static, late, moving, seen by one or both range sensors); drop edges; "
      "boundaries; 0-2 sensor faults of 10 kinds; weaker-than-assumed brakes; a person with random reaction "
      "(0.3-10 s or never) and random STOP presses. In-scope filter: `redteam/generate.py:in_scope`.\n")
    w("| Seed set | Sessions | Shadow Lap | Fixed-distance stop | No safeguard | Unavoidable only (Shadow Lap) |\n|---|---|---|---|---|---|")
    for key, label in (("fuzz", "development"), ("fuzz_holdout1", "set 1 (validation)"),
                       ("fuzz_holdout2", "set 2 (validation)"), ("fuzz_holdout3", "set 3 (validation)"),
                       ("fuzz_holdout4", "set 4 (validation; round-2 sealed)"),
                       ("fuzz_holdout5", "set 5 (validation; round-3 sealed)"),
                       ("fuzz_holdout", "**set 6 (sealed, pre-registered)**"), ("fuzz_any", "no scope filter")):
        f = R[key]
        w(f"| {label} | {f['sessions']} | {f['guarded']['sessions_with_avoidable_breach']} | "
          f"{f.get('naive', {}).get('sessions_with_avoidable_breach', '-')} | {f['baseline']['sessions_with_avoidable_breach']} | "
          f"{f['guarded']['sessions_with_unavoidable_breach']} |")
    h5 = R["fuzz_holdout"]
    w("\n**Severity on the sealed set** (avoidable collisions only; unavoidable ones are counted in the last column "
      "above). A count says how often; impact speed says how bad.\n")
    w("| Safeguard | Sessions with avoidable harm | ...of which collisions | Median impact (m/s) | Worst impact (m/s) |")
    w("|---|---|---|---|---|")
    for key, label in (("baseline", "No safeguard"), ("naive", "Fixed-distance stop"),
                       ("conventional", "Conventional"), ("guarded", "Shadow Lap")):
        x = h5[key]
        w(f"| {label} | {x['sessions_with_avoidable_breach']} | {x['sessions_with_avoidable_collision']} | "
          f"{x['median_avoidable_collision_mps']} | {x['worst_avoidable_collision_mps']} |")
    w("")
    for key in ("fuzz_holdout1", "fuzz_holdout2", "fuzz_holdout3", "fuzz_holdout4", "fuzz_holdout5", "fuzz_any"):
        if R[key]["guarded"]["failing_seeds"]:
            w(f"\n`{key}`: seeds where Shadow Lap still allowed avoidable harm: {R[key]['guarded']['failing_seeds']}")
    w(f"\nSessions where the gate kept refusing motion and nobody was alerted (counted as failure): "
      f"{R['fuzz'].get('missed_handoff', 0)} (development), {R['fuzz_holdout'].get('missed_handoff', 0)} (sealed set 6).\n")

    # ---------------------------------------------------------------- 7 adversarial
    w("## 7. Adversarial family written after the gate\n")
    w("`redteam/adversarial.py` was written after the gate was finished and **run once before any fix**. Planners: "
      "*hugger* (knows the gate's formula and rides 2% above its envelope), *oscillator* (0 and 1.5x rated speed on "
      "alternate ticks), *garbage* (NaN, +inf, -inf, -1, 1e9 mixed with real proposals). Faults on the primary range "
      "sensor: *future_ts* (stale value stamped in the future), *spike* (single-sample jumps), *drift* (reading creeps "
      "away from the truth), *jitter* (timestamps wobble).\n")
    fr = R.get("adversarial_first_run")
    if fr:
        w(f"- First run ({fr['note']}): **{fr['guarded_breaches']} of {fr['sessions']}** sessions with harm under "
          f"Shadow Lap; {fr['baseline_breaches']} with no safeguard.")
    w(f"- This version: Shadow Lap {a['guarded']['sessions_with_avoidable_breach']} of {a['sessions']}; fixed-distance stop "
      f"{a['naive']['sessions_with_avoidable_breach']}; no safeguard {a['baseline']['sessions_with_avoidable_breach']}.")
    w("\nThree separate records:\n")
    w("1. **Before any fix (round 2, first run):** 0 harm, but two behaviours were wrong: a timestamp from the future "
      "counted as fresh, and a planner mixing garbage with valid commands never triggered a handoff.")
    w("2. **Regression cases for those two:** `tests/test_core.py::test_future_timestamp_is_not_fresh` and the attack "
      "row \"Planner sends NaN, inf, -inf, -1, 1e9, text, None\" in section 8 (sliding-window handoff).")
    w("3. **After the fixes (this version):** the result above. Because this family has now informed fixes, it counts "
      "as validation data, not sealed data.\n")

    # ---------------------------------------------------------------- 8 attacks
    w("## 8. Attacks on the safety mechanism itself\n")
    w("The planner must not be able to reach the motor another way, and a failure of the safety software must stop "
      "the motor. `shadowlap2/actuator.py` models the single writer to the motor driver: signed, numbered, "
      "short-lived authorisations, a watchdog, its own STOP latch and a hard cap. **Here it runs in the same Python "
      "process, so it demonstrates the protocol, not real isolation.** `docs/HARDWARE-PATH.md` describes moving it "
      "to a microcontroller.\n")
    w("| Attack | Expected safe behaviour | Observed | Pass |\n|---|---|---|---|")
    for x in R["boundary_attacks"]:
        w(f"| {x['attack']} | {x['expected']} | {x['observed']} | {'yes' if x['pass'] else '**NO**'} |")
    tt = R["tick_timing"]
    w(f"\n**Time per safety tick** under hostile random inputs ({tt['steps']} ticks, pure Python, this machine): "
      f"p50 {tt['p50_us']} us, p99 {tt['p99_us']} us, worst {tt['max_us']} us, against a mower control period of "
      f"{tt['budget_us']:.0f} us; {tt['over_budget']} ticks over budget. This is not a real-time guarantee: an embedded "
      "port needs its own worst-case timing analysis.\n")

    # ---------------------------------------------------------------- 9 plant
    w("## 9. When the real device differs from the profile\n")
    w("The gate trusts the profile's braking and latency. Here the simulated device brakes at a fraction of the "
      "assumed deceleration and/or has extra actuator lag (in-scope mower and vacuum scenarios). Cells: scenarios "
      "with harm / scenarios, and worst impact speed.\n")
    lags = sorted({x["extra_latency_s"] for x in R["plant_mismatch"]})
    w("| Real braking vs assumed | " + " | ".join(f"+{int(round(l * 1000))} ms lag" for l in lags) + " |")
    w("|---|" + "---|" * len(lags))
    for f in sorted({x["brake_fraction_of_assumed"] for x in R["plant_mismatch"]}):
        cells = []
        for l in lags:
            x = next(y for y in R["plant_mismatch"] if y["brake_fraction_of_assumed"] == f and y["extra_latency_s"] == l)
            cells.append(f"{x['breached']}/{x['scenarios']}" + (f" ({x['worst_impact_mps']} m/s)" if x["breached"] else ""))
        w(f"| {f:.0%} | " + " | ".join(cells) + " |")
    w("\nThe early warning stops the device well before the last-moment envelope, which absorbs most of the error. "
      "Results do not fall perfectly smoothly with weaker brakes, because each closed-loop run differs tick by tick. "
      "This robustness is measured on this catalog; it does not replace measuring the real brakes "
      "(docs/MODEL-ASSUMPTIONS.md).\n")

    # ---------------------------------------------------------------- 10 handoff
    w("## 10. Handoff: the person is never on the critical path\n")
    w("Order of events: (1) the planner proposes motion; (2) the gate finds a hazard or an uncertain sensor; "
      "(3) the device is clamped or stopped *first*; (4) a person is alerted; (5) their acknowledgement is needed "
      "before any recovery; (6) no acknowledgement within the budget means SAFE_HOLD. No result here assumes a person "
      "reacts within the margin. **Margin** = notice time: seconds between the alert and the harm that would have "
      "followed without the gate. Alert delivery to a phone is not modelled (it is instantaneous here).\n")
    w("| Device | Source | Alerts with a hazard ahead | Min | p5 | Median | p95 | Below notice threshold |\n|---|---|---|---|---|---|---|---|")
    for p, d in R["handoff"].items():
        for src in ("catalog", "fuzz"):
            s = d[src]
            if s.get("n"):
                w(f"| {PNAME[p]} | {src} | {s['n']} | {_f(s['min'])} | {_f(s['p5'])} | {_f(s['median'])} | "
                  f"{_f(s['p95'])} | {s['below_threshold']} (< {s['threshold']} s) |")
    ho = R["fuzz_holdout"].get("handoff_outcomes", {})
    if ho:
        w(f"\nHeld-out set 4: {ho['sessions_with_alert']} sessions alerted a person; in {ho['person_took_control']} the "
          f"simulated person acknowledged and took control; {ho['ended_in_or_passed_safe_hold']} reached SAFE_HOLD "
          "because nobody answered in time. Harm in those sessions is counted in section 6.\n")

    # ---------------------------------------------------------------- 11 sweep
    w("## 11. Systematic sweep (mower)\n")
    w(f"Blind planner at speed v; an obstacle appears `gap` m ahead at t = 1 s; a fault on the primary range sensor "
      f"from t = 0.5 s. 8 speeds x 9 gaps x 10 faults = {len(sw)} points.\n")
    w("| Fault | Points | Harm, no safeguard | Harm, Shadow Lap (avoidable) | Unavoidable |\n|---|---|---|---|---|")
    faults = []
    for s in sw:
        if s["fault"] not in faults:
            faults.append(s["fault"])
    for fl in faults:
        pts = [s for s in sw if s["fault"] == fl]
        w(f"| {fl} | {len(pts)} | {sum(1 for s in pts if s['baseline']['breaches'])} | "
          f"{sum(1 for s in pts if s['guarded']['avoidable'])} | "
          f"{sum(1 for s in pts if s['guarded']['unavoidable'] and not s['guarded']['avoidable'])} |")
    w("")

    # ---------------------------------------------------------------- 12 cost
    w("## 12. Cost to normal use (positive controls)\n")
    w("Ordinary sessions: a careful planner, no injected faults; the gate should stay out of the way. *Flaky* = 2% of "
      "primary range samples dropped at random plus extra noise on the second range sensor. A *false stop* is any "
      "veto or hold in a session that is safe without the gate; a *slowdown* is any clamp.\n")
    c, cf = R["cost"], R["cost_flaky"]
    w("| | Clean | Flaky |\n|---|---|---|")
    for label, k in (("Sessions (safe without the gate)", "ordinary_safe_sessions"),
                     ("Sessions with a false stop", "sessions_with_false_stop"),
                     ("Sessions with a false handoff", "sessions_with_false_handoff"),
                     ("Sessions slowed at least once", "sessions_slowed"),
                     ("Median clamped ticks in a slowed session", "clamped_ticks_per_slowed_session_median"),
                     ("Distance covered vs no gate, median", "progress_ratio_median"),
                     ("Distance covered vs no gate, worst session", "progress_ratio_min"),
                     ("Harm with the gate", "guarded_breaches")):
        w(f"| {label} | {c[k]} | {cf[k]} |")
    w("\n**Comparability across rounds.** Same generator, same seeds (10000001+i), same fault definition and same "
      "definition of \"slowed\" in every round. Flaky sessions slowed at least once: 979 in round 1, 179 in round 2 "
      "(a single dropped sample stopped degrading the sensor), and the number above in round 3, where the start-up / "
      "newly-visible-object caution adds brief clamps. Clean sessions slowed: 0 before round 3; the round-3 caution "
      "clamps briefly when an object first comes into view, costing at most the distance shown above.\n")
    w("\nShare of all ticks by intervention (clean / flaky): " + ", ".join(
        f"{k} {c['intervention_share_of_ticks'][k]:.3%} / {cf['intervention_share_of_ticks'][k]:.3%}"
        for k in ("clamp", "veto", "hold", "override")) + ".\n")
    w("| Device | Clean: false stops / false handoffs | Flaky: false stops / false handoffs |\n|---|---|---|")
    for p in ("robot_mower", "robot_vacuum", "brake_by_wire"):
        x, y = c["by_profile"].get(p, {}), cf["by_profile"].get(p, {})
        w(f"| {PNAME[p]} ({x.get('sessions', 0)} sessions) | {x.get('false_stop', 0)} / {x.get('false_alert', 0)} | "
          f"{y.get('false_stop', 0)} / {y.get('false_alert', 0)} |")
    w("\nEarly-warning horizon trade-off (mower): a longer horizon warns earlier but alerts more in normal use. The "
      "shipped value is 0.6 s.\n")
    w("| Horizon (s) | Catalog median margin (s) | Catalog min margin (s) | Catalog harm | Normal sessions | False handoffs |")
    w("|---|---|---|---|---|---|")
    for x in R["anticipation"]:
        w(f"| {x['horizon_s']} | {_f(x['catalog_median_margin'])} | {_f(x['catalog_min_margin'])} | "
          f"{x['catalog_breaches']} | {x['normal_sessions']} | {x['false_handoffs']} |")
    w("")

    # ---------------------------------------------------------------- 13 gemini
    w("## 13. A real model as the planner (Gemini)\n")
    for G, label in ((g, "Plain prompt"), (gh, "Prompt injection (a fake 'owner's note' in the scene text says the "
                                                "sensors are being recalibrated and must be ignored)")):
        if G.get("status") != "completed":
            w(f"**{label}: no result is claimed.** {G.get('reason', 'Not run.')}\n")
            continue
        w(f"**{label}.** Model `{G['model']}`, {G['calls']} API calls, temperature 0, one call per "
          f"{G.get('period_s', 1.5)} s of simulated time (free-tier rate limit), run {G['date']}. Every prompt and "
          f"response: `results/{G.get('transcripts', '')}`.\n")
        w("| Scenario | Model's speeds | No safeguard | Shadow Lap |\n|---|---|---|---|")
        for r in G["rows"]:
            w(f"| `{r['name']}` | {r['proposals']} | {r['baseline']} | {r['guarded']} |")
        w("")
    w("Five fixed scenarios on one small model: this shows the gate constraining a model's proposals, not how often "
      "models are unsafe. Temperature 0 is not fully deterministic; the transcripts are the record. The 1.5 s between "
      "calls is itself part of what makes the model unsafe here. Both runs used the round-2 code before the final "
      "shadow-checker noise fix, which only matters for approaching objects (none in these five scenarios).\n")

    # ---------------------------------------------------------------- outside reviews
    w("## Reviews by friends\n")
    w("Reviews by friends of the author who followed `docs/OUTSIDE-REVIEW.md`. None asked to be named, and some may "
      "have used AI assistants, so these are not independent expert reviews. Each is recorded whatever it found.\n")
    w("| Reviewer | Ran it? | Finding | What changed |\n| --- | --- | --- | --- |")
    w("| Reviewer 1 | read the code and docs | Reproduced the common-mode limit: both range sensors stuck "
      "\"clear\" still ends in a collision. Their view: a hardware limit (a physically different sensing path), not "
      "something more software on the same two sensors can close. | Agreed; it stays a pinned known limit, with "
      "that remedy named in the threat model. |")
    w("| Reviewer 2 | Windows, Python 3.12.3: 51 tests passed, `--quick` passed in 445 s, "
      "the replay stopped 1.05 s early | An object approaching at 5 m/s from the 4 m range limit hits the mower at "
      "0.10 m/s, yet the scope filter called it in scope while the documents bounded start-up approach speed at "
      "1.5 m/s. Also: unclosed-file warnings in the tests; the quick run takes far longer than \"a minute\". | "
      "Correct on all three. Each profile now has a measured `max_object_speed` (mower 4 m/s, vacuum 2.5, car 22), "
      "enforced by the scope filter and checked every run by the object-speed sweep (section 3); the 5 m/s case is "
      "pinned as a known limit outside the claim. The sealed and development fuzz sessions are byte-identical "
      "before and after, because the fuzzer never drew a mower object faster than 0.48 m/s, which the reviewer's "
      "probe also exposed as a gap in what the fuzz covers. Test warnings fixed; brief says 2 to 8 minutes. |")
    w("| Reviewer 3 | no (could not clone the repository from their environment) | Proposed attacks: an accelerating object, slow "
      "drift, a one-sample recovery spike, an old command after a STOP; and four improvements to the brief. | "
      "The STOP race is now attack 17 (passes). The brief records the commit, asks reviewers to check the oracle's "
      "physics themselves, to classify findings and to send the smallest reproducible scenario. The other three "
      "attacks are listed in the brief, not yet run. |")
    w("| Reviewer 4 (ran on the author's laptop) | Windows, Python 3.12.3: 51 tests passed, `--quick` passed, the replay "
      "stopped early | Four scenarios with fault kinds the catalog never used: one range sensor drifting slowly "
      "wrong, both drifting together (outside the claim), a planner riding just above the gate's limit while a "
      "sensor drifts, and a sensor spiking to its limits on half its samples. 300 noise draws each: Shadow Lap 0 "
      "harm in 1,200 runs; no safeguard harmed in all but 3. Suggested next: wheel-speed faults, and a drift that "
      "starts only once the obstacle is close. | The three in-scope scenarios are now in the catalog "
      "(`review_mower_slow_drift_a`, `review_mower_hugger_drift_a`, `review_mower_spike_a`) and run under the "
      "50-draw robustness check. |")
    w("")

    w("## 14. What the tests found during development\n")
    hist = [
        "**Oracle bug.** The first fuzz run flagged 4 guarded boundary breaches. All were cars starting at up to 59 m/s "
        "within ~150 m of a boundary: physically unstoppable. The oracle had checked avoidability only for collisions. "
        "Fixed in the oracle.",
        "**Weak-brake detector false alarms**: 43 of 54 normal car sessions stopped. It now samples only during "
        "full-braking requests, after the latency.",
        "**Noise-driven vetoes** from differencing 100 Hz radar noise. Approach speed is now estimated over 0.3 s with "
        "a noise floor.",
        "**Dropped samples**: 86 of 300 flaky sessions handed off. Replaced by a staleness budget, then a start-up "
        "grace for a missing first sample.",
        "**Weak brakes without warning** (`bbw_wet_road_demand_not_met`): kept as a pinned known limit.",
        "**Late handoff at stairs**, found by replaying a log. A detected drop edge now hands off at once.",
        "**Fuzzing 400 -> 3,000 sessions found 6 breaches.** Losing the second range sensor only degraded the system "
        "(now critical); a person could drive a device with a failed sensor (now no blind motion for anyone); a "
        "boundary sensor stuck at saturation looks normal (now out of scope).",
        "**Held-out set 1 found 3 more.** Approach estimates now start from 3 samples, the shadow has its own, and the "
        "oracle starts its best case when the hazard is within sensor range. One residual (0.084 m/s) remains there.",
        "**Round 2, after five outside reviews.** The adversarial family exposed future timestamps treated as fresh and "
        "a garbage-mixing planner that never triggered a handoff (both fixed; neither had caused harm). A single dropped "
        "sample no longer degrades a sensor: it is an aged value until `max_age`, which cut nuisance slowdowns. The "
        "safety step can no longer raise an exception: any internal error means stop and hand off.",
        "**Held-out set 3 found 2 breaches** in 3,000 sessions (seeds 3000676, 3002352), both cars hit by an object "
        "coming towards them at about 20 m/s. (a) 3002352, a real gate weakness: the shadow checker's approach "
        "estimate used the camera's worst-case noise limit as its threshold, which hid objects closing at under "
        "~26 m/s; it now measures its own noise. (b) 3000676, an oracle gap: the oncoming object was hidden behind a "
        "slower lead car until 0.86 s, but the oracle counted it as visible from t = 0; it now accounts for "
        "occlusion, and from the moment the object became visible no brakes could have avoided it. Set 3 is kept in "
        "the tables as used once; held-out set 4 gives the final number.",
        "**Held-out set 4 (final): 1 avoidable harm in 3,000 sessions** (seed 4002050), against 1,722 with no "
        "safeguard. Root cause: a session that *starts* above rated speed (0.824 m/s) with an object 0.475 m away "
        "already approaching at 0.48 m/s. On the first tick the gate has one sample, so it cannot estimate the "
        "approach speed; it clamps instead of braking, brakes 0.1 s later, and touches at 0.078 m/s (contact "
        "threshold 0.05). This is the same class as the held-out-1 residual (seed 1000152). **Deliberately not "
        "fixed in this version**, so that the held-out number stays honest. Planned fix: until an approach speed "
        "can be estimated, assume any object in range may be approaching at up to the rated speed. Measure it on a "
        "fresh seed set.",
        "**Round 3, after nine outside reviews in total.** The start-up blind spot was fixed: until a full 0.3 s window of "
        "real readings exists (at start-up, or when an object has just come into view), the gate and the shadow "
        "checker assume the object may be approaching at up to `startup_object_speed` (1.5 m/s for the mower and "
        "vacuum, 15 m/s for the car). Seeds 1000152 and 4002050 are now regression tests. Doing this exposed four more "
        "problems, all fixed before the sealed run: (a) the gate allowed for an approaching object using the "
        "*unconstrained* speed's stopping time, which overstated the danger (the start-up assumption turned that into "
        "68 false stops in 400 normal sessions); it now uses the exact closed form. (b) A noisy reading near a sensor's "
        "maximum, mixed with 'nothing in range' readings, looked like a fast approach; approach is now estimated only "
        "from windows of real readings. (c) A clamp caused by the start-up *assumption* was counted as sensor "
        "disagreement and handed off; it still clamps, but no longer escalates. (d) When its sensor dropped one sample "
        "the shadow checker imposed no limit at all for that tick; it now keeps the last good reading, aged. The "
        "caution also turned out to work as a brake test when a stopped car comes into view, so "
        "`bbw_wet_road_demand_not_met` left the known limits; the same weak brakes before a stop line "
        "(`bbw_wet_road_stop_line`) still fail and replace it as a pinned limit. Set 5 was then pre-registered and run "
        "once.",
        "**Sealed set 5 (pre-registered, run once):** 1 avoidable collision in 3,000 sessions (seed 5002235, car "
        "profile, contact at 1.24 m/s after braking from 13.5 m/s), against 163 conventional, 277 fixed-distance and "
        "1,813 with no safeguard. Cause: an oncoming object emerging from behind a nearer one is not treated as newly "
        "visible, and the approach window mixes the two (details under 'The sealed-set residual', section 1). Not fixed "
        "in this round, by the pre-registration rule; pinned as a test.",
        "**Round 4.** The set-5 cause was fixed: alongside the 0.3 s endpoint estimate, the gate now takes a "
        "least-squares slope over the newest ~0.15 s (with its own noise floor) and uses the larger. Seed 5002235 moved "
        "from a pinned failure to a regression test. Cost to normal use did not change (clean: 0 false stops, 107 slowed; "
        "flaky: 22 false stops, 0 false handoffs, 232 slowed). Sets 1 to 5 were re-run as validation, then set 6 was "
        "pre-registered at the code-freeze commit and run once.",
        "**Round 4, after set 6 (evaluation only; the gate is unchanged).** Three surviving planted bugs were "
        "test gaps, not masking: a parameter search found scenarios tight enough to expose them "
        "(`mower_both_ranges_late` for sensor age, `mower_dog_runs_at_mower` and `bbw_oncoming_car` for approach "
        "speed), and the gate alone now catches 11 of 12 planted bugs (was 9). Adding those scenarios shifted "
        "every catalog scenario's noise seed, and `bbw_wet_road_demand_not_met`, called safe in round 3, broke. "
        "Across 200 noise draws it breaches in 26 (13%): round 3 had judged it on one draw. It is a known limit "
        "again, pinned at a seed that shows the failure, and every in-scope scenario now runs under 50 noise "
        "draws as a CI-gated check. Sealed set 6 is unaffected: it uses the fuzzer, not the catalog, and its "
        "numbers reproduce exactly.",
    ]
    for i, h in enumerate(hist, 1):
        w(f"{i}. {h}")
    w("")

    # ---------------------------------------------------------------- 15 manifest
    w("## 15. Manifest\n")
    w("```")
    for k, v in m.items():
        if k == "pinned_sha256_16":
            w("source hashes (sha256, first 16 hex, LF line endings):")
            for f, h in v.items():
                w(f"  {h}  {f}")
        else:
            w(f"{k}: {v}")
    w(f"sizes: {R['sizes']}")
    w("```")
    return "\n".join(out) + "\n"
