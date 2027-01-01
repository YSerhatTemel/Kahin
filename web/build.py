"""Builds the single-file pages in web/dist/: inlines the JavaScript core, the sample levels and
the agents' win rates on them (results/py-summary-all.csv).

    index.html     Kâhin Lab (play, edit, agent playtest)
    playtest.html  the human playtest (consent screen, anonymous attempt records, docs/TELEMETRY.md)
"""
import csv, glob, json, os
HERE = os.path.dirname(os.path.abspath(__file__))
core = open(os.path.join(HERE, 'kahin-core.js'), encoding='utf-8').read()
levels = [json.load(open(p, encoding='utf-8')) for p in sorted(glob.glob(os.path.join(HERE, '..', 'levels', '*.json')))]
levels_js = json.dumps(levels, ensure_ascii=False, separators=(',', ':'))
wins = {}
with open(os.path.join(HERE, '..', 'results', 'py-summary-all.csv'), encoding='utf-8', newline='') as f:
    for r in csv.DictReader(f):
        wins.setdefault(r['level'], {})[r['agent']] = float(r['win_rate'])
wins_js = json.dumps(wins, separators=(',', ':'))
os.makedirs(os.path.join(HERE, 'dist'), exist_ok=True)
for src_name, out_name in [('lab.src.html', 'index.html'), ('playtest.src.html', 'playtest.html')]:
    src = open(os.path.join(HERE, src_name), encoding='utf-8').read()
    out = src.replace('/*KAHIN_CORE*/', core).replace('/*KAHIN_LEVELS*/', levels_js).replace('/*KAHIN_RESULTS*/', wins_js)
    path = os.path.join(HERE, 'dist', out_name)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:  # the same file on every system
        f.write(out)
    print(path, len(out.encode('utf-8')), 'bytes')
