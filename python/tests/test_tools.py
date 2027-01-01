"""Pipeline tests for the agents, the runner and the analysis tools.

The human pass rates below are synthetic and exist only to test the analysis code.
"""

import csv
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import aggregate_telemetry  # noqa: E402
import analyze  # noqa: E402
import compare_runs  # noqa: E402
from kahin.agents import GreedyAgent, MctsAgent, RandomAgent, make_agent  # noqa: E402
from kahin.core import PLAYING, GameState, Level  # noqa: E402
from kahin.runner import main, play, summarize, write_csv, RUN_FIELDS  # noqa: E402

LEVELS = os.path.join(HERE, "..", "..", "levels")
RESULTS = os.path.join(HERE, "..", "..", "results")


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
    for spec in ("mcts", "mctsd5", "mcts5x", "Greedy", ""):
        with pytest.raises(ValueError, match="unknown agent"):
            make_agent(spec, 1)


def test_published_games_can_be_played_again():
    """results/py-runs.csv still is what the code plays, in every column but the time."""
    with open(os.path.join(RESULTS, "py-runs.csv"), encoding="utf-8") as f:
        published = {(r["level"], r["agent"], r["run"]): r for r in csv.DictReader(f)}
    for lid, spec, run in [("L01", "random", 7), ("L12", "greedy", 3), ("L21", "greedy", 99), ("L05", "mcts50", 0)]:
        row = {k: str(v) for k, v in play(Level.load(os.path.join(LEVELS, lid + ".json")), spec, run).items()}
        want = dict(published[lid, spec, str(run)], seconds=row["seconds"])
        assert row == want


def test_summary_best5_ranking():
    rows = [{"level": "L", "agent": "x", "won": w, "moves_used": m, "moves_left": 10 - m, "progress": p}
            for w, m, p in [(1, 5, 1.0), (1, 3, 1.0), (0, 10, 0.9), (0, 10, 0.5)] * 5]
    s = summarize(rows)[0]
    assert s["win_rate"] == 0.5
    assert s["best5_moves_used"] == 3  # ceil(5% of 20) = 1 run: the fastest win


def test_runner_writes_the_same_rows_with_several_processes(tmp_path):
    for jobs in ("1", "2"):
        main(["--levels", LEVELS, "--only", "L01,L02", "--agents", "random", "--runs", "6",
              "--jobs", jobs, "--out", str(tmp_path / jobs)])
    assert compare_runs.main(str(tmp_path / "1-runs.csv"), str(tmp_path / "2-runs.csv")) == 0
    for name in ("1-runs.csv", "1-summary.csv"):
        assert b"\r" not in (tmp_path / name).read_bytes()


def test_runner_says_what_is_wrong_before_it_plays(tmp_path, capsys):
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "X.json").write_text('{"id": "X", "width": 8}', encoding="utf-8")
    for args, message in [(["--levels", str(tmp_path)], "no levels"),
                          (["--only", "L01,L77,L99"], "no level L77, L99"),
                          (["--only", "L01", "--agents", "greedy,mcts"], "unknown agent 'mcts'"),
                          (["--levels", str(tmp_path / "bad")], "X.json: 'goals' is missing")]:
        with pytest.raises(SystemExit) as stop:
            main(args + ["--runs", "1", "--out", str(tmp_path / "out")])
        assert stop.value.code == 2
        assert message in capsys.readouterr().err
    assert not (tmp_path / "out-runs.csv").exists()


def test_calibration_finds_the_published_win_rate(capsys):
    import calibrate
    calibrate.main(["--only", "L01", "--agents", "greedy", "--runs", "20"])
    with open(os.path.join(RESULTS, "py-runs.csv"), encoding="utf-8") as f:
        won = [int(r["won"]) for r in csv.DictReader(f) if (r["level"], r["agent"]) == ("L01", "greedy") and int(r["run"]) < 20]
    assert f"win@now={sum(won) / 20:4.2f}" in capsys.readouterr().out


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
    assert {"greedy", "greedy:progress", "greedy:best5", "random", "ridge"} <= set(res)
    assert res["greedy:progress"][0] == pytest.approx(res["greedy"][0])  # progress rises with the win rate here
    analyze.plot(levels, agents, table, levels, analyze.load_human(str(human)), str(tmp_path / "p.png"),
                 analyze.load_levels(LEVELS))
    assert (tmp_path / "p.png").stat().st_size > 1000


