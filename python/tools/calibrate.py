"""Find move limits for target win rates.

An agent's choices do not depend on the move limit (only the level's end does),
so playing each level once with a very high limit tells us, for every run, how
many moves that run needed. The win rate at limit M is then the share of runs
that needed at most M moves.

    python tools/calibrate.py --agents greedy,random --runs 100
"""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from kahin.agents import make_agent
from kahin.core import PLAYING, WON, GameState
from kahin.runner import LEVELS, agent_seed, game_seed, load_levels, run_all

HIGH = 80

def needed(args):
    lv, spec, run = args
    st = GameState.from_level(lv, game_seed(lv.id, run))
    st.moves_total = st.moves_left = HIGH
    ag = make_agent(spec, agent_seed(lv.id, spec, run))
    while st.status == PLAYING:
        st.apply_move(*ag.choose(st))
    return (lv.id, spec, st.moves_used if st.status == WON else HIGH + 1)

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--levels", default=LEVELS)
    ap.add_argument("--agents", default="greedy,random"); ap.add_argument("--runs", type=int, default=100)
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    try: levels = load_levels(a.levels, a.only)
    except ValueError as e: ap.error(str(e))
    limit = {lv.id: lv.moves for lv in levels}
    tasks = [(lv, s, r) for lv in levels for s in a.agents.split(",") for r in range(a.runs)]
    res = run_all(needed, tasks, os.cpu_count() or 1, chunksize=8)
    by = {}
    for lid, spec, n in res: by.setdefault((lid, spec), []).append(n)
    for (lid, spec), ns in sorted(by.items()):
        ns.sort(); q = lambda f: ns[min(len(ns) - 1, int(f * len(ns)))]
        cur = limit[lid]
        wr = sum(1 for n in ns if n <= cur) / len(ns)
        print(f"{lid} {spec:8} now={cur:2d} win@now={wr:4.2f}  q10={q(.1):2d} q25={q(.25):2d} q50={q(.5):2d} q75={q(.75):2d} q90={q(.9):2d}")

if __name__ == "__main__":
    main()
