// Replays the golden files through the JavaScript port, then checks its shortcuts (random numbers
// in 32-bit halves, packed rows, reused boards) against the plain rules: node web/test-golden.js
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

// the generator against RULES.md §2 written with BigInt
const M64 = (1n << 64n) - 1n;
for (const seed of [0n, 1n, 0xFFFFFFFFn, 1n << 32n, 1n << 63n, M64, M64 - 0x9E3779B97F4A7C14n]) {
  const r = new K.Rng(seed);
  let s = seed;
  for (let k = 0; k < 100; k++) {
    s = (s + 0x9E3779B97F4A7C15n) & M64;
    let z = ((s ^ (s >> 30n)) * 0xBF58476D1CE4E5B9n) & M64;
    z = ((z ^ (z >> 27n)) * 0x94D049BB133111EBn) & M64;
    same('rng ' + seed + ' draw ' + k, z ^ (z >> 31n), r.nextU64());
  }
  same('rng ' + seed + ' state', s, r.state);
}

// the scans against isValidMove and hasAnyMatch, on any mix of cells, also ones that normal play
// never reaches; boards wider or higher than 10 are not packed
const rng = new K.Rng(5), odd = ['##0', '..0', 'B10', 'S20', '**0'];
for (let n = 0; n < 1000; n++) {
  const w = 1 + rng.nextInt(12), h = 1 + rng.nextInt(12), colors = 4 + rng.nextInt(3), rows = [];
  for (let y = 0; y < h; y++) {
    const cells = [];
    for (let x = 0; x < w; x++) {
      const k = rng.nextInt(24);
      cells.push(k < 5 ? odd[k] : rng.nextInt(colors) + (k < 8 ? 'hvb'[k - 5] : '-') + '0');
    }
    rows.push(cells.join(','));
  }
  const board = rows.join('/'), moves = [];
  const st = K.GameState.fromSnapshot(board, colors, rng.nextU64(), 10, [{ type: 'color', color: 0, count: 9999 }]);
  for (let i = 0; i < st.n; i++) {
    if (i % w < w - 1 && st.isValidMove(i, i + 1)) moves.push([i, i + 1]);
    if (st.isValidMove(i, i + w)) moves.push([i, i + w]);
  }
  same('valid moves of ' + board, moves.join(' '), st.validMoves().join(' '));
  same('has a valid move: ' + board, moves.length > 0, st.hasValidMove());
  if (!moves.length) continue;
  const m = moves[rng.nextInt(moves.length)];
  st.applyMove(m[0], m[1]);
  same('a match is left after ' + m + ' on ' + board, false, st.status !== K.STUCK && st.hasAnyMatch());
}

// agents simulate on a copy and leave the state they are given alone
for (const spec of ['random', 'greedy', 'mcts20']) {
  const st = K.GameState.fromLevel(levels.L21, 9), all = () => [st.snapshot(), st.counters(), st.rng.state].join(' ');
  const before = all();
  K.makeAgent(spec, 1).choose(st);
  same(spec + ' changed its state', before, all());
}
console.log(checks + ' checks, ' + fails + ' mismatches');
process.exit(fails ? 1 : 0);
