"""Headless batch runner: every agent plays every level many times.

    python -m kahin.runner --levels ../levels --agents random,greedy,mcts50 --runs 50 --jobs 2 --out ../results/py

Writes <out>-runs.csv (one row per game) and <out>-summary.csv (one row per
level and agent). Game seeds depend only on the level id and run number, so all
agents face the same starting boards (common random numbers).
"""

import argparse
import csv
import glob
import math
import multiprocessing as mp
import os
import time

from .agents import make_agent
from .core import PLAYING, STATUS_NAMES, WON, GameState, Level
from .rng import derive, fnv1a64

RUN_FIELDS = ["level", "agent", "run", "game_seed", "won", "status", "moves_total", "moves_used",
              "moves_left", "progress", "waves", "tiles_cleared", "specials_created", "specials_triggered",
              "shuffles", "seconds"]
SUMMARY_FIELDS = ["level", "agent", "runs", "win_rate", "mean_moves_used", "mean_moves_left_on_win",
                  "mean_progress", "best5_moves_used", "best5_progress"]


def game_seed(level_id, run):
    return derive(fnv1a64(level_id), run)


def agent_seed(level_id, agent_spec, run):
    return derive(fnv1a64(level_id + "/" + agent_spec), run)


def play(level, agent_spec, run):
    gs = game_seed(level.id, run)
    st = GameState.from_level(level, gs)
    agent = make_agent(agent_spec, agent_seed(level.id, agent_spec, run))
    t0 = time.perf_counter()
    while st.status == PLAYING:
        a, b = agent.choose(st)
        st.apply_move(a, b)
    return {"level": level.id, "agent": agent_spec, "run": run, "game_seed": gs,
            "won": int(st.status == WON), "status": STATUS_NAMES[st.status], "moves_total": st.moves_total,
            "moves_used": st.moves_used, "moves_left": st.moves_left,
            "progress": round(st.progress_fraction(), 4), "waves": st.total_waves,
            "tiles_cleared": st.total_tiles_cleared, "specials_created": st.total_specials_created,
            "specials_triggered": st.total_specials_triggered, "shuffles": st.shuffles,
            "seconds": round(time.perf_counter() - t0, 3)}


def _task(args):
    path, agent_spec, run = args
    return play(Level.load(path), agent_spec, run)


def summarize(rows):
    """Aggregate per (level, agent). best5 = the best 5% of runs, ranked by
    (won, fewest moves used, most progress), as in Kristensen et al."""
    groups = {}
    for r in rows:
        groups.setdefault((r["level"], r["agent"]), []).append(r)
    out = []
    for (level, agent), rs in sorted(groups.items()):
        n = len(rs)
        wins = [r for r in rs if int(r["won"])]
        ranked = sorted(rs, key=lambda r: (-int(r["won"]), int(r["moves_used"]), -float(r["progress"])))
        k = max(1, math.ceil(0.05 * n))
        top = ranked[:k]
        out.append({
            "level": level, "agent": agent, "runs": n,
            "win_rate": round(len(wins) / n, 4),
            "mean_moves_used": round(sum(int(r["moves_used"]) for r in rs) / n, 3),
            "mean_moves_left_on_win": round(sum(int(r["moves_left"]) for r in wins) / len(wins), 3) if wins else "",
            "mean_progress": round(sum(float(r["progress"]) for r in rs) / n, 4),
            "best5_moves_used": round(sum(int(r["moves_used"]) for r in top) / k, 3),
            "best5_progress": round(sum(float(r["progress"]) for r in top) / k, 4),
        })
    return out


def write_csv(path, fields, rows):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--levels", default="../levels", help="folder of level .json files")
    ap.add_argument("--only", default="", help="comma-separated level ids to keep")
    ap.add_argument("--agents", default="random,greedy")
    ap.add_argument("--runs", type=int, default=50)
    ap.add_argument("--jobs", type=int, default=max(1, os.cpu_count() or 1))
    ap.add_argument("--out", default="../results/py")
    args = ap.parse_args(argv)

    paths = sorted(glob.glob(os.path.join(args.levels, "*.json")))
    if args.only:
        keep = set(args.only.split(","))
        paths = [p for p in paths if os.path.splitext(os.path.basename(p))[0] in keep]
    agents = [a.strip() for a in args.agents.split(",") if a.strip()]
    tasks = [(p, a, r) for a in agents for p in paths for r in range(args.runs)]
    t0 = time.perf_counter()
    if args.jobs > 1:
        with mp.get_context("fork").Pool(args.jobs) as pool:
            rows = pool.map(_task, tasks, chunksize=4)
    else:
        rows = [_task(t) for t in tasks]
    write_csv(args.out + "-runs.csv", RUN_FIELDS, rows)
    summary = summarize(rows)
    write_csv(args.out + "-summary.csv", SUMMARY_FIELDS, summary)
    print(f"{len(rows)} games in {time.perf_counter() - t0:.1f} s")
    print(f"{'level':6} {'agent':10} {'win':>6} {'prog':>6} {'best5':>6}")
    for s in summary:
        print(f"{s['level']:6} {s['agent']:10} {s['win_rate']:6.2f} {s['mean_progress']:6.2f} {s['best5_moves_used']:6.1f}")


if __name__ == "__main__":
    main()
