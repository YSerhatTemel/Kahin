# Kâhin

[![CI](https://github.com/YSerhatTemel/Kahin/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/YSerhatTemel/Kahin/actions/workflows/ci.yml)

**Predicting how hard a match-3 level is before players see it, by letting AI agents play it first.**

**🔗 Live demo:** https://yserhattemel.github.io/Kahin/ · Türkçe: [README.tr.md](README.tr.md)

Kâhin ("the oracle") is a side project about game AI and level design.
It pairs a match-3 puzzle game with a level-design tool: every level is played hundreds
of times by playtesting agents of different strength, and their results show how hard the
levels are compared with each other. The aim is to predict from them what share of human
players will pass a level. That step needs player data, which has not been collected yet.
Researchers at Tactile Games have shown that agent performance can estimate player completion
rates in a commercial puzzle game ([Kristensen et al., 2020](https://doi.org/10.1109/CoG47356.2020.9231581)).

**So far:** on 30 sample levels, a greedy agent that looks one move ahead puts the levels in
almost the same order as a tree search that takes about 60 times as long (Spearman ρ = 0.92).
Part of this agreement comes from the method; see the
[first results](#first-results-agents-only-no-player-data-yet).

This repository holds the engine-independent part: the rules, the agents, the batch
runner and the analysis, plus a browser version of the human playtest for a pilot study.
The Unity game comes next.

[![Kâhin Lab in a browser: the greedy agent plays level L05, a copy of the level gets a row of crates, the agents playtest it, and a tighter move limit turns it from easy to hard](docs/media/kahin-lab.gif)](https://yserhattemel.github.io/Kahin/)

*Kâhin Lab, the live demo. Click the picture to open it.*

## What works (v0.4, January 2027)

- **Deterministic rules core** in C# (`csharp/Kahin.Core`): 8×8 / 9×9 boards, cascades,
  rockets, bombs, color bombs and all their combinations, boxes, two-hit stones, one- and
  two-layer ice, color and obstacle goals, shuffles. Written to compile in Unity 6
  (netstandard2.1, C# 9, no UnityEngine references).
- **A Python reference implementation** of the same rules (`python/kahin`). The C# tests
  replay golden files produced by Python (hundreds of single-move scenarios, whole games
  and agent games) and require bit-identical boards.
- **Playtesting agents:** random, greedy (one-step lookahead) and MCTS (open-loop UCT,
  determinized refills; iteration budget = skill level).
- **Batch runner** (C#, parallel; Python version too) writing per-game and per-level CSV,
  including the "moves used by the best 5% of runs" metric that Kristensen et al. found
  to be the strongest single predictor of player completion rate.
- **30 sample levels** ([docs/LEVELS.md](docs/LEVELS.md)) with move limits calibrated on
  greedy play so that the set spans easy to hard.
- **Kâhin Lab** ([live](https://yserhattemel.github.io/Kahin/)): a level-design tool in one HTML page. Play the
  levels, paint your own, watch an agent play, and see how hard a level is next to the 30
  samples.
- **Analysis** for the first research question: agent–agent agreement now; agent–player
  correlation (win rate, progress and best-5% moves of every agent, with 95% ranges) and
  leave-one-level-out prediction once playtest data exists.
- **Human playtest page** (`web/dist/playtest.html`): consent screen, an unrecorded practice
  level, random levels in random order, and one anonymous record per attempt
  ([docs/TELEMETRY.md](docs/TELEMETRY.md)) that players download and send in. Records
  exported from the page replay exactly in the Python core (`python/tests/data/`); the C# core
  has the same record writer for the Unity build (`Kahin.Core/Telemetry.cs`) and a test that
  replays the browser export.

## First results (agents only, no player data yet)

Four agents played each of the 30 sample levels 100 times, all starting from the same
100 boards per level (12,000 games; `results/py-summary.csv`), and MCTS-1000 played each
level 20 times (`results/py-mcts1000-summary.csv`).

![Win rate of each agent on the 30 sample levels](results/difficulty.png)

| Agent | Mean win rate | Range over levels | Spearman ρ with MCTS-200 (95% range) | Time per game (Python) |
| --- | ---: | ---: | ---: | ---: |
| random | 4% | 0–26% | 0.46 (0.10–0.71) | 0.6 ms |
| greedy | 61% | 21–98% | 0.92 (0.81–0.97) | 7 ms |
| MCTS-50 | 69% | 23–99% | 0.92 (0.82–0.97) | 0.10 s |
| MCTS-200 | 85% | 59–100% | 1 | 0.41 s |
| MCTS-1000 (20 games per level) | 89% | 50–100% | 0.89 (0.74–0.95) | 2.0 s |

The ranges show how far 30 levels can pin ρ down (Bonett and Wright, 2000). Times are
averages on one laptop core, measured in January 2027 after the cores were made faster; the
`seconds` columns in `results/` are from the slower version that played these games. The
games themselves are the same in both.

- Greedy and MCTS-200 put the levels in almost the same order (ρ = 0.92 over 30 levels),
  although MCTS-200 wins far more often. Part of this agreement comes from the method: the
  move limits were set on greedy play, and a tight limit makes a level hard for every
  agent. A cheap agent may be enough to rank levels; whether it is enough to predict
  players is the first research question.
- The random agent wins less than 5% of its games on 24 of the 30 levels, so it hardly
  tells them apart: a lower bound, not a difficulty signal.
- Move limits were calibrated on greedy play (`python/tools/calibrate.py`), so greedy's
  wide spread is by design; the other agents' rankings are the actual finding.
- MCTS-1000 wins every game on 14 of the 30 levels, so it can no longer tell the easy
  levels apart. The strongest agent is not automatically the best difficulty signal;
  which budget tracks players best is part of the first research question.
- These are preliminary: no player data yet.

## Try it in a browser

[Kâhin Lab](https://yserhattemel.github.io/Kahin/) has three tabs:

- **[Play](https://yserhattemel.github.io/Kahin/?tab=play)** the sample levels or your own, or
  watch an agent play. On a fresh board this is the very game that the batch runner counts.
- **[Edit](https://yserhattemel.github.io/Kahin/?tab=edit):** paint a level, start from a copy of a
  sample, undo and redo, open and save level files. The level stays in your browser.
- **[Playtest](https://yserhattemel.github.io/Kahin/?level=L05&tab=test):** random, greedy,
  MCTS-50 and MCTS-200 play the level up to 500 times each, on several processor cores. The
  page shows win rates with their 95% ranges, where the level stands among the 30 samples, and
  which move limit would give a target win rate.

It uses a JavaScript port of the same rules, checked against the same golden files
(`node web/test-golden.js`), so its games are those of the C# and Python runners. The page is
the single file `web/dist/index.html`, which also opens from a copy of this repository. A link
can name a level, a tab (`play`, `edit`, `test`) and a language (`en`, `tr`):
`?level=L13&tab=test&lang=tr`.

`web/dist/playtest.html` is the human playtest: a short study that a volunteer can play
on a phone or a laptop. It is not part of the live demo, because the study has not started.
`node web/test-playtest.js` plays it through headlessly and exports the records;
`python python/tools/aggregate_telemetry.py` turns records into pass rates.

## Repository layout

```
docs/RULES.md            the rules, precisely (all three implementations follow it)
docs/TELEMETRY.md        what the playtest logs, and how records become pass rates
docs/LEVELS.md           the 30 sample levels and every agent's win rate on them
levels/                  sample levels (JSON, readable by Unity's JsonUtility)
golden/                  golden files: Python output that the C# and JavaScript tests replay
results/                 agent experiment output: py-* is published; your own runs (my-*, cs-*) are not tracked
csharp/Kahin.sln         Core, Agents, Runner, Tests (xUnit)
csharp/sync-to-unity.ps1 copies Core and Agents into a Unity project
python/kahin/            reference rules, agents, runner
python/tools/            make_golden, calibrate, analyze, compare_runs, aggregate_telemetry
python/tests/            pytest suite
unity-sample/            a minimal BoardView MonoBehaviour to start the Unity game from
web/                     Kâhin Lab (JavaScript port, editor, agent playtests) and the human playtest page
```

## Running it

C# (.NET 8 SDK or newer; Visual Studio 2022 or the `dotnet` CLI):

```
dotnet test csharp/Kahin.sln
dotnet run -c Release --project csharp/Kahin.Runner -- --bench
dotnet run -c Release --project csharp/Kahin.Runner -- --agents random,greedy,mcts200 --runs 100
```

Python 3.10+ (the runner needs nothing else; the tools and tests use the packages in
`python/requirements.txt`):

```
cd python
pip install -r requirements.txt
python -m pytest -q
python -m kahin.runner --agents random,greedy,mcts50 --runs 100
python tools/analyze.py --summary ../results/my-summary.csv --plot ../results/my-difficulty.png
python tools/compare_runs.py ../results/py-runs.csv ../results/cs-runs.csv
```

The Python runner writes `results/my-runs.csv` and `results/my-summary.csv`, the C# runner
`results/cs-*.csv`. The published `results/py-*.csv` stay as they are.

The browser pages, in an installed Chrome driven by Playwright (`node web/test-golden.js`
needs Node.js alone):

```
npm install --no-save playwright
node web/test-ui.js
node web/test-playtest.js
```

GitHub Actions runs the C#, Python and JavaScript tests on every push. When they pass on
`main`, it publishes the live demo.

**Adding a level:** draw it in the Lab, give it an id of its own, save the file into
`levels/`, then bring the files made from the levels up to date:

```
python python/tools/make_golden.py
python web/build.py
```

## Design notes

**One generator, fully deterministic.** Board generation, refills and shuffles all draw
from one SplitMix64 generator. A game is completely described by its seed and its list of
moves, so any game, including a human playtest, can be replayed exactly.

**Agents do not see the future.** Every simulation runs on a clone whose generator is
re-seeded from the agent's own generator, so refills are sampled rather than known
(determinization). Without this, a search agent would "know" which tiles will fall and
overestimate how easy a level is.

**Common random numbers.** Game seeds depend only on the level id and the run number,
so every agent plays the same starting boards. Differences between agents are then due
to the agents, not to luck.

**Three implementations, one contract.** Python is quick for experiments and analysis; C#
is what Unity runs; JavaScript runs the browser pages. `docs/RULES.md` is the contract,
`python/tools/make_golden.py` turns the Python behaviour into test data, and the C# and
JavaScript tests replay it. Random and greedy agents are deterministic in all three, so the
two runners must produce identical rows (`tools/compare_runs.py` checks it) and the Lab must
play the same games (`web/test-ui.js` checks that).

**Whole-row scans.** Agents spend most of their time looking for valid moves and matches, so
all three cores pack the board into integers, one bit per color, and compare whole rows
(in Python, the whole board) at once. The plain cell-by-cell rules are still in the code,
and the tests check on 1,000 random boards that both agree.

**Calibrating move limits.** An agent's choices do not depend on the move limit, so one
long run per level gives the number of moves each run needed; the win rate at any limit
follows directly (`tools/calibrate.py`).

## Roadmap

1. Unity 6 game on top of the core (WebGL and Android), with animations driven by
   `GameState.WaveListener`.
2. Unity Editor level tool: paint the grid, set goals and moves, save JSON, run the agents
   with one click and show the predicted pass rate.
3. Playtest with 30–40 players (telemetry in `docs/TELEMETRY.md`), then compare agents
   with players (Spearman ρ target ≥ 0.6, leave-one-level-out).
4. An imitation-learning agent trained on MCTS and player moves; a level generator that
   aims at a target difficulty.

## How it was built

Most of the code in this repository, including the rules engine in all three languages,
the agents, the tooling and levels L13–L30, was written with Claude (Anthropic's AI
model) as a pair programmer.

## Related work

Most work on predicting difficulty with agents used company data. For Candy Crush, a
master's thesis tested whether MCTS can predict the average human success rate of
levels (Poromaa, 2017), and a network trained on player moves later predicted level
difficulty more accurately than MCTS at a fraction of the cost (Gudmundsson et al., 2018).
For Angry Birds Dream Blast, deep reinforcement learning agents combined with a simple
simulation of the player population predicted pass and churn rates (Roohi et al., 2020);
adding MCTS, and looking at an agent's best runs rather than its average, improved the
predictions (Roohi et al., 2021). With data from Tactile Games, Kristensen, Valdivia and
Burelli estimated completion rates from agent performance (2020) and described difficulty
by the distribution of moves players use, not only by the pass rate (2021). Kâhin asks the
same question in a small setting where the game, the levels, the agents and the player
records are all open.

## References

- E. Poromaa. *Crushing Candy Crush: Predicting Human Success Rate in a Mobile Game Using
  Monte-Carlo Tree Search.* Master's thesis, KTH, 2017.
  [urn:nbn:se:kth:diva-206595](http://urn.kb.se/resolve?urn=urn:nbn:se:kth:diva-206595)
- S. F. Gudmundsson, P. Eisen, E. Poromaa, A. Nodet, S. Purmonen, B. Kozakowski,
  R. Meurling, L. Cao. *Human-Like Playtesting with Deep Learning.* IEEE Conference on
  Computational Intelligence and Games (CIG), 2018, pp. 1–8.
  [doi:10.1109/CIG.2018.8490442](https://doi.org/10.1109/CIG.2018.8490442)
- S. Roohi, A. Relas, J. Takatalo, H. Heiskanen, P. Hämäläinen. *Predicting Game Difficulty
  and Churn Without Players.* CHI PLAY 2020, pp. 585–593.
  [doi:10.1145/3410404.3414235](https://doi.org/10.1145/3410404.3414235)
- S. Roohi, C. Guckelsberger, A. Relas, H. Heiskanen, J. Takatalo, P. Hämäläinen.
  *Predicting Game Difficulty and Engagement Using AI Players.* Proc. ACM Hum.-Comput.
  Interact. 5 (CHI PLAY), Article 231, 2021.
  [doi:10.1145/3474658](https://doi.org/10.1145/3474658)
- J. T. Kristensen, A. Valdivia, P. Burelli. *Estimating Player Completion Rate in Mobile
  Puzzle Games Using Reinforcement Learning.* IEEE Conference on Games (CoG), 2020,
  pp. 636–639. [doi:10.1109/CoG47356.2020.9231581](https://doi.org/10.1109/CoG47356.2020.9231581),
  [arXiv:2306.14626](https://arxiv.org/abs/2306.14626)
- J. T. Kristensen, A. Valdivia, P. Burelli. *Statistical Modelling of Level Difficulty in
  Puzzle Games.* IEEE Conference on Games (CoG), 2021, pp. 1–8.
  [doi:10.1109/CoG52621.2021.9619050](https://doi.org/10.1109/CoG52621.2021.9619050),
  [arXiv:2107.03305](https://arxiv.org/abs/2107.03305)
- L. Mugrai, F. de Mesentier Silva, C. Holmgård, J. Togelius. *Automated Playtesting of
  Matching Tile Games.* 2019. [arXiv:1907.06570](https://arxiv.org/abs/1907.06570)
- D. G. Bonett, T. A. Wright. *Sample Size Requirements for Estimating Pearson, Kendall and
  Spearman Correlations.* Psychometrika 65(1), 2000, pp. 23–28.
  [doi:10.1007/BF02294183](https://doi.org/10.1007/BF02294183)
- C. Browne et al. *A Survey of Monte Carlo Tree Search Methods.* IEEE Transactions on
  Computational Intelligence and AI in Games 4(1), 2012, pp. 1–43.
  [IEEE Xplore](https://ieeexplore.ieee.org/document/6145622)

## License

Kâhin is released under the [MIT License](LICENSE).