def test_rho_range():
    low, high = analyze.rho_range(0.9, 30)
    assert low == pytest.approx(0.772, abs=0.001) and high == pytest.approx(0.958, abs=0.001)
    assert analyze.rho_range(-0.9, 30) == pytest.approx((-high, -low))
    wide = analyze.rho_range(0.9, 10)
    assert wide[0] < low and wide[1] > high  # fewer levels say less
    assert all(math.isnan(v) for v in analyze.rho_range(0.9, 3) + analyze.rho_range(float("nan"), 30))


def test_analysis_survives_an_agent_that_never_wins(capsys):
    levels = [f"L{i:02d}" for i in range(1, 7)]
    table = {(lv, a): {"win_rate": w, "mean_progress": 0.1 * i, "best5_moves_used": 10}
             for i, lv in enumerate(levels, 1) for a, w in (("random", 0), ("greedy", 0.1 * i))}
    human = {lv: (0.15 * i, 20) for i, lv in enumerate(levels, 1)}
    analyze.report_agents(levels, ["random", "greedy"], table)
    res = analyze.report_human(levels, ["random", "greedy"], table, analyze.load_levels(LEVELS), human)
    assert math.isnan(res["random"][0]) and res["greedy"][0] == pytest.approx(1)
    assert "95% range of rho with greedy (6 levels): random nan to nan" in capsys.readouterr().out


def random_games(level, n):
    """Attempts as the playtest page logs them."""
    out = []
    for k in range(n):
        st = GameState.from_level(level, 100 + k)
        ag = RandomAgent(k)
        moves = []
        while st.status == PLAYING:
            a, b = ag.choose(st)
            moves.append([a, b])
            st.apply_move(a, b)
        out.append({"v": 1, "player": f"p{k % 2}", "level": level.id, "attempt": 1, "seed": str(100 + k),
                    "moves": moves, "result": st.status_name()})
    return out


def test_aggregate_telemetry_replays_attempts(tmp_path):
    lines = random_games(Level.load(os.path.join(LEVELS, "L01.json")), 4)
    bad = dict(lines[0], moves=lines[0]["moves"][:-1])  # result no longer matches the replay
    log = tmp_path / "log.jsonl"
    log.write_text("\n".join(json.dumps(r) for r in lines + [bad]) + "\n")
    out = tmp_path / "human.csv"
    assert aggregate_telemetry.main([str(log), "--levels", LEVELS, "--out", str(out)]) == 1
    rows = list(csv.DictReader(open(out)))
    assert rows[0]["level"] == "L01" and rows[0]["attempts"] == "4" and rows[0]["players"] == "2"


def test_aggregate_telemetry_counts_finished_games_logged_as_quit(tmp_path, capsys):
    """Page build 0.1 wrote "quit" when it was closed while the last gems still fell."""
    done, left = random_games(Level.load(os.path.join(LEVELS, "L01.json")), 2)
    log, out = tmp_path / "log.txt", tmp_path / "human.csv"
    log.write_text("\n".join(json.dumps(r) for r in [
        dict(done, result="quit"), dict(left, result="quit", moves=left["moves"][:-1])]), encoding="utf-8")
    assert aggregate_telemetry.main([str(log), "--levels", LEVELS, "--out", str(out)]) == 0
    assert "1 finished games were logged as quit" in capsys.readouterr().out
    assert out.read_bytes() == b"level,attempts,passes,players\nL01,1,%d,1\n" % (done["result"] == "won")


def test_aggregate_telemetry_reports_broken_lines(tmp_path, capsys):
    good = random_games(Level.load(os.path.join(LEVELS, "L01.json")), 1)[0]
    text = json.dumps(good)
    bad = [text[:60], "hello", "[]", "{}", json.dumps(dict(good, moves=[[1]])), json.dumps(dict(good, moves=[[0, 9999]])),
           json.dumps(dict(good, moves=[[-1, 0]])), json.dumps(dict(good, seed="x")), json.dumps(dict(good, level="L99"))]
    logs, out = tmp_path / "logs", tmp_path / "human.csv"
    logs.mkdir()
    (logs / "a.txt").write_text("\n".join([text] + bad) + "\n", encoding="utf-8-sig")  # as Notepad may save it
    (logs / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe0")
    assert aggregate_telemetry.main([str(logs), "--levels", LEVELS, "--out", str(out)]) == 1
    said = capsys.readouterr().out
    assert [f"a.txt:{n}:" in said for n in range(1, 11)] == [False] + [True] * 9
    assert "photo.jpg: not a text file" in said
    assert "1 attempts on 1 levels, 10 left out" in said


def test_aggregate_telemetry_replays_browser_records(tmp_path, capsys):
    """Records exported by web/dist/playtest.html (random 64-bit seeds, mouse input, a reload
    and a skipped level; made by web/test-playtest.js) replay exactly in the Python core."""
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
