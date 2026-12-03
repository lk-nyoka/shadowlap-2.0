"""Re-run one fuzz seed or one catalog scenario and print what the gate did, tick by tick.

    python -m redteam.replay_seed 5002235
    python -m redteam.replay_seed 5002235 --from 1.2 --to 2.0
    python -m redteam.replay_seed mower_range_stuck_safe

Prints the oracle's verdict first, then one line per tick in the window: time, position, speed, the speed the
gate let through, both range readings, the verdict, the mode and the reasons. Simulation only.
"""
import argparse

from shadowlap2.oracle import judge
from shadowlap2.pipeline import Layers
from shadowlap2.sim import run

from .catalog import catalog
from .generate import fuzz_session


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("what", help="a fuzz seed (number) or a catalog scenario name")
    ap.add_argument("--from", dest="t0", type=float, default=0.0)
    ap.add_argument("--to", dest="t1", type=float, default=1e9)
    ap.add_argument("--layers-off", default="", help="comma list: health,boundary,shadow,handoff,override")
    a = ap.parse_args(argv)
    if a.what.isdigit():
        sc = fuzz_session(int(a.what), "in")
    else:
        by_name = {s.name: s for s in catalog()}
        if a.what not in by_name:
            raise SystemExit(f"unknown scenario {a.what!r}")
        sc = by_name[a.what]
    off = {x for x in a.layers_off.split(",") if x}
    layers = Layers(**{k: k not in off for k in ("health", "boundary", "shadow", "handoff", "override")})
    r = run(sc, layers, keep_readings=True, forks=False)
    print(f"{sc.name}  profile={sc.profile}  planner={sc.planner}  faults={len(sc.faults)}")
    breaches = judge(r)
    if not breaches:
        print("oracle: no harm")
    for b in breaches:
        d = b.as_dict()
        print(f"oracle: {d['kind']} at {d['t']} s, {d['speed']} m/s, {'AVOIDABLE' if d['avoidable'] else 'unavoidable'} ({d['detail']})")
    print(f"first intervention: {r.first_intervention}  alerts: {r.alerts[:3]}  end mode: {r.end_mode}")
    tr = r.trace
    for i, t in enumerate(tr.t):
        if a.t0 <= t <= a.t1:
            rd = tr.readings[i]
            ra, rb = rd.get("range_a"), rd.get("range_b")
            print(f"{t:6.2f} x={tr.x[i]:7.2f} v={tr.v[i]:6.2f} out={tr.out[i]:6.2f} "
                  f"a={ra.value if ra else '-'!s:>7} b={rb.value if rb else '-'!s:>7} "
                  f"{tr.verdict[i]:8} {tr.mode[i]:18} {','.join(tr.reasons[i])}")


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:      # output piped into head
        pass
