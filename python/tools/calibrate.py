"""Find move limits for target win rates.

An agent's choices do not depend on the move limit (only the level's end does),
so playing each level once with a very high limit tells us, for every run, how
many moves that run needed. The win rate at limit M is then the share of runs
that needed at most M moves.

    python tools/calibrate.py --agents greedy,random --runs 100
"""
import argparse, glob, json, os, sys
import multiprocessing as mp
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from kahin.agents import make_agent
from kahin.core import PLAYING, WON, GameState, Level
from kahin.runner import agent_seed, game_seed

HIGH = 80

def needed(args):
    path, spec, run = args
    d = json.load(open(path, encoding="utf-8")); d["moves"] = HIGH
    lv = Level.from_dict(d)
    st = GameState.from_level(lv, game_seed(lv.id, run))
    ag = make_agent(spec, agent_seed(lv.id, spec, run))
    while st.status == PLAYING:
        st.apply_move(*ag.choose(st))
    return (lv.id, spec, st.moves_used if st.status == WON else HIGH + 1)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--levels", default="../levels")
    ap.add_argument("--agents", default="greedy,random"); ap.add_argument("--runs", type=int, default=100)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    paths = sorted(glob.glob(os.path.join(a.levels, "*.json")))
    if a.only: paths = [p for p in paths if os.path.basename(p)[:-5] in a.only.split(",")]
    tasks = [(p, s, r) for p in paths for s in a.agents.split(",") for r in range(a.runs)]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        res = pool.map(needed, tasks, chunksize=8)
    by = {}
    for lid, spec, n in res: by.setdefault((lid, spec), []).append(n)
    for (lid, spec), ns in sorted(by.items()):
        ns.sort(); q = lambda f: ns[min(len(ns) - 1, int(f * len(ns)))]
        cur = json.load(open(os.path.join(a.levels, lid + ".json")))["moves"]
        wr = sum(1 for n in ns if n <= cur) / len(ns)
        print(f"{lid} {spec:8} now={cur:2d} win@now={wr:4.2f}  q10={q(.1):2d} q25={q(.25):2d} q50={q(.5):2d} q75={q(.75):2d} q90={q(.9):2d}")

if __name__ == "__main__":
    main()
