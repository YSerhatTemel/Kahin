"""Turn playtest records (docs/TELEMETRY.md) into per-level pass rates.

    python tools/aggregate_telemetry.py logs --out ../data/human.csv

Arguments can be files, folders (every file in them) or wildcards such as
"logs/*.txt"; the playtest page saves one JSON record per line in a .txt file.

Every attempt is replayed through the core. An attempt whose moves are not
valid, or whose replayed result differs from the logged one, is reported and
left out (usually a different rules version or a logging bug). Records that
appear twice (the same file sent twice, or a shared device exported again
after another player) are counted once.
"""

import argparse
import csv
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kahin.core import STATUS_NAMES, GameState, Level  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def replay(level, rec):
    st = GameState.from_level(level, int(rec["seed"]))
    for a, b in rec["moves"]:
        if not st.is_valid_move(a, b) or STATUS_NAMES[st.status] != "playing":
            return None
        st.apply_move(a, b)
    return st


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
    problems = 0
    seen, duplicates = set(), 0
    for path in files:
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if not line.strip():
                    continue
                rec = json.loads(line)
                key = json.dumps(rec, sort_keys=True, separators=(",", ":"))
                if key in seen:
                    duplicates += 1
                    continue
                seen.add(key)
                if rec.get("result") == "quit":
                    continue
                lv = levels.get(rec["level"])
                if lv is None:
                    print(f"{path}:{n}: unknown level {rec['level']}")
                    problems += 1
                    continue
                st = replay(lv, rec)
                if st is None:
                    print(f"{path}:{n}: moves do not replay on {rec['level']} (rules version?)")
                    problems += 1
                    continue
                replayed = STATUS_NAMES[st.status]
                if replayed != rec["result"]:
                    print(f"{path}:{n}: logged {rec['result']} but replay gives {replayed}")
                    problems += 1
                    continue
                s = stats.setdefault(rec["level"], {"attempts": 0, "passes": 0, "players": set()})
                s["attempts"] += 1
                s["passes"] += int(replayed == "won")
                s["players"].add(rec["player"])
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["level", "attempts", "passes", "players"])
        for lid in sorted(stats):
            s = stats[lid]
            w.writerow([lid, s["attempts"], s["passes"], len(s["players"])])
    print(f"{sum(s['attempts'] for s in stats.values())} attempts on {len(stats)} levels, {problems} left out"
          + (f", {duplicates} duplicate records skipped" if duplicates else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
