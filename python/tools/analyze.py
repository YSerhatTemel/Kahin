"""Level difficulty analysis (research question AS1).

    python tools/analyze.py --summary ../results/py-summary-all.csv
    python tools/analyze.py --summary ../results/my-summary.csv --plot ../results/my-difficulty.png
    python tools/analyze.py --summary ../results/py-summary-all.csv --human ../data/human.csv

Without --human: ranks levels by agent win rate and shows how well the agents
agree with each other (Spearman correlation across levels).

With --human (CSV with columns level, attempts, passes; see docs/TELEMETRY.md):
correlates every agent metric (win rate, progress, moves of the best 5% of games)
with the human pass rate and predicts the pass rate with leave-one-level-out
cross-validation, as planned in the proposal (target Spearman rho >= 0.6).

Every rho comes with its 95% range, because 30 levels are a small sample.
"""

import argparse
import csv
import glob
import json
import math
import os

import numpy as np
from scipy.stats import spearmanr

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEVELS = os.path.join(HERE, "..", "..", "levels")
EPS = 0.02  # keeps logit finite for 0% and 100% rates
METRICS = {"win": "win rate", "progress": "progress", "best5": "best 5%"}  # of one agent on one level


def logit(p):
    p = min(max(p, EPS), 1 - EPS)
    return math.log(p / (1 - p))


def inv_logit(z):
    return 1 / (1 + math.exp(-z))


def rho_range(rho, n):
    """95% interval of Spearman's rho over n levels: Fisher z with the standard error of Bonett
    and Wright (2000)."""
    if n < 4 or math.isnan(rho):
        return float("nan"), float("nan")
    z = math.atanh(max(-1 + 1e-9, min(1 - 1e-9, rho)))
    half = 1.96 * math.sqrt((1 + rho * rho / 2) / (n - 3))
    return math.tanh(z - half), math.tanh(z + half)


def spearman(x, y):
    """Spearman's rho, or nan when one side is the same on every level."""
    return float(spearmanr(x, y).statistic) if len(set(x)) > 1 and len(set(y)) > 1 else float("nan")


