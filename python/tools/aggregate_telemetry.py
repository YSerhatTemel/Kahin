"""Turn playtest records (docs/TELEMETRY.md) into per-level pass rates.

    python tools/aggregate_telemetry.py logs --out ../data/human.csv

Arguments can be files, folders (every file in them) or wildcards such as
"logs/*.txt"; the playtest page saves one JSON record per line in a .txt file.

Every attempt is replayed through the core. An attempt whose moves are not
valid, or whose replayed result differs from the logged one, is reported and
left out (usually a different rules version or a logging bug), and so is a line
that is no complete record (cut off in a message, say). Records that appear
twice (the same file sent twice, or a shared device exported again after another
player) are counted once.

"quit" attempts do not count, with one exception: when the replay shows that the
last move had already decided the game, the page was only closed before it could
write down the result, and the attempt counts as what it was.
"""

import argparse
import csv
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kahin.core import PLAYING, STATUS_NAMES, GameState, Level  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def replay(level, rec):
    st = GameState.from_level(level, int(rec["seed"]))
    for a, b in rec["moves"]:
        if not (0 <= a < st.n and 0 <= b < st.n) or not st.is_valid_move(a, b) or st.status != PLAYING:
            return None
        st.apply_move(a, b)
    return st


def read_record(line):
    """The record in a line of a log, or None when it is cut off or something else."""
    try:
        rec = json.loads(line)
        int(rec["seed"])
        ok = all(isinstance(rec[k], str) for k in ("level", "player", "result")) and all(
            isinstance(a, int) and isinstance(b, int) for a, b in rec["moves"])
    except (ValueError, KeyError, TypeError):
        return None
    return rec if ok else None


def read_lines(path):
    """Lines of a text file; a byte order mark, which some editors add, is not part of the first."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read().split("\n")
    except UnicodeDecodeError:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--levels", default=os.path.join(HERE, "..", "..", "levels"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    files = []
    for arg in args.files:
        if os.path.isdir(arg):
            files += sorted(os.path.join(arg, n) for n in os.listdir(arg) if os.path.isfile(os.path.join(arg, n)))
        elif any(ch in arg for ch in "*?["):
            files += sorted(glob.glob(arg))
        else:
            files.append(arg)
    levels = {}
    for p in glob.glob(os.path.join(args.levels, "*.json")):
        lv = Level.load(p)
        levels[lv.id] = lv
    stats = {}
    problems = finished = 0
    seen, duplicates = set(), 0

    def problem(text):
        nonlocal problems
        problems += 1
        print(text)

    for path in files:
        lines = read_lines(path)
        if lines is None:
            problem(f"{path}: not a text file")
            continue
        for n, line in enumerate(lines, 1):
            if not line.strip():
                continue
            rec = read_record(line)
            if rec is None:
                problem(f"{path}:{n}: not a complete record")
                continue
            key = json.dumps(rec, sort_keys=True, separators=(",", ":"))
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            lv = levels.get(rec["level"])
            if lv is None:
                problem(f"{path}:{n}: unknown level {rec['level']}")
                continue
            st = replay(lv, rec)
            if st is None:
                problem(f"{path}:{n}: moves do not replay on {rec['level']} (rules version?)")
                continue
            replayed = STATUS_NAMES[st.status]
            if rec["result"] == "quit":
                if st.status == PLAYING:
                    continue
                finished += 1
            elif replayed != rec["result"]:
                problem(f"{path}:{n}: logged {rec['result']} but replay gives {replayed}")
                continue
            s = stats.setdefault(rec["level"], {"attempts": 0, "passes": 0, "players": set()})
            s["attempts"] += 1
            s["passes"] += int(replayed == "won")
            s["players"].add(rec["player"])
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["level", "attempts", "passes", "players"])
        for lid in sorted(stats):
            s = stats[lid]
            w.writerow([lid, s["attempts"], s["passes"], len(s["players"])])
    print(f"{sum(s['attempts'] for s in stats.values())} attempts on {len(stats)} levels, {problems} left out"
          + (f", {duplicates} duplicate records skipped" if duplicates else "")
          + (f", {finished} finished games were logged as quit" if finished else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
