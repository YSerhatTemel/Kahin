"""Pipeline tests for the agents, the runner and the analysis tools.

The human pass rates below are synthetic and exist only to test the analysis code.
"""

import csv
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import analyze  # noqa: E402
import compare_runs  # noqa: E402
from kahin.agents import GreedyAgent, MctsAgent, RandomAgent, make_agent  # noqa: E402
from kahin.core import PLAYING, GameState, Level  # noqa: E402
from kahin.runner import play, summarize, write_csv, RUN_FIELDS  # noqa: E402

LEVELS = os.path.join(HERE, "..", "..", "levels")


def test_agents_finish_and_are_deterministic():
    lv = Level.load(os.path.join(LEVELS, "L02.json"))
    for spec in ("random", "greedy", "mcts20"):
        a = play(lv, spec, 3)
        b = play(lv, spec, 3)
        a.pop("seconds")
        b.pop("seconds")
        assert a == b
        assert a["status"] in ("won", "lost", "stuck")


def test_agents_do_not_touch_the_real_state():
    lv = Level.load(os.path.join(LEVELS, "L03.json"))
    st = GameState.from_level(lv, 5)
    before = (st.snapshot(), st.rng.state, st.counters())
    for ag in (RandomAgent(1), GreedyAgent(1), MctsAgent(1, iterations=15)):
        ag.choose(st)
        assert (st.snapshot(), st.rng.state, st.counters()) == before


def test_make_agent_parses_specs():
    assert make_agent("mcts200", 1).iterations == 200
    m = make_agent("mcts50d5", 1)
    assert (m.iterations, m.rollout_depth, m.name) == (50, 5, "mcts50d5")


def test_summary_best5_ranking():
    rows = [{"level": "L", "agent": "x", "won": w, "moves_used": m, "moves_left": 10 - m, "progress": p}
            for w, m, p in [(1, 5, 1.0), (1, 3, 1.0), (0, 10, 0.9), (0, 10, 0.5)] * 5]
    s = summarize(rows)[0]
    assert s["win_rate"] == 0.5
    assert s["best5_moves_used"] == 3  # ceil(5% of 20) = 1 run: the fastest win


def test_compare_runs_detects_equal_and_different(tmp_path):
    lv = Level.load(os.path.join(LEVELS, "L01.json"))
    rows = [play(lv, "random", r) for r in range(3)]
    p1, p2 = tmp_path / "a.csv", tmp_path / "b.csv"
    write_csv(str(p1), RUN_FIELDS, rows)
    write_csv(str(p2), RUN_FIELDS, rows)
    assert compare_runs.main(str(p1), str(p2)) == 0
    rows[1] = dict(rows[1], moves_used=rows[1]["moves_used"] + 1)
    write_csv(str(p2), RUN_FIELDS, rows)
    assert compare_runs.main(str(p1), str(p2)) == 1


def test_analysis_recovers_a_known_relation(tmp_path):
    # synthetic: 12 levels whose "human" pass rate is a noisy monotone function of greedy's win rate
    summary = tmp_path / "summary.csv"
    human = tmp_path / "human.csv"
    fields = ["level", "agent", "runs", "win_rate", "mean_moves_used", "mean_moves_left_on_win",
              "mean_progress", "best5_moves_used", "best5_progress"]
    srows, hrows = [], []
    for i in range(12):
        lv = f"L{i + 1:02d}"
        g = 0.05 + 0.9 * i / 11
        r = g * 0.4
        for agent, w in (("random", r), ("greedy", g)):
            srows.append({"level": lv, "agent": agent, "runs": 100, "win_rate": round(w, 4),
                          "mean_moves_used": 15, "mean_moves_left_on_win": 3, "mean_progress": round(0.5 + w / 2, 4),
                          "best5_moves_used": 10, "best5_progress": 1.0})
        p = 1 / (1 + math.exp(-(2.0 * analyze.logit(g) - 0.5 + 0.3 * math.sin(i))))
        hrows.append({"level": lv, "attempts": 40, "passes": round(40 * p)})
    with open(summary, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(srows)
    with open(human, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["level", "attempts", "passes"])
        w.writeheader()
        w.writerows(hrows)
    levels, agents, table = analyze.load_summary(str(summary))
    res = analyze.report_human(levels, agents, table, analyze.load_levels(LEVELS), analyze.load_human(str(human)))
    assert res["greedy"][0] > 0.9
    assert res["greedy"][1] > 0.8
    analyze.plot(levels, agents, table, levels, analyze.load_human(str(human)), str(tmp_path / "p.png"),
                 analyze.load_levels(LEVELS))
    assert (tmp_path / "p.png").stat().st_size > 1000


def test_aggregate_telemetry_replays_attempts(tmp_path):
    import json
    import aggregate_telemetry
    lv = Level.load(os.path.join(LEVELS, "L01.json"))
    lines = []
    for k in range(4):
        st = GameState.from_level(lv, 100 + k)
        ag = RandomAgent(k)
        moves = []
        while st.status == PLAYING:
            a, b = ag.choose(st)
            moves.append([a, b])
            st.apply_move(a, b)
        lines.append({"v": 1, "player": f"p{k % 2}", "level": "L01", "attempt": 1, "seed": str(100 + k),
                      "moves": moves, "result": st.status_name()})
    bad = dict(lines[0], moves=lines[0]["moves"][:-1])  # result no longer matches the replay
    log = tmp_path / "log.jsonl"
    log.write_text("\n".join(json.dumps(r) for r in lines + [bad]) + "\n")
    out = tmp_path / "human.csv"
    assert aggregate_telemetry.main([str(log), "--levels", LEVELS, "--out", str(out)]) == 1
    rows = list(csv.DictReader(open(out)))
    assert rows[0]["level"] == "L01" and rows[0]["attempts"] == "4" and rows[0]["players"] == "2"


def test_aggregate_telemetry_replays_browser_records(tmp_path, capsys):
    """Records exported by web/dist/playtest.html (random 64-bit seeds, mouse input, a reload
    and a skipped level; made by web/test-playtest.js) replay exactly in the Python core."""
    import json
    import aggregate_telemetry
    text = open(os.path.join(HERE, "data", "browser-playtest.jsonl"), encoding="utf-8").read()
    recs = [json.loads(line) for line in text.splitlines() if line.strip()]
    log = tmp_path / "twice.jsonl"
    log.write_text(text + text, encoding="utf-8")  # the same export sent twice
    out = tmp_path / "human.csv"
    assert aggregate_telemetry.main([str(log), "--levels", LEVELS, "--out", str(out)]) == 0
    assert f"{len(recs)} duplicate records skipped" in capsys.readouterr().out
    rows = {r["level"]: r for r in csv.DictReader(open(out))}
    played = [r for r in recs if r["result"] != "quit"]
    assert sum(int(r["attempts"]) for r in rows.values()) == len(played)
    for lid, row in rows.items():
        assert int(row["passes"]) == sum(1 for r in played if r["level"] == lid and r["result"] == "won")