def load_summary(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    levels = sorted({r["level"] for r in rows})
    agents = sorted({r["agent"] for r in rows}, key=agent_order)
    table = {(r["level"], r["agent"]): r for r in rows}
    return levels, agents, table


def agent_order(name):
    if name == "random":
        return (0, 0)
    if name == "greedy":
        return (1, 0)
    if name.startswith("mcts"):
        digits = "".join(ch for ch in name[4:] if ch.isdigit()) or "0"
        return (2, int(digits))
    return (3, 0)


def load_levels(folder):
    out = {}
    for p in glob.glob(os.path.join(folder, "*.json")):
        d = json.load(open(p, encoding="utf-8"))
        grid = "".join(d["grid"])
        out[d["id"]] = {"moves": d["moves"], "colors": d["colors"],
                        "obstacles": sum(grid.count(c) for c in "BSID"), "name": d.get("name", d["id"])}
    return out


def load_human(path):
    """level, attempts, passes -> pass rate per level."""
    out = {}
    for r in csv.DictReader(open(path, encoding="utf-8")):
        attempts = int(r["attempts"])
        if attempts > 0:
            out[r["level"]] = (int(r["passes"]) / attempts, attempts)
    return out


def features(level, agents, table, level_info):
    """Agent metrics for one level, plus simple level properties."""
    f = {}
    moves = level_info[level]["moves"] if level in level_info else None
    for a in agents:
        r = table.get((level, a))
        if r is None:
            continue
        f[a + ":win"] = float(r["win_rate"])
        f[a + ":progress"] = float(r["mean_progress"])
        if moves:
            f[a + ":best5"] = float(r["best5_moves_used"]) / moves
    if level in level_info:
        f["level:moves"] = level_info[level]["moves"]
        f["level:colors"] = level_info[level]["colors"]
        f["level:obstacles"] = level_info[level]["obstacles"]
    return f


def loo_single(xs, ys):
    """Leave-one-out linear fit of logit(human pass rate) on one predictor."""
    preds = []
    n = len(xs)
    for i in range(n):
        tx = [xs[j] for j in range(n) if j != i]
        ty = [logit(ys[j]) for j in range(n) if j != i]
        if len(set(tx)) < 2:  # nothing to learn from: predict the average level
            slope, icept = 0.0, float(np.mean(ty))
        else:
            slope, icept = np.polyfit(tx, ty, 1)
        preds.append(inv_logit(slope * xs[i] + icept))
    return preds


def mean_error(preds, ys):
    return float(np.mean(np.abs(np.array(preds) - np.array(ys))))


def loo_ridge(X, y, alpha=1.0):
    """Leave-one-out ridge regression on standardized features, target logit(pass rate)."""
    X = np.asarray(X, dtype=float)
    t = np.array([logit(v) for v in y])
    preds = []
    for i in range(len(t)):
        m = np.ones(len(t), dtype=bool)
        m[i] = False
        mu, sd = X[m].mean(axis=0), X[m].std(axis=0)
        sd[sd == 0] = 1
        A = (X[m] - mu) / sd
        A1 = np.hstack([A, np.ones((A.shape[0], 1))])
        reg = alpha * np.eye(A1.shape[1])
        reg[-1, -1] = 0  # do not shrink the intercept
        w = np.linalg.solve(A1.T @ A1 + reg, A1.T @ t[m])
        xi = np.append((X[i] - mu) / sd, 1.0)
        preds.append(inv_logit(float(xi @ w)))
    return preds


def report_agents(levels, agents, table):
    print("Win rate by level (sorted from easiest to hardest for the strongest agent):")
    strongest = agents[-1]
    order = sorted(levels, key=lambda lv: -float(table[(lv, strongest)]["win_rate"]))
    print("level   " + "".join(f"{a:>10}" for a in agents))
    for lv in order:
        print(f"{lv:7} " + "".join(f"{float(table[(lv, a)]['win_rate']):10.2f}" for a in agents))
    print()
    print("Agreement between agents (Spearman rho of win rates across levels):")
    print(" " * 10 + "".join(f"{a:>10}" for a in agents))
    last = {}
    for a in agents:
        row = []
        for b in agents:
            row.append(spearman([float(table[(lv, a)]["win_rate"]) for lv in levels],
                                [float(table[(lv, b)]["win_rate"]) for lv in levels]))
        print(f"{a:10}" + "".join(f"{r:10.2f}" for r in row))
        last[a] = row[-1]
    if len(agents) > 1:
        print(f"95% range of rho with {strongest} ({len(levels)} levels): "
              + ", ".join("{} {:.2f} to {:.2f}".format(a, *rho_range(last[a], len(levels))) for a in agents[:-1]))
    return order


def report_human(levels, agents, table, level_info, human):
    common = [lv for lv in levels if lv in human]
    if len(common) < 4:
        print(f"Only {len(common)} levels have human data; at least 4 are needed.")
        return None
    y = [human[lv][0] for lv in common]
    print(f"\nHuman data: {len(common)} levels, {sum(human[lv][1] for lv in common)} attempts")
    print("Spearman rho between each agent metric and the human pass rate, and the prediction of")
    print("each level from all the others (leave-one-out):")
    print(f"  {'agent':10} {'metric':9} {'rho':>6}  {'95% range':>14}   {'predicted: rho':>14} {'MAE':>6}")
    feats = [features(lv, agents, table, level_info) for lv in common]
    results = {}
    for a in agents:
        for key, label in METRICS.items():
            if any(f"{a}:{key}" not in f for f in feats):
                continue  # best 5% needs the move limit from the level file
            x = [f[f"{a}:{key}"] for f in feats]
            preds = loo_single(x if key == "best5" else [logit(v) for v in x], y)
            rho, loo_rho, mae = spearman(x, y), spearman(preds, y), mean_error(preds, y)
            results[a if key == "win" else f"{a}:{key}"] = (rho, loo_rho, mae)
            low, high = rho_range(rho, len(common))
            print(f"  {a:10} {label:9} {rho:6.2f}  {low:5.2f} to {high:5.2f}   {loo_rho:14.2f} {mae:6.3f}")
    names = sorted(feats[0])
    preds = loo_ridge([[f.get(k, 0.0) for k in names] for f in feats], y)
    rho, mae = spearman(preds, y), mean_error(preds, y)
    low, high = rho_range(rho, len(common))
    print(f"  all {len(names)} features together (ridge): predicted rho={rho:.2f} ({low:.2f} to {high:.2f})"
          f"  MAE={mae:.3f}")
    target = "met" if rho >= 0.6 else "not met"
    print(f"Proposal target (rho >= 0.6): {target}")
    results["ridge"] = (None, rho, mae)
    return results


def plot(levels, agents, table, order, human, path, level_info):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = {"random": "#9aa0a6", "greedy": "#1a73e8"}
    mcts_colors = ["#e37400", "#c5221f", "#7b1fa2"]
    fig, ax = plt.subplots(figsize=(10 if len(order) <= 14 else 11, 4.8), dpi=150)
    xs = np.arange(len(order))
    k = 0
    for a in agents:
        c = colors.get(a)
        if c is None:
            c = mcts_colors[k % len(mcts_colors)]
            k += 1
        ys = [float(table[(lv, a)]["win_rate"]) for lv in order]
        ax.plot(xs, ys, marker="o", lw=1.6, ms=5, color=c, label=a)
    if human:
        hx = [i for i, lv in enumerate(order) if lv in human]
        hy = [human[order[i]][0] for i in hx]
        ax.plot(hx, hy, marker="s", lw=0, ms=7, color="#111", label="players")
    if len(order) <= 14:
        labels = [f"{lv}\n{level_info[lv]['name']}" if lv in level_info else lv for lv in order]
        ax.set_xticks(xs, labels, fontsize=7)
    else:  # names no longer fit: ids only, turned (docs/LEVELS.md has the names)
        ax.set_xticks(xs, list(order), fontsize=7, rotation=90)
    ax.set_ylim(-0.03, 1.03)
    ax.set_ylabel("win rate")
    fig.suptitle("Kâhin sample levels: win rate of each playtesting agent", fontsize=11, x=0.01, y=0.985,
                 ha="left")
    ax.grid(axis="y", alpha=0.3)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.legend(frameon=False, fontsize=8, ncol=len(agents) + (1 if human else 0), loc="upper right",
               bbox_to_anchor=(0.99, 0.995))
    fig.savefig(path)
    print(f"\nplot written to {path}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--summary", required=True)
    ap.add_argument("--levels", default=DEFAULT_LEVELS)
    ap.add_argument("--human", default="")
    ap.add_argument("--plot", default="")
    args = ap.parse_args(argv)
    levels, agents, table = load_summary(args.summary)
    level_info = load_levels(args.levels)
    order = report_agents(levels, agents, table)
    human = load_human(args.human) if args.human else {}
    if human:
        report_human(levels, agents, table, level_info, human)
    if args.plot:
        plot(levels, agents, table, order, human, args.plot, level_info)


if __name__ == "__main__":
    main()
