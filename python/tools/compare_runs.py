"""Check that the C# runner and the Python runner agree.

    python tools/compare_runs.py ../results/py-runs.csv ../results/cs-runs.csv

RandomAgent and GreedyAgent are deterministic in both languages, so their rows
must match exactly (except the timing column). MCTS uses floating point and is
only compared by average.
"""

import csv
import sys

EXACT = ["game_seed", "won", "status", "moves_used", "moves_left", "waves", "tiles_cleared",
         "specials_created", "specials_triggered", "shuffles"]


def load(path):
    return {(r["level"], r["agent"], r["run"]): r for r in csv.DictReader(open(path, encoding="utf-8"))}


def main(a_path, b_path):
    a, b = load(a_path), load(b_path)
    common = sorted(set(a) & set(b))
    if not common:
        print("no rows in common (same levels, agents and run numbers are needed)")
        return 1
    bad = 0
    checked = 0
    for key in common:
        level, agent, run = key
        if agent not in ("random", "greedy"):
            continue
        checked += 1
        ra, rb = a[key], b[key]
        diffs = [c for c in EXACT if ra[c] != rb[c]]
        if abs(float(ra["progress"]) - float(rb["progress"])) > 1e-4:
            diffs.append("progress")
        if diffs:
            bad += 1
            if bad <= 10:
                print(f"MISMATCH {level} {agent} run {run}: " + ", ".join(f"{c} {ra[c]} vs {rb[c]}" for c in diffs))
    print(f"exact comparison (random, greedy): {checked - bad} of {checked} games identical")
    agents = sorted({k[1] for k in common if k[1] not in ("random", "greedy")})
    for agent in agents:
        keys = [k for k in common if k[1] == agent]
        wa = sum(int(a[k]["won"]) for k in keys) / len(keys)
        wb = sum(int(b[k]["won"]) for k in keys) / len(keys)
        print(f"{agent}: win rate {wa:.3f} vs {wb:.3f} over {len(keys)} games (not expected to be identical)")
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
