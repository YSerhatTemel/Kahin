"""Generate the golden files that the C# tests replay.

    python tools/make_golden.py            # writes ../golden/*.json

scenarios.json  one move on a hand-made or random board (all specials, combos, obstacles)
replays.json    whole games on every sample level, moves chosen by a seeded random agent
agents.json     RandomAgent and GreedyAgent games: the moves they choose must match exactly
"""

import glob
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kahin.agents import make_agent  # noqa: E402
from kahin.core import (BOX, COLOR_BOMB, EMPTY, NONE, PLAYING, STONE, TILE, VOID, GameState,  # noqa: E402
                        GoalSpec, Level)
from kahin.rng import Rng  # noqa: E402
from kahin.runner import agent_seed, game_seed  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "golden")


def snap(*rows):
    return "/".join(",".join(t if len(t) == 3 else t + "0" for t in r.split()) for r in rows)


HAND = [
    ("match3_win", 4, [GoalSpec("color", 1, 3)],
     snap("S2 S2 S2 S2", "0- 1- 2- 3-", "2- 3- 0- 1-", "3- 0- 1- 2-", "1- 1- 0- 1-"), (18, 19)),
    ("four_makes_rocket", 4, None,
     snap("S2 S2 S2 S2 S2", "0- 1- 2- 3- 0-", "2- 3- 0- 2- 1-", "3- 2- 1- 0- 2-", "1- 1- 0- 1- 3-"), (17, 22)),
    ("l_shape_makes_bomb", 4, None,
     snap("S2 S2 S2 S2 S2", "0- 2- 3- 0- 2-", "2- 3- 1- 2- 0-", "3- 0- 1- 3- 2-", "1- 1- 0- 1- 3-"), (22, 23)),
    ("five_makes_color_bomb", 4, None,
     snap("S2 S2 S2 S2 S2", "0- 1- 3- 0- 1-", "1- 3- 0- 1- 3-", "3- 0- 2- 3- 0-", "2- 2- 0- 2- 2-"), (17, 22)),
    ("color_bomb_plus_tile", 4, None,
     snap("S2 S2 S2 S2 S2", ".. .. 3- .. ..", "0- 1- 0- 0- 1-", "1- 3- 0- 1- 3-", "3- 0- ** 3- 0-"), (17, 22)),
    ("box_and_ice", 4, [GoalSpec("box"), GoalSpec("ice")],
     snap("S2 S2 S2 S2", "0- 1- 2- 3-", "1- 2- 3- 0-", "2- B1 1- 2-", "0-1 0-1 3- 0-"), (18, 19)),
    ("rocket_plus_rocket", 4, None,
     snap("S2 S2 S2 S2", "0- 1- 2- 3-", "1- 2- 3- 0-", "2- 3h 0v 1-", "3- 0- 1- 2-"), (13, 14)),
    ("bomb_plus_bomb", 4, None,
     snap("S2 S2 S2 S2 S2 S2", "0- 1- 2- 3- 0- 1-", "1- 2- 3- 0- 1- 2-", "2- 3- 0b 0b 2- 3-",
          "3- 0- 1- 2- 3- 0-", "0- 1- 2- 3- 0- 1-", "1- 2- 3- 0- 1v 3-"), (20, 21)),
    ("rocket_chain", 4, None,
     snap("S2 S2 S2 S2 S2", "0- 1- 2- 3- 0-", "1- 2- 3- 0- 1-", "2- 3- 0h 1v 2-", "3- 0- 1- 2- 3-",
          "0- 1- 2- 3- 0-"), (16, 17)),
    ("refill_open_top", 4, None,
     snap("0- 1- 2- 3-", "2- 3- 0- 1-", "3- 0- 1- 2-", "1- 1- 0- 1-"), (14, 15)),
]


def record(st, res):
    return {"board": st.snapshot(), "result": res.to_list(), "counters": st.counters()}


def hand_scenarios():
    out = []
    for name, colors, goals, board, (a, b) in HAND:
        goals = goals or [GoalSpec("color", 0, 99)]
        st = GameState.from_snapshot(board, colors, 1, 10, goals)
        before = st.snapshot()
        res = st.apply_move(a, b)
        out.append({"name": name, "colors": colors, "seed": 1, "movesLeft": 10,
                    "goals": [g.to_dict() for g in goals], "board": before, "move": [a, b],
                    "expect": record(st, res)})
    return out


