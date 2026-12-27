// Replays the golden files through the JavaScript port: node web/test-golden.js
const fs = require('fs');
const path = require('path');
const K = require('./kahin-core.js');
const root = path.join(__dirname, '..');
const load = f => JSON.parse(fs.readFileSync(path.join(root, 'golden', f), 'utf8'));
let fails = 0, checks = 0;
function same(where, exp, act) {
  checks++;
  if (exp !== act) { fails++; if (fails <= 10) console.log('MISMATCH ' + where + '\n  expected ' + exp + '\n  actual   ' + act); }
}
const resList = r => [r.waves, r.tilesCleared, r.obstacleHits, r.specialsCreated, r.specialsTriggered].join(',');

// RNG / hash reference values
const r0 = new K.Rng(0);
same('splitmix', 'e220a8397b1dcdaf', r0.nextU64().toString(16));
same('fnv', 'af63dc4c8601ec8c', K.fnv1a64('a').toString(16));

for (const sc of load('scenarios.json').scenarios) {
  const st = K.GameState.fromSnapshot(sc.board, sc.colors, sc.seed, sc.movesLeft, sc.goals);
  same(sc.name + ' round trip', sc.board, st.snapshot());
  const res = st.applyMove(sc.move[0], sc.move[1]);
  same(sc.name + ' board', sc.expect.board, st.snapshot());
  same(sc.name + ' result', sc.expect.result.join(','), resList(res));
  same(sc.name + ' counters', sc.expect.counters.join(','), st.counters().join(','));
}
for (const g of load('replays.json').games) {
  const label = g.level.id + ' seed ' + g.seed;
  const st = K.GameState.fromLevel(g.level, g.seed);
  same(label + ' start', g.start, st.snapshot());
  same(label + ' targets', g.targets.join(','), st.goals.map(x => x.target).join(','));
  same(label + ' start counters', g.startCounters.join(','), st.counters().join(','));
  g.steps.forEach((s, k) => {
    same(label + ' valid moves ' + k, s.validMoves, st.validMoves().length);
    const res = st.applyMove(s.move[0], s.move[1]);
    same(label + ' board ' + k, s.board, st.snapshot());
    same(label + ' result ' + k, s.result.join(','), resList(res));
    same(label + ' counters ' + k, s.counters.join(','), st.counters().join(','));
  });
}
const levels = {};
for (const f of fs.readdirSync(path.join(root, 'levels'))) {
  const d = JSON.parse(fs.readFileSync(path.join(root, 'levels', f), 'utf8'));
  levels[d.id] = d;
}
for (const g of load('agents.json').games) {
  const label = g.level + ' ' + g.agent + ' run ' + g.run;
  same(label + ' game seed', g.gameSeed, K.gameSeed(g.level, g.run).toString());
  same(label + ' agent seed', g.agentSeed, K.agentSeed(g.level, g.agent, g.run).toString());
  const st = K.GameState.fromLevel(levels[g.level], BigInt(g.gameSeed));
  const ag = K.makeAgent(g.agent, BigInt(g.agentSeed));
  g.moves.forEach((m, k) => {
    const c = ag.choose(st);
    same(label + ' move ' + k, m.join(','), c.join(','));
    st.applyMove(c[0], c[1]);
  });
  same(label + ' final', g.final, st.snapshot());
  same(label + ' counters', g.counters.join(','), st.counters().join(','));
}
console.log(checks + ' checks, ' + fails + ' mismatches');
process.exit(fails ? 1 : 0);
