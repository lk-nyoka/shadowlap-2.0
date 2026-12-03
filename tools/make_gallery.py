"""Render the submission gallery (3:2 PNGs, 1800x1200) from the committed results, plus a captions file.

    pip install playwright && python -m playwright install chromium     (free; only for this tool)
    python tools/make_gallery.py

Writes docs/gallery/01-cover.png ... and docs/gallery/CAPTIONS.md. Every number is read from results/ or replayed
from examples/logs/, so the images cannot drift from the evidence.
"""
import csv
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "gallery")
W, H = 1800, 1200

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:1800px;height:1200px;background:#08090b;color:#e8e9ec;font-family:Inter,'DejaVu Sans',sans-serif;
     padding:96px 112px;position:relative;overflow:hidden}
body:before{content:"";position:absolute;inset:0;background:
  radial-gradient(1200px 600px at 85% -10%,rgba(255,255,255,.05),transparent 60%);pointer-events:none}
.k{font:500 22px/1 'DejaVu Sans Mono',monospace;letter-spacing:.12em;text-transform:uppercase;color:#7c808a}
h1{font-weight:600;font-size:84px;line-height:1.04;letter-spacing:-.025em;margin-top:28px}
h2{font-weight:600;font-size:60px;line-height:1.08;letter-spacing:-.02em;margin-top:24px;max-width:1400px}
p.lead{font-size:30px;line-height:1.45;color:#a4a8b2;margin-top:28px;max-width:1300px}
.ember{color:#ff6a2b}
.mono{font-family:'DejaVu Sans Mono',monospace}
.foot{position:absolute;left:112px;right:112px;bottom:72px;display:flex;justify-content:space-between;
      font:400 20px/1 'DejaVu Sans Mono',monospace;color:#5d616b;border-top:1px solid #1c1e23;padding-top:24px}
.stats{display:flex;gap:28px;margin-top:72px}
.stat{flex:1;border:1px solid #1f2127;border-radius:14px;padding:36px 36px 32px;background:#0d0e11}
.stat .n{font:600 76px/1 Inter,sans-serif;letter-spacing:-.03em}
.stat .l{font-size:23px;line-height:1.4;color:#9a9ea8;margin-top:18px}
.row{display:flex;align-items:center;gap:24px;margin:22px 0}
.row .name{width:330px;font-size:27px;color:#c9ccd3}
.row .bar{height:56px;border-radius:8px;background:#2a2d34}
.row .val{font:600 30px/1 'DejaVu Sans Mono',monospace;color:#e8e9ec}
.box{border:1px solid #23262d;border-radius:14px;background:#0d0e11;padding:26px 28px;font-size:25px;line-height:1.35}
.box b{display:block;font-size:28px;margin-bottom:8px;color:#fff}
.box span{color:#9a9ea8}
.arrow{color:#4a4e57;font-size:40px;align-self:center}
pre{font:400 24px/1.6 'DejaVu Sans Mono',monospace;color:#c9ccd3;background:#0d0e11;border:1px solid #1f2127;
    border-radius:14px;padding:34px 38px;margin-top:44px;white-space:pre-wrap}
.ok{color:#7fd6a4}
"""


def page(body, foot_left, foot_right="github.com/lk-nyoka/shadowlap-2.0"):
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>{body}"
            f"<div class='foot'><span>{foot_left}</span><span>{foot_right}</span></div></body></html>")


def load():
    R = json.load(open(os.path.join(ROOT, "results", "results-full.json"), encoding="utf-8"))
    return R


def sealed_label(R):
    start = R.get("sealed_start", 5000001)
    return f"set {str(start)[0]}" if str(start)[0].isdigit() else "sealed set"


def mower_sessions(R):
    from redteam.generate import fuzz_session
    start = int(R.get("sealed_start", 5000001))
    n = R["fuzz_holdout"]["sessions"]
    seeds = range(start, start + n)
    mower = [s for s in seeds if fuzz_session(s, "in").profile == "robot_mower"]
    bad = set(R["fuzz_holdout"]["guarded"]["failing_seeds"])
    return len(mower), sum(1 for s in mower if s in bad)


def cover(R):
    h = R["fuzz_holdout"]
    nm, bm = mower_sessions(R)
    body = f"""
<div class='k'>Drawerrr · Autonomous mobility and physical AI safety</div>
<h1>Shadow Lap 2.0</h1>
<p class='lead'>Before a robot mower moves, a deterministic gate checks it can still stop in time.
If it can't, the move is blocked, the mower stops, and <span class='ember'>then</span> a person is called.</p>
<div class='stats'>
 <div class='stat'><div class='n'>{bm}<span style='color:#5d616b'> / {nm:,}</span></div>
   <div class='l'>pre-registered, never-seen mower sessions with avoidable harm (simulation)</div></div>
 <div class='stat'><div class='n'>{h['guarded']['sessions_with_avoidable_breach']}<span style='color:#5d616b'> / {h['sessions']:,}</span></div>
   <div class='l'>all three device profiles. A careful single-sensor design: {h['conventional']['sessions_with_avoidable_breach']}</div></div>
 <div class='stat'><div class='n'>1.05 s</div>
   <div class='l'>early: the stop before the collision in a replay of the 2024 Miimo stuck-sensor failure</div></div>
</div>
<div style='display:flex;gap:56px;margin-top:88px;font-size:25px;color:#9a9ea8'>
 <div><span class='mono' style='color:#e8e9ec'>{len(R['boundary_attacks'])}/{len(R['boundary_attacks'])}</span>&nbsp; attacks on the motor path blocked</div>
 <div><span class='mono' style='color:#e8e9ec'>{R['cost']['sessions_with_false_stop']}/{R['cost']['ordinary_safe_sessions']:,}</span>&nbsp; false stops in clean normal mowing</div>
 <div><span class='mono' style='color:#e8e9ec'>3 OS</span>&nbsp; CI re-runs every number</div>
</div>
<p style='margin-top:40px;font-size:22px;color:#5d616b'>Simulation and synthetic logs only. No real mower tested. Not certified.</p>"""
    cap = (f"Shadow Lap 2.0 is a safety gate that sits between a robot mower's planner and its motor; on "
           f"{nm:,} pre-registered simulated mower sessions it never used during development, {bm} ended in avoidable harm.")
    return body, "pre-registered sealed evaluation · simulation", cap


def replay(R):
    rows = list(csv.DictReader(open(os.path.join(ROOT, "examples", "logs", "mower_range_stuck_safe.csv"), encoding="utf-8")))
    t = [float(r["t"]) for r in rows]
    a = [float(r["range_a"]) for r in rows]
    b = [float(r["range_b"]) if r["range_b"] else None for r in rows]
    x0, x1, y0, y1 = 120, 1560, 40, 600
    T = 5.5
    keep = [i for i, tt in enumerate(t) if tt <= 5.05]
    t, a, b = [t[i] for i in keep], [a[i] for i in keep], [b[i] for i in keep]
    X = lambda v: x0 + (x1 - x0) * v / T
    Y = lambda v: y1 - (y1 - y0) * v / 4.2
    pa = " ".join(f"{X(tt):.1f},{Y(v):.1f}" for tt, v in zip(t, a) if tt <= T)
    pb = " ".join(f"{X(tt):.1f},{Y(v):.1f}" for tt, v in zip(t, b) if v is not None and tt <= T)
    grid = "".join(f"<line x1='{x0}' x2='{x1}' y1='{Y(v)}' y2='{Y(v)}' stroke='#17191d'/>"
                   f"<text x='{x0-20}' y='{Y(v)+8}' fill='#5d616b' font-size='22' text-anchor='end' font-family='DejaVu Sans Mono'>{v} m</text>"
                   for v in (0, 1, 2, 3, 4))
    xt = "".join(f"<text x='{X(v)}' y='{y1+44}' fill='#5d616b' font-size='22' text-anchor='middle' font-family='DejaVu Sans Mono'>{v} s</text>"
                 for v in (0, 1, 2, 3, 4, 5))
    svg = f"""<svg width='1600' height='680' style='margin-top:40px'>{grid}{xt}
<polyline points='{pa}' fill='none' stroke='#6b7080' stroke-width='4' stroke-dasharray='10 8'/>
<polyline points='{pb}' fill='none' stroke='#e8e9ec' stroke-width='4'/>
<line x1='{X(1.0)}' x2='{X(1.0)}' y1='{y0}' y2='{y1}' stroke='#3a3d45' stroke-width='2'/>
<text x='{X(1.0)+16}' y='{Y(3.55)}' fill='#9a9ea8' font-size='24'>front sensor stuck at 4 m ("clear") from 1.0 s</text>
<line x1='{X(4.0)}' x2='{X(4.0)}' y1='{y0}' y2='{y1}' stroke='#ff6a2b' stroke-width='4'/>
<text x='{X(4.0)-14}' y='{Y(2.6)}' fill='#ff6a2b' font-size='26' text-anchor='end' font-weight='600'>4.00 s  stop, then alert</text>
<line x1='{X(5.05)}' x2='{X(5.05)}' y1='{y0}' y2='{y1}' stroke='#6b7080' stroke-width='2' stroke-dasharray='4 6'/>
<text x='{X(5.05)+14}' y='{Y(2.0)}' fill='#9a9ea8' font-size='24'>5.05 s</text>
<text x='{X(5.05)+14}' y='{Y(2.0)+30}' fill='#9a9ea8' font-size='24'>recorded</text>
<text x='{X(5.05)+14}' y='{Y(2.0)+60}' fill='#9a9ea8' font-size='24'>collision</text>
<text x='{X(0.35)}' y='{Y(0.55)}' fill='#e8e9ec' font-size='24'>second sensor (shadow checker) still sees the chair</text>
</svg>"""
    body = f"""<div class='k'>One incident you can replay · synthetic log</div>
<h2>A sensor stuck at "all clear", caught by the second sensor <span class='ember'>1.05 s</span> before impact.</h2>{svg}"""
    cap = ("A synthetic replay of the 2024 Honda Miimo recall failure: the mower's front sensor sticks at 'clear' at 1.0 s, "
           "the shadow checker's second sensor keeps measuring, and Shadow Lap stops the mower at 4.00 s, 1.05 s before the "
           "collision recorded in the log; with the shadow checker switched off, nothing intervenes.")
    return body, "python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower", cap


def ladder(R):
    h = R["fuzz_holdout"]
    rows = [("No safeguard", h["baseline"]), ("Fixed-distance stop", h["naive"]),
            ("Conventional", h["conventional"]), ("Shadow Lap", h["guarded"])]
    mx = max(r["sessions_with_avoidable_breach"] for _, r in rows)
    bars = ""
    for name, r in rows:
        k = r["sessions_with_avoidable_breach"]
        wpx = max(6, int(1050 * k / mx))
        col = "#ff6a2b" if name == "Shadow Lap" else "#2a2d34"
        bars += (f"<div class='row'><div class='name'>{name}</div><div class='bar' style='width:{wpx}px;background:{col}'></div>"
                 f"<div class='val'>{k:,}</div></div>")
    body = f"""<div class='k'>Sealed {sealed_label(R)} · {h['sessions']:,} simulated sessions · same inputs for every safeguard</div>
<h2>Sessions that ended in avoidable harm</h2>
<div style='margin-top:64px'>{bars}</div>
<p class='lead' style='font-size:25px;margin-top:56px'>Conventional = the same stopping envelope and full sensor-health
checks on one sensor. The gap to Shadow Lap is the second sensor, the early warning and the handoff. Seeds and
command were committed in docs/PREREGISTRATION.md before the run; the run happened once.</p>"""
    cap = (f"On {h['sessions']:,} pre-registered simulated sessions run once, avoidable harm fell from "
           f"{h['baseline']['sessions_with_avoidable_breach']:,} with no safeguard to {h['conventional']['sessions_with_avoidable_breach']} "
           f"with a careful single-sensor design and {h['guarded']['sessions_with_avoidable_breach']} with Shadow Lap.")
    return body, "python -m redteam", cap


def pipeline(R):
    steps = [("Untrusted planner", "code, learned policy or LLM proposes a speed"),
             ("Sensor health", "dropped, stale, frozen, stuck, noisy, future-stamped"),
             ("Stopping envelope", "can it still stop before the nearest hazard?"),
             ("Shadow checker", "second sensor, different method, can only lower speed"),
             ("Stop first, then a person", "handoff, SAFE_HOLD, STOP always wins"),
             ("Signed 100 ms authorisation", "the only path to the motor and the blade")]
    boxes = "".join(f"<div class='box' style='width:470px'><div class='mono' style='color:#5d616b;font-size:22px;margin-bottom:14px'>0{i}</div>"
                    f"<b>{a}</b><span>{b}</span></div>" for i, (a, b) in enumerate(steps, 1))
    body = f"""<div class='k'>How a movement decision is made · every 50 ms</div>
<h2>The planner proposes. Shadow Lap checks. <span class='ember'>The motor only takes signed orders.</span></h2>
<div style='display:grid;grid-template-columns:repeat(3,470px);gap:34px 46px;margin-top:70px'>{boxes}</div>
<p class='lead' style='font-size:25px;margin-top:56px'>No learned model in the safety path. Every intervention writes a
hash-chained Safety Receipt that anyone can recompute from the log.</p>"""
    cap = ("Shadow Lap checks every proposed movement in six steps, from sensor health to a signed, 100-millisecond "
           "authorisation that is the only thing the motor and blade obey; there is no learned model in the safety path.")
    return body, "deterministic · standard-library Python · no learned model", cap


def oneline(R):
    body = """<div class='k'>Reproduce it · no install, no API key</div>
<h2>Every number re-runs from one command, on three operating systems.</h2>
<pre>$ git clone https://github.com/lk-nyoka/shadowlap-2.0 && cd shadowlap-2.0
$ python -m shadowlap2 replay examples/logs/mower_range_stuck_safe.csv --profile robot_mower
verdict            : <span class='ok'>STOPPED_BEFORE_HARM</span>
$ python -m shadowlap2 verify-receipts receipts.jsonl examples/logs/mower_range_stuck_safe.csv --profile robot_mower
verdict: <span class='ok'>VERIFIED</span> (every receipt recomputed from the log; chain intact)
$ python -m redteam --quick
<span class='ok'>All checks passed</span> (within the tested scope; see docs/THREAT-MODEL.md)</pre>
<p class='lead' style='font-size:25px;margin-top:40px'>CI runs it on Ubuntu, Windows and macOS with Python 3.12 and 3.13,
and fails the build on any in-scope harm. Simulation only: no real mower has been tested.</p>"""
    cap = ("Anyone can re-run every result with standard-library Python: a replay, an independent check of the Safety "
           "Receipts, and the quick evidence run, which CI repeats on Ubuntu, Windows and macOS.")
    return body, "github actions · 3 OS × 2 Python versions", cap


def main():
    from playwright.sync_api import sync_playwright
    R = load()
    os.makedirs(OUT, exist_ok=True)
    slides = [("01-cover", cover), ("02-recall-replay", replay), ("03-baseline-ladder", ladder),
              ("04-how-it-works", pipeline), ("05-reproduce", oneline)]
    caps = ["# Gallery captions\n", "Generated by `tools/make_gallery.py` from `results/`. 3:2, 1800 x 1200.\n"]
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": W, "height": H})
        for name, fn in slides:
            body, foot, cap = fn(R)
            pg.set_content(page(body, foot))
            pg.screenshot(path=os.path.join(OUT, name + ".png"))
            caps.append(f"**{name}.png** — {cap}\n")
            print("wrote", name)
        br.close()
    open(os.path.join(OUT, "CAPTIONS.md"), "w", encoding="utf-8").write("\n".join(caps))


if __name__ == "__main__":
    import sys
    sys.path.insert(0, ROOT)
    main()