def random_board(rnd):
    w, h = rnd.randint(5, 8), rnd.randint(5, 8)
    colors = rnd.randint(4, 6)
    rows = []
    for y in range(h):
        row = []
        for x in range(w):
            r = rnd.random()
            if r < 0.05:
                row.append("##0")
            elif r < 0.10:
                row.append("B10")
            elif r < 0.14:
                row.append("S%d0" % rnd.randint(1, 2))
            else:
                ice = rnd.choice("0001112")
                s = rnd.random()
                if s < 0.05:
                    row.append("**" + ice)
                elif s < 0.15:
                    row.append("?" + rnd.choice("hvb") + ice)
                else:
                    row.append("?-" + ice)
        rows.append(row)
    # color tiles so that no line of three exists at the start (like the generator)
    color = [[-1] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            t = rows[y][x]
            if t[0] != "?":
                continue
            while True:
                c = rnd.randrange(colors)
                if x >= 2 and color[y][x - 1] == c and color[y][x - 2] == c:
                    continue
                if y >= 2 and color[y - 1][x] == c and color[y - 2][x] == c:
                    continue
                break
            color[y][x] = c
            rows[y][x] = str(c) + t[1:]
    return colors, "/".join(",".join(r) for r in rows)


def random_scenarios(count, seed):
    rnd = random.Random(seed)
    out = []
    kinds = {"special": 0, "combo": 0, "match": 0}
    tries = 0
    while len(out) < count and tries < count * 50:
        tries += 1
        colors, board = random_board(rnd)
        goals = [GoalSpec("color", 0, 999)]
        try:
            st = GameState.from_snapshot(board, colors, rnd.randrange(1 << 32), 30, goals)
        except ValueError:
            continue
        moves = st.valid_moves()
        if not moves:
            continue
        combo = [m for m in moves if st.special[m[0]] != NONE and st.special[m[1]] != NONE]
        special = [m for m in moves if (st.special[m[0]] != NONE) != (st.special[m[1]] != NONE)]
        plain = [m for m in moves if st.special[m[0]] == NONE and st.special[m[1]] == NONE]
        want = ["combo", "special", "match"][len(out) % 3]
        pool = {"combo": combo, "special": special, "match": plain}[want]
        if not pool:
            continue
        a, b = pool[rnd.randrange(len(pool))]
        seed_used = st.rng.state
        before = st.snapshot()
        res = st.apply_move(a, b)
        kinds[want] += 1
        out.append({"name": f"random_{len(out):03d}_{want}", "colors": colors, "seed": seed_used,
                    "movesLeft": 30, "goals": [g.to_dict() for g in goals], "board": before,
                    "move": [a, b], "expect": record(st, res)})
    return out, kinds


def replays(levels, seeds):
    out = []
    for lv in levels:
        for seed in seeds:
            st = GameState.from_level(lv, seed)
            pick = Rng(seed * 7919 + 1)
            game = {"level": lv.to_dict(), "seed": seed, "start": st.snapshot(),
                    "targets": [g.target for g in st.goals], "startCounters": st.counters(), "steps": []}
            while st.status == PLAYING:
                moves = st.valid_moves()
                a, b = moves[pick.next_int(len(moves))]
                res = st.apply_move(a, b)
                step = record(st, res)
                step["move"] = [a, b]
                step["validMoves"] = len(moves)
                game["steps"].append(step)
            out.append(game)
    return out


def agent_games(levels, runs):
    out = []
    for lv in levels:
        for spec in ("random", "greedy"):
            for run in range(runs):
                gs, ags = game_seed(lv.id, run), agent_seed(lv.id, spec, run)
                st = GameState.from_level(lv, gs)
                ag = make_agent(spec, ags)
                moves = []
                while st.status == PLAYING:
                    a, b = ag.choose(st)
                    moves.append([a, b])
                    st.apply_move(a, b)
                out.append({"level": lv.id, "agent": spec, "run": run, "gameSeed": str(gs),
                            "agentSeed": str(ags), "moves": moves, "final": st.snapshot(),
                            "counters": st.counters()})
    return out


def dump(name, data):
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:  # the same file on every system
        json.dump(data, f, separators=(",", ":"))
        f.write("\n")
    print(f"{name}: {os.path.getsize(path) // 1024} KB")


def main():
    os.makedirs(OUT, exist_ok=True)
    levels = [Level.load(p) for p in sorted(glob.glob(os.path.join(ROOT, "levels", "*.json")))]
    rand, kinds = random_scenarios(240, 2027)
    dump("scenarios.json", {"rulesVersion": "0.1", "scenarios": hand_scenarios() + rand})
    print("random scenarios:", kinds)
    dump("replays.json", {"rulesVersion": "0.1", "games": replays(levels, [1, 2, 3])})
    dump("agents.json", {"rulesVersion": "0.1", "games": agent_games(levels, 2)})


if __name__ == "__main__":
    main()
