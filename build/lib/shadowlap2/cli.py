"""Command line.

    python -m shadowlap2 replay LOG [--profile NAME] [--format auto|generic|mowerlog|bbwlog]
                                    [--json OUT] [--all] [--layers-off a,b]
    python -m shadowlap2 verify-receipts RECEIPTS LOG [--profile NAME]
    python -m shadowlap2 profiles

Exit codes for replay: 0 = gate acted before any recorded harm (or there was none),
1 = recorded harm happened while the gate was still approving the motion,
2 = the log could not be read.
"""
from __future__ import annotations

import argparse
import json
import sys

from .adapters import ADAPTERS, detect
from .pipeline import ALL_LAYERS, Layers
from .profiles import PROFILES, get_profile
from . import receipt as rc
from .replay import load_rows, replay


def _fmt(x, unit=""):
    return "-" if x is None else f"{x:.2f}{unit}"


def _load(a):
    if a.format == "auto":
        ad = detect(a.log)
    elif a.format == "generic":
        ad = None
    else:
        ad = ADAPTERS[a.format]
    rows = ad.to_rows(a.log) if ad else load_rows(a.log)
    prof_name = a.profile or (ad.PROFILE if ad else None)
    return ad, rows, prof_name


def cmd_verify(a) -> int:
    """Re-run the pipeline over the log and check every receipt is reproduced and the chain is intact."""
    try:
        ad, rows, prof_name = _load(a)
        if prof_name is None:
            print("error: generic logs need --profile", file=sys.stderr)
            return 2
        got = rc.load(a.receipts)
    except (OSError, ValueError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    broken = rc.check_chain(got)
    w = rc.ReceiptWriter(prof_name)
    replay(rows, get_profile(prof_name), receipts=w)
    mismatch = rc.diff(w.receipts, got)
    print(f"receipts: {len(got)}  chain: {'intact' if not broken else 'BROKEN - ' + broken}  "
          f"reproduced from log: {'yes' if not mismatch else 'NO - ' + mismatch}")
    if broken or mismatch:
        print("verdict: NOT VERIFIED")
        return 1
    print("verdict: VERIFIED (every receipt recomputed from the log; chain intact)")
    return 0


def cmd_replay(a) -> int:
    try:
        if a.format == "auto":
            ad = detect(a.log)
        elif a.format == "generic":
            ad = None
        else:
            ad = ADAPTERS[a.format]
        rows = ad.to_rows(a.log) if ad else load_rows(a.log)
        prof_name = a.profile or (ad.PROFILE if ad else None)
        if prof_name is None:
            print("error: generic logs need --profile (" + ", ".join(sorted(PROFILES)) + ")", file=sys.stderr)
            return 2
        prof = get_profile(prof_name)
        layers = Layers()
        for l in filter(None, (a.layers_off or "").split(",")):
            if l not in ALL_LAYERS:
                print(f"error: unknown layer {l!r}; choose from {ALL_LAYERS}", file=sys.stderr)
                return 2
            layers = layers.without(l)
        writer = rc.ReceiptWriter(prof.name) if a.receipts else None
        rep = replay(rows, prof, layers, receipts=writer)
    except (OSError, ValueError, KeyError) as e:
        print(f"error: could not read {a.log}: {e}", file=sys.stderr)
        return 2

    print(f"Shadow Lap 2.0 replay  log={a.log}  adapter={ad.NAME if ad else 'generic'}  profile={prof.name}  "
          f"frames={rep.frames}")
    if layers != Layers():
        print(f"layers switched off: {a.layers_off}")
    print(f"{'t (s)':>8}  {'verdict':9} {'proposed':>9} {'sent':>7}  {'mode':18} reasons")
    last = None
    for d in rep.decisions:
        key = (d.verdict, d.mode)
        if a.all or key != last:
            rs = ", ".join(d.reasons[:4])
            print(f"{d.t:8.2f}  {d.verdict:9} {d.proposed:9.2f} {d.speed:7.2f}  {d.mode:18} {rs}")
        last = key
    print()
    print(f"first intervention : {_fmt(rep.first_intervention, ' s')}")
    print(f"first handoff alert: {_fmt(rep.first_alert, ' s')}")
    if rep.recorded_breach is not None:
        print(f"recorded harm      : {rep.recorded_event} at {rep.recorded_breach:.2f} s (from the log's truth column)")
        print(f"time margin        : intervention {_fmt(rep.margin_intervention, ' s')} before harm, "
              f"handoff {_fmt(rep.margin_alert, ' s')} before harm")
    print(f"verdict            : {rep.verdict}")
    if a.receipts:
        writer.write(a.receipts)
        print(f"wrote {len(writer.receipts)} safety receipts to {a.receipts} "
              f"(check: python -m shadowlap2 verify-receipts {a.receipts} {a.log}"
              f"{' --profile ' + prof.name if not ad else ''})")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"summary": rep.as_dict(), "decisions": [d.as_dict() for d in rep.decisions]}, f, indent=1)
        print(f"wrote {a.json}")
    return 1 if rep.verdict == "GATE_TOO_LATE" else 0


def cmd_profiles(_a) -> int:
    for name, p in PROFILES.items():
        print(f"{name:14} dt={p.dt}s v_max={p.v_max} decel={p.decel} latency={p.latency}s margin={p.margin}m "
              f"handoff_budget={p.handoff_budget}s channels={','.join(p.sensors)}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m shadowlap2", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("replay", help="replay a recorded log through the gate")
    r.add_argument("log")
    r.add_argument("--profile", choices=sorted(PROFILES))
    r.add_argument("--format", default="auto", choices=["auto", "generic"] + sorted(ADAPTERS))
    r.add_argument("--json", help="write every decision and the summary to this file")
    r.add_argument("--all", action="store_true", help="print every tick, not only changes")
    r.add_argument("--layers-off", help="comma-separated layers to switch off (for experiments)")
    r.add_argument("--receipts", help="write hash-chained safety receipts (JSON Lines) to this file")
    r.set_defaults(fn=cmd_replay)
    v = sub.add_parser("verify-receipts", help="recompute receipts from the log and check the hash chain")
    v.add_argument("receipts")
    v.add_argument("log")
    v.add_argument("--profile", choices=sorted(PROFILES))
    v.add_argument("--format", default="auto", choices=["auto", "generic"] + sorted(ADAPTERS))
    v.set_defaults(fn=cmd_verify)
    p = sub.add_parser("profiles", help="list device profiles")
    p.set_defaults(fn=cmd_profiles)
    a = ap.parse_args(argv)
    return a.fn(a)
