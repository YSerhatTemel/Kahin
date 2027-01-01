# Playtest telemetry

The human playtest (proposal: 30 levels, 30–40 players, 10 random levels each,
at least 20 attempts per level) needs one record per **attempt**. Because the
core is deterministic, an attempt is fully described by its game seed and the
list of moves: everything else (boards, cascades, goal progress) can be
re-computed later with the core. That keeps the log small and lets us replay
human games through the same code the agents use.

## Record format (JSON Lines, one object per line)

```json
{"v": 1, "build": "0.3.0", "rules": "0.1", "player": "p-7f3a9c", "session": "s-21b4",
 "level": "L07", "attempt": 2, "seed": "8412093321", "moves": [[18, 19], [22, 30]],
 "result": "won", "movesLeft": 3, "durationMs": 84512, "startedAt": "2027-03-02T14:05:11Z"}
```

| Field | Meaning |
| --- | --- |
| `v` | record version |
| `build`, `rules` | game build and rules version (docs/RULES.md); attempts are only comparable within one rules version |
| `player` | random id created on first launch; no name, e-mail or device id |
| `session` | random id per launch |
| `level`, `attempt` | level id and the player's attempt number on that level |
| `seed` | game seed of this attempt, as a string (64-bit) |
| `moves` | the swaps in order, as `[a, b]` cell indices |
| `result` | `won`, `lost`, `stuck` or `quit` (left the level before a move decided it) |
| `movesLeft`, `durationMs`, `startedAt` | for analysis of effort and time |

## Where the records come from

**Browser pilot (works now): `web/dist/playtest.html`.** One file, so it can go on
GitHub Pages or itch.io. A player reads an information and consent screen, plays a
practice level that is not recorded, then plays random levels in random order,
with a fresh random seed for every attempt. A line above the board says how the
obstacles of the level break, so that a level is lost because it is hard and not
because a rule was unknown. Each attempt is saved in the browser's local storage as
soon as its last move is made, before the gems have fallen; an attempt left open by a
reload or a closed tab is saved as `quit`. At the end the player downloads the records
(a `.txt` file with one JSON record per line, which phones and messaging apps open as
text) or copies them, and sends them to the researcher. The page sends nothing anywhere
and loads nothing from other sites, fonts included.

- URL options: `?levels=6&attempts=3` (the defaults), `levels=all`, `lang=en`, and
  `pool=L01-L12` (a range or a comma list) to draw only from some levels, for a pilot.
  The main study (proposal: 10 random levels of 30 per player) is `?levels=10`.
- Change `CONTACT` at the top of the page's script before sharing it. The live demo holds the Lab
  alone; the `pages` job in `.github/workflows/ci.yml` says how to put this page next to it.
- Share it as a web address, not as a file: in tests with Chrome on Windows, the page sometimes
  lost its saved records on a reload when it was opened from a file, and never on a web address.
- Several people can play on one device ("someone else will play on this device"
  on the results screen); the export then holds all of their records.
- Records of build `web-playtest-0.1` can hold a `quit` for a game that was won or lost,
  when the page was closed during the last animation. The aggregation below finds these.
- `node web/test-playtest.js` plays the whole study with the mouse in a headless
  browser (practice, wins, losses, a reload, a skipped level) and exports the
  records. `python/tests/data/browser-playtest.jsonl` is one such export; the
  Python tests replay it and require every logged result to come out the same.

**Unity build (later):** `csharp/Kahin.Core/Telemetry.cs` writes the same records
(`AttemptRecorder`: `Begin` when the board appears, `Played` after each swap, `End` at
the end; `AttemptRecord.ToJsonLine()` gives the line to append). It has no Unity or JSON
dependency. `Kahin.Tests/TelemetryTests.cs` replays the browser export in C# as well, so
JavaScript, Python and C# are checked against the same records.

## From records to pass rates

`python tools/aggregate_telemetry.py logs --out ../data/human.csv` (a folder, files or
wildcards) replays every attempt through the core and reports the ones it has to leave out:
a wrong move list, a different rules version, a line that was cut off. It drops `quit`
attempts, unless the replay shows that the game was already decided, counts records that
appear twice only once (the same file sent twice, or a shared device exported again), and
writes:

```
level,attempts,passes,players
L01,24,22,21
```

`python tools/analyze.py --summary ../results/py-summary-all.csv --human ../data/human.csv`
then compares agents and players: Spearman's ρ of every agent metric with the pass rate,
with its 95% range, and how well each level is predicted from the others.

## Privacy

Collect no personal data: the ids above are random and cannot be linked to a
person. The browser pilot shows an information and consent screen before
anything is recorded and asks players to confirm they are over 18 (KVKK). If you
run the playtest as part of university research, check whether an ethics review
is needed and adjust the consent text to match.
