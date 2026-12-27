"""Builds the single-file pages in web/dist/: inlines the JavaScript core and the sample levels.

    index.html     Kâhin Lab (play, edit, agent playtest)
    playtest.html  the human playtest (consent screen, anonymous attempt records, docs/TELEMETRY.md)
"""
import glob, json, os
HERE = os.path.dirname(os.path.abspath(__file__))
core = open(os.path.join(HERE, 'kahin-core.js'), encoding='utf-8').read()
levels = [json.load(open(p, encoding='utf-8')) for p in sorted(glob.glob(os.path.join(HERE, '..', 'levels', '*.json')))]
levels_js = json.dumps(levels, ensure_ascii=False, separators=(',', ':'))
os.makedirs(os.path.join(HERE, 'dist'), exist_ok=True)
for src_name, out_name in [('lab.src.html', 'index.html'), ('playtest.src.html', 'playtest.html')]:
    src = open(os.path.join(HERE, src_name), encoding='utf-8').read()
    out = src.replace('/*KAHIN_CORE*/', core).replace('/*KAHIN_LEVELS*/', levels_js)
    path = os.path.join(HERE, 'dist', out_name)
    open(path, 'w', encoding='utf-8').write(out)
    print(path, len(out.encode('utf-8')), 'bytes')
