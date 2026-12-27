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
| `result` | `won`, `lost`, `stuck` or `quit` (left the level before the end) |
| `movesLeft`, `durationMs`, `startedAt` | for analysis of effort and time |

## Where the records come from

**Browser pilot (works now): `web/dist/playtest.html`.** One file, so it can go on
GitHub Pages or itch.io. A player reads an information and consent screen, plays a
practice level that is not recorded, then plays random levels in random order,
with a fresh random seed for every attempt. Each finished attempt is saved in the
browser's local storage at once; an attempt left open by a reload or a closed tab
is saved as `quit`. At the end the player downloads the records (a `.txt` file with one
JSON record per line, which phones and messaging apps open as text) or copies them, and
sends them to the researcher. Nothing is sent anywhere by the
page itself.

- URL options: `?levels=6&attempts=3` (the defaults), `levels=all`, `lang=en`, and
  `pool=L01-L12` (a range or a comma list) to draw only from some levels, for a pilot.
  The main study (proposal: 10 random levels of 30 per player) is `?levels=10`.
- Change `CONTACT` at the top of the page's script before sharing it.
- Several people can play on one device ("someone else will play on this device"
  on the results screen); the export then holds all of their records.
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
wildcards) replays every attempt through the core (a wrong move list or a different rules
version is reported), drops `quit` attempts, counts records that appear twice
only once (the same file sent twice, or a shared device exported again), and
writes:

```
level,attempts,passes,players
L01,24,22,21
```

`tools/analyze.py --summary ../results/py-summary.csv --human ../data/human.csv`
then compares agents and players.

## Privacy

Collect no personal data: the ids above are random and cannot be linked to a
person. The browser pilot shows an information and consent screen before
anything is recorded and asks players to confirm they are over 18 (KVKK). If you
run the playtest as part of university research, check whether an ethics review
is needed and adjust the consent text to match.
