/* Kâhin rules, JavaScript port of python/kahin/core.py (docs/RULES.md).
   Verified against the golden files by web/test-golden.js. Works in browsers, workers and Node. */
(function (root) {
  'use strict';

  const MASK = (1n << 64n) - 1n;

  class Rng {
    constructor(seed) { this.state = BigInt.asUintN(64, BigInt(seed)); }
    nextU64() {
      this.state = (this.state + 0x9E3779B97F4A7C15n) & MASK;
      let z = this.state;
      z = ((z ^ (z >> 30n)) * 0xBF58476D1CE4E5B9n) & MASK;
      z = ((z ^ (z >> 27n)) * 0x94D049BB133111EBn) & MASK;
      return z ^ (z >> 31n);
    }
    nextInt(n) {
      if (n <= 0) throw new Error('n must be positive');
      return Number((this.nextU64() >> 32n) % BigInt(n));
    }
    clone() { const r = new Rng(0); r.state = this.state; return r; }
  }

  function fnv1a64(text) {
    let h = 0xCBF29CE484222325n;
    for (const b of new TextEncoder().encode(text)) {
      h ^= BigInt(b);
      h = (h * 0x100000001B3n) & MASK;
    }
    return h;
  }

  function derive(base, k) {
    return new Rng((BigInt(base) ^ ((BigInt(k) * 0xD1B54A32D192ED03n) & MASK)) & MASK).nextU64();
  }

  // cell kinds, specials, status
  const VOID = 0, EMPTY = 1, TILE = 2, BOX = 3, STONE = 4;
  const NONE = 0, ROCKET_H = 1, ROCKET_V = 2, BOMB = 3, COLOR_BOMB = 4;
  const PLAYING = 0, WON = 1, LOST = 2, STUCK = 3;
  const STATUS_NAMES = ['playing', 'won', 'lost', 'stuck'];
  const SPECIAL_CHARS = '-hvb';
  const isRocket = s => s === ROCKET_H || s === ROCKET_V;

  function validateLevel(d) {
    const id = d.id || '?';
    if (!(d.width >= 3 && d.width <= 10 && d.height >= 3 && d.height <= 10)) throw new Error(id + ': board size must be 3..10');
    if (!(d.colors >= 3 && d.colors <= 6)) throw new Error(id + ': colors must be 3..6');
    if (!(d.moves >= 1)) throw new Error(id + ': moves must be >= 1');
    if (!Array.isArray(d.grid) || d.grid.length !== d.height || d.grid.some(r => r.length !== d.width)) throw new Error(id + ': grid does not match width/height');
    for (const row of d.grid) for (const ch of row) if ('.#BSID'.indexOf(ch) < 0) throw new Error(id + ': bad grid character ' + ch);
    if (!d.goals || !d.goals.length) throw new Error(id + ': at least one goal is needed');
    for (const g of d.goals) {
      if (['color', 'box', 'stone', 'ice'].indexOf(g.type) < 0) throw new Error('unknown goal type ' + g.type);
      if (g.type === 'color' && !(g.color >= 0 && g.color < d.colors && g.count > 0)) throw new Error(id + ': color goal needs a valid color and a count');
    }
  }

  class GameState {
    constructor(w, h, numColors, rng) {
      this.w = w; this.h = h; this.n = w * h; this.numColors = numColors; this.rng = rng;
      this.kind = new Int8Array(this.n);
      this.color = new Int8Array(this.n).fill(-1);
      this.special = new Int8Array(this.n);
      this.hp = new Int8Array(this.n);
      this.ice = new Int8Array(this.n);
      this.goals = [];
      this.movesTotal = 0; this.movesLeft = 0; this.movesUsed = 0; this.status = PLAYING;
      this.cleared = [0, 0, 0, 0, 0, 0];
      this.boxesDestroyed = 0; this.stonesDestroyed = 0; this.iceCleared = 0;
      this.totalWaves = 0; this.totalTilesCleared = 0; this.totalSpecialsCreated = 0;
      this.totalSpecialsTriggered = 0; this.shuffles = 0;
      this.waveListener = null;
    }

    static fromLevel(level, seed) {
      validateLevel(level);
      const st = new GameState(level.width, level.height, level.colors, new Rng(seed));
      st.movesTotal = st.movesLeft = level.moves;
      const w = level.width;
      for (let y = 0; y < level.height; y++) {
        for (let x = 0; x < w; x++) {
          const i = y * w + x, ch = level.grid[y][x];
          if (ch === '#') st.kind[i] = VOID;
          else if (ch === 'B') { st.kind[i] = BOX; st.hp[i] = 1; }
          else if (ch === 'S') { st.kind[i] = STONE; st.hp[i] = 2; }
          else { st.kind[i] = TILE; st.ice[i] = ch === '.' ? 0 : (ch === 'I' ? 1 : 2); }
        }
      }
      const pos = [];
      for (let i = 0; i < st.n; i++) if (st.kind[i] === TILE) pos.push(i);
      st._fillNoMatch(pos);
      st._resolveGoals(level.goals);
      st._ensurePlayable();
      return st;
    }

    static fromSnapshot(snapshot, numColors, seed, movesLeft, goals) {
      const rows = snapshot.split('/').map(r => r.split(','));
      const h = rows.length, w = rows[0].length;
      const st = new GameState(w, h, numColors, new Rng(seed));
      st.movesTotal = st.movesLeft = movesLeft;
      rows.forEach((row, y) => {
        if (row.length !== w) throw new Error('snapshot rows differ in length');
        row.forEach((tok, x) => {
          if (tok.length !== 3 || '012'.indexOf(tok[2]) < 0) throw new Error('bad snapshot cell ' + tok);
          const i = y * w + x, c0 = tok[0], c1 = tok[1];
          st.ice[i] = +tok[2];
          if (c0 === '#') st.kind[i] = VOID;
          else if (c0 === '.') st.kind[i] = EMPTY;
          else if ((c0 === 'B' || c0 === 'S') && c1 >= '0' && c1 <= '9') { st.kind[i] = c0 === 'B' ? BOX : STONE; st.hp[i] = +c1; }
          else if (c0 === '*') { st.kind[i] = TILE; st.special[i] = COLOR_BOMB; }
          else if (c0 >= '0' && c0 <= '9' && SPECIAL_CHARS.indexOf(c1) >= 0) {
            if (+c0 >= numColors) throw new Error('color out of range');
            st.kind[i] = TILE; st.color[i] = +c0; st.special[i] = SPECIAL_CHARS.indexOf(c1);
          } else throw new Error('bad snapshot cell ' + tok);
        });
      });
      st._resolveGoals(goals);
      return st;
    }

    _resolveGoals(specs) {
      this.goals = specs.map(g => {
        let target;
        if (g.type === 'color') target = g.count;
        else if (g.count) target = g.count;
        else {
          target = 0;
          for (let i = 0; i < this.n; i++) {
            if (g.type === 'box' && this.kind[i] === BOX) target++;
            else if (g.type === 'stone' && this.kind[i] === STONE) target++;
            else if (g.type === 'ice' && this.ice[i] > 0) target++;
          }
        }
        if (!(target > 0)) throw new Error('goal ' + g.type + ' has nothing to collect');
        return { type: g.type, color: g.color === undefined ? -1 : g.color, target };
      });
    }

    clone() {
      const st = Object.create(GameState.prototype);
      Object.assign(st, this);
      st.rng = this.rng.clone();
      st.kind = this.kind.slice(); st.color = this.color.slice(); st.special = this.special.slice();
      st.hp = this.hp.slice(); st.ice = this.ice.slice(); st.cleared = this.cleared.slice();
      st.waveListener = null;
      return st;
    }

    // ---------------------------------------------------------------- goals
    progress(k) {
      const g = this.goals[k];
      if (g.type === 'color') return this.cleared[g.color];
      if (g.type === 'box') return this.boxesDestroyed;
      if (g.type === 'stone') return this.stonesDestroyed;
      return this.iceCleared;
    }
    goalProgress() { return this.goals.map((_, k) => this.progress(k)); }
    goalsDone() { return this.goals.every((g, k) => this.progress(k) >= g.target); }
    progressFraction() {
      let t = 0;
      this.goals.forEach((g, k) => { t += Math.min(this.progress(k), g.target) / g.target; });
      return t / this.goals.length;
    }

    // ---------------------------------------------------------------- moves
    validMoves() {
      const out = [], w = this.w, n = this.n;
      for (let i = 0; i < n; i++) {
        if (this.kind[i] !== TILE) continue;
        if (i % w !== w - 1 && this._validPair(i, i + 1)) out.push([i, i + 1]);
        if (i + w < n && this._validPair(i, i + w)) out.push([i, i + w]);
      }
      return out;
    }
    hasValidMove() {
      const w = this.w, n = this.n;
      for (let i = 0; i < n; i++) {
        if (this.kind[i] !== TILE) continue;
        if (i % w !== w - 1 && this._validPair(i, i + 1)) return true;
        if (i + w < n && this._validPair(i, i + w)) return true;
      }
      return false;
    }
    isValidMove(a, b) {
      if (a > b) [a, b] = [b, a];
      if (a < 0 || b >= this.n) return false;
      const adjacent = (b === a + 1 && a % this.w !== this.w - 1) || b === a + this.w;
      return adjacent && this._validPair(a, b);
    }
    _validPair(a, b) {
      if (this.kind[a] !== TILE || this.kind[b] !== TILE) return false;
      if (this.special[a] !== NONE || this.special[b] !== NONE) return true;
      const ca = this.color[a], cb = this.color[b];
      if (ca === cb) return false;
      this.color[a] = cb; this.color[b] = ca;
      const ok = this._lineAt(a) || this._lineAt(b);
      this.color[a] = ca; this.color[b] = cb;
      return ok;
    }
    _lineAt(i) {
      const color = this.color, c = color[i];
      if (c < 0) return false;
      const w = this.w, n = this.n, x = i % w;
      let cnt = 1, j = i - 1, xx = x - 1;
      while (xx >= 0 && color[j] === c) { cnt++; j--; xx--; }
      j = i + 1; xx = x + 1;
      while (xx < w && color[j] === c) { cnt++; j++; xx++; }
      if (cnt >= 3) return true;
      cnt = 1; j = i - w;
      while (j >= 0 && color[j] === c) { cnt++; j -= w; }
      j = i + w;
      while (j < n && color[j] === c) { cnt++; j += w; }
      return cnt >= 3;
    }
    hasAnyMatch() {
      const color = this.color, w = this.w, n = this.n;
      for (let i = 0; i < n; i++) {
        const c = color[i];
        if (c < 0) continue;
        if (i % w <= w - 3 && color[i + 1] === c && color[i + 2] === c) return true;
        if (i + 2 * w < n && color[i + w] === c && color[i + 2 * w] === c) return true;
      }
      return false;
    }

    applyMove(a, b) {
      if (this.status !== PLAYING) throw new Error('the level is over');
      if (a > b) [a, b] = [b, a];
      if (!this.isValidMove(a, b)) throw new Error('invalid move (' + a + ', ' + b + ')');
      const res = { waves: 0, tilesCleared: 0, obstacleHits: 0, specialsCreated: 0, specialsTriggered: 0 };
      this.movesLeft--; this.movesUsed++;
      if (this.special[a] !== NONE || this.special[b] !== NONE) {
        this._activation(a, b, res);
        this._cascade(null, res);
      } else {
        const t = this.color[a]; this.color[a] = this.color[b]; this.color[b] = t;
        this._cascade([a, b], res);
      }
      this.totalWaves += res.waves; this.totalTilesCleared += res.tilesCleared;
      this.totalSpecialsCreated += res.specialsCreated; this.totalSpecialsTriggered += res.specialsTriggered;
      if (this.goalsDone()) this.status = WON;
      else if (this.movesLeft <= 0) this.status = LOST;
      else this._ensurePlayable();
      return res;
    }

    // ----------------------------------------------------------- resolution
    _cascade(swap, res) {
      let first = true;
      for (;;) {
        const groups = this._findGroups();
        if (!groups.length) return;
        this._wave(groups, first ? swap : null, res);
        first = false;
        if (res.waves > 1000) throw new Error('cascade did not settle');
      }
    }

    _findGroups() {
      const w = this.w, h = this.h, color = this.color, runs = [];
      for (let y = 0; y < h; y++) {
        const base = y * w;
        let x = 0;
        while (x < w) {
          const c = color[base + x];
          if (c < 0) { x++; continue; }
          let x2 = x + 1;
          while (x2 < w && color[base + x2] === c) x2++;
          if (x2 - x >= 3) { const cells = []; for (let k = x; k < x2; k++) cells.push(base + k); runs.push({ cells, horizontal: true }); }
          x = x2;
        }
      }
      for (let x = 0; x < w; x++) {
        let y = 0;
        while (y < h) {
          const c = color[y * w + x];
          if (c < 0) { y++; continue; }
          let y2 = y + 1;
          while (y2 < h && color[y2 * w + x] === c) y2++;
          if (y2 - y >= 3) { const cells = []; for (let k = y; k < y2; k++) cells.push(k * w + x); runs.push({ cells, horizontal: false }); }
          y = y2;
        }
      }
      if (!runs.length) return [];
      const parent = runs.map((_, i) => i);
      const find = r => { while (parent[r] !== r) { parent[r] = parent[parent[r]]; r = parent[r]; } return r; };
      const owner = new Int32Array(this.n).fill(-1);
      runs.forEach((run, r) => {
        for (const c of run.cells) {
          const o = owner[c];
          if (o < 0) owner[c] = r;
          else { const ra = find(o), rb = find(r); if (ra !== rb) parent[Math.max(ra, rb)] = Math.min(ra, rb); }
        }
      });
      const byRoot = new Map();
      runs.forEach((_, r) => { const root = find(r); if (!byRoot.has(root)) byRoot.set(root, []); byRoot.get(root).push(r); });
      const groups = [];
      for (const ids of byRoot.values()) {
        const set = new Set(), hset = new Set(), vset = new Set();
        const g = { hasH: false, hasV: false, maxLen: 0, fourHorizontal: false };
        for (const r of ids) {
          const run = runs[r];
          for (const c of run.cells) { set.add(c); (run.horizontal ? hset : vset).add(c); }
          if (run.horizontal) g.hasH = true; else g.hasV = true;
          if (run.cells.length > g.maxLen) g.maxLen = run.cells.length;
          if (run.cells.length === 4) g.fourHorizontal = run.horizontal;
        }
        g.cells = [...set].sort((p, q) => p - q);
        g.cellSet = set;
        g.inter = [...hset].filter(c => vset.has(c)).sort((p, q) => p - q);
        g.color = color[g.cells[0]];
        groups.push(g);
      }
      groups.sort((p, q) => p.cells[0] - q.cells[0]);
      return groups;
    }

    static _specialFor(g) {
      if (g.maxLen >= 5) return COLOR_BOMB;
      if (g.hasH && g.hasV) return BOMB;
      if (g.maxLen === 4) return g.fourHorizontal ? ROCKET_V : ROCKET_H;
      return NONE;
    }

    _anchor(g, special, swap) {
      if (swap) for (const s of swap) if (g.cellSet.has(s)) return s;
      if (special === BOMB) return g.inter[0];
      const w = this.w;
      let best = g.cells[0], by = Math.floor(best / w), bx = best % w;
      for (const c of g.cells) {
        const y = Math.floor(c / w), x = c % w;
        if (y > by || (y === by && x < bx)) { best = c; by = y; bx = x; }
      }
      return best;
    }

    _hit(i, ctx) {
      if (this.kind[i] === VOID || ctx.hitMark[i]) return;
      ctx.hitMark[i] = 1; ctx.hitList.push(i);
    }
    _trigger(i, ctx) {
      if (this.kind[i] === TILE && this.special[i] !== NONE && !ctx.triggered[i]) { ctx.triggered[i] = 1; ctx.queue.push(i); }
    }
    _ctx() {
      return { hitMark: new Uint8Array(this.n), hitList: [], triggered: new Uint8Array(this.n), queue: [] };
    }

    _mostCommonColor() {
      const counts = new Array(this.numColors).fill(0);
      for (let i = 0; i < this.n; i++) { const c = this.color[i]; if (c >= 0) counts[c]++; }
      let best = -1, bestN = 0;
      for (let c = 0; c < this.numColors; c++) if (counts[c] > bestN) { best = c; bestN = counts[c]; }
      return best;
    }

    _area(c) {
      const s = this.special[c], w = this.w, h = this.h, n = this.n, y = Math.floor(c / w), x = c % w, out = [];
      if (s === ROCKET_H) for (let k = y * w; k < y * w + w; k++) out.push(k);
      else if (s === ROCKET_V) for (let k = x; k < n; k += w) out.push(k);
      else if (s === BOMB) {
        for (let yy = Math.max(0, y - 1); yy < Math.min(h, y + 2); yy++)
          for (let xx = Math.max(0, x - 1); xx < Math.min(w, x + 2); xx++) out.push(yy * w + xx);
      } else if (s === COLOR_BOMB) {
        const col = this._mostCommonColor();
        out.push(c);
        if (col >= 0) for (let i = 0; i < n; i++) if (this.color[i] === col) out.push(i);
      }
      return out;
    }

    _comboArea(sa, sb, b) {
      const w = this.w, h = this.h, n = this.n, y = Math.floor(b / w), x = b % w, out = [];
      if (sa === BOMB && sb === BOMB) {
        for (let yy = Math.max(0, y - 2); yy < Math.min(h, y + 3); yy++)
          for (let xx = Math.max(0, x - 2); xx < Math.min(w, x + 3); xx++) out.push(yy * w + xx);
        return out;
      }
      const both = isRocket(sa) && isRocket(sb);
      const r0 = both ? y : Math.max(0, y - 1), r1 = both ? y : Math.min(h - 1, y + 1);
      const c0 = both ? x : Math.max(0, x - 1), c1 = both ? x : Math.min(w - 1, x + 1);
      for (let r = r0; r <= r1; r++) for (let k = r * w; k < r * w + w; k++) out.push(k);
      for (let c = c0; c <= c1; c++) for (let k = c; k < n; k += w) out.push(k);
      return out;
    }

    _runTriggers(ctx, res) {
      let head = 0;
      while (head < ctx.queue.length) {
        const c = ctx.queue[head++];
        res.specialsTriggered++;
        for (const e of this._area(c)) { this._hit(e, ctx); this._trigger(e, ctx); }
      }
    }

    _applyHits(cells, res) {
      cells.sort((p, q) => p - q);
      for (const i of cells) {
        const k = this.kind[i];
        if (k === BOX || k === STONE) {
          res.obstacleHits++;
          this.hp[i]--;
          if (this.hp[i] <= 0) {
            if (k === BOX) this.boxesDestroyed++; else this.stonesDestroyed++;
            this.kind[i] = EMPTY; this.hp[i] = 0;
          }
        } else {
          if (k === TILE) {
            const col = this.color[i];
            if (col >= 0) this.cleared[col]++;
            this.kind[i] = EMPTY; this.color[i] = -1; this.special[i] = NONE;
            res.tilesCleared++;
          }
          if (this.ice[i] > 0) { this.ice[i]--; if (this.ice[i] === 0) this.iceCleared++; }
        }
      }
    }

    _wave(groups, swap, res) {
      const w = this.w, h = this.h;
      const plans = groups.map(g => { const sp = GameState._specialFor(g); return [sp, sp !== NONE ? this._anchor(g, sp, swap) : -1]; });
      const ctx = this._ctx();
      for (const g of groups) for (const c of g.cells) { this._hit(c, ctx); this._trigger(c, ctx); }
      this._runTriggers(ctx, res);
      const adjMark = new Uint8Array(this.n), adj = [];
      const addAdj = nb => {
        const k = this.kind[nb];
        if ((k === BOX || k === STONE) && !ctx.hitMark[nb] && !adjMark[nb]) { adjMark[nb] = 1; adj.push(nb); }
      };
      for (const g of groups) for (const c of g.cells) {
        const y = Math.floor(c / w), x = c % w;
        if (y > 0) addAdj(c - w);
        if (x > 0) addAdj(c - 1);
        if (x < w - 1) addAdj(c + 1);
        if (y < h - 1) addAdj(c + w);
      }
      const hits = ctx.hitList.concat(adj);
      this._applyHits(hits, res);
      const created = [];
      groups.forEach((g, gi) => {
        const [sp, anchor] = plans[gi];
        if (sp === NONE) return;
        this.kind[anchor] = TILE;
        this.color[anchor] = sp === COLOR_BOMB ? -1 : g.color;
        this.special[anchor] = sp;
        res.specialsCreated++;
        created.push(anchor);
      });
      this._gravityRefill();
      res.waves++;
      this._report(res, hits, created);
    }

    _activation(a, b, res) {
      const n = this.n, kind = this.kind, color = this.color, special = this.special, ctx = this._ctx();
      const sa = special[a], sb = special[b];
      if (sa !== NONE && sb !== NONE) {
        if (sa === COLOR_BOMB && sb === COLOR_BOMB) {
          ctx.triggered[a] = ctx.triggered[b] = 1;
          res.specialsTriggered += 2;
          for (let i = 0; i < n; i++) { this._hit(i, ctx); this._trigger(i, ctx); }
        } else if (sa === COLOR_BOMB || sb === COLOR_BOMB) {
          const cb = sa === COLOR_BOMB ? a : b, other = cb === a ? b : a;
          const c = color[other], t = special[other];
          ctx.triggered[cb] = 1; res.specialsTriggered++;
          this._hit(cb, ctx);
          ctx.triggered[other] = 1; ctx.queue.push(other);
          for (let i = 0; i < n; i++) {
            if (i === a || i === b) continue;
            if (kind[i] === TILE && color[i] === c) {
              if (special[i] === NONE) special[i] = t;
              if (!ctx.triggered[i]) { ctx.triggered[i] = 1; ctx.queue.push(i); }
            }
          }
        } else {
          ctx.triggered[a] = ctx.triggered[b] = 1;
          res.specialsTriggered += 2;
          this._hit(a, ctx); this._hit(b, ctx);
          for (const e of this._comboArea(sa, sb, b)) { this._hit(e, ctx); this._trigger(e, ctx); }
        }
      } else {
        const sCell = sa !== NONE ? a : b, other = sCell === a ? b : a;
        let t = color[a]; color[a] = color[b]; color[b] = t;
        t = special[a]; special[a] = special[b]; special[b] = t;
        if (special[other] === COLOR_BOMB) {
          const c = color[sCell];
          ctx.triggered[other] = 1; res.specialsTriggered++;
          this._hit(other, ctx);
          for (let i = 0; i < n; i++) if (color[i] === c) { this._hit(i, ctx); this._trigger(i, ctx); }
        } else {
          ctx.triggered[other] = 1; ctx.queue.push(other);
        }
      }
      this._runTriggers(ctx, res);
      const hits = ctx.hitList.slice();
      this._applyHits(hits, res);
      this._gravityRefill();
      res.waves++;
      this._report(res, hits, []);
    }

    _report(res, hits, created) {
      if (!this.waveListener) return;
      this.waveListener({ index: res.waves - 1, hits: hits.slice().sort((p, q) => p - q), created, board: this.snapshot() });
    }

    _gravityRefill() {
      const w = this.w, h = this.h;
      for (let x = 0; x < w; x++) {
        let seg = [], top = true;
        for (let y = 0; y < h; y++) {
          const i = y * w + x, k = this.kind[i];
          if (k === BOX || k === STONE) { this._settle(seg, top); seg = []; top = false; }
          else if (k !== VOID) seg.push(i);
        }
        this._settle(seg, top);
      }
    }

    _settle(seg, refill) {
      if (!seg.length) return;
      const tiles = [];
      for (const i of seg) if (this.kind[i] === TILE) tiles.push([this.color[i], this.special[i]]);
      const empties = seg.length - tiles.length;
      if (empties === 0) return;
      seg.forEach((i, k) => {
        if (k < empties) { this.kind[i] = EMPTY; this.color[i] = -1; this.special[i] = NONE; }
        else { this.kind[i] = TILE; [this.color[i], this.special[i]] = tiles[k - empties]; }
      });
      if (refill) {
        for (let k = empties - 1; k >= 0; k--) {
          const i = seg[k];
          this.kind[i] = TILE; this.color[i] = this.rng.nextInt(this.numColors); this.special[i] = NONE;
        }
      }
    }

    _fillNoMatch(positions) {
      const color = this.color, w = this.w;
      for (const i of positions) {
        const x = i % w;
        let c;
        for (;;) {
          c = this.rng.nextInt(this.numColors);
          if (x >= 2 && color[i - 1] === c && color[i - 2] === c) continue;
          if (i >= 2 * w && color[i - w] === c && color[i - 2 * w] === c) continue;
          break;
        }
        color[i] = c;
      }
    }

    _ensurePlayable() {
      if (this.hasValidMove()) return;
      this.shuffles++;
      for (let attempt = 0; attempt < 100; attempt++) {
        const pos = [];
        for (let i = 0; i < this.n; i++) if (this.kind[i] === TILE && this.special[i] === NONE) pos.push(i);
        for (const p of pos) this.color[p] = -1;
        this._fillNoMatch(pos);
        if (!this.hasAnyMatch() && this.hasValidMove()) return;
      }
      this.status = STUCK;
    }

    snapshot() {
      const rows = [];
      for (let y = 0; y < this.h; y++) {
        const cells = [];
        for (let x = 0; x < this.w; x++) {
          const i = y * this.w + x, k = this.kind[i];
          let s;
          if (k === VOID) s = '##';
          else if (k === EMPTY) s = '..';
          else if (k === BOX) s = 'B' + this.hp[i];
          else if (k === STONE) s = 'S' + this.hp[i];
          else if (this.special[i] === COLOR_BOMB) s = '**';
          else s = this.color[i] + SPECIAL_CHARS[this.special[i]];
          cells.push(s + this.ice[i]);
        }
        rows.push(cells.join(','));
      }
      return rows.join('/');
    }

    counters() {
      return [this.movesLeft, this.movesUsed, this.status, this.boxesDestroyed, this.stonesDestroyed, this.iceCleared,
        this.totalWaves, this.totalTilesCleared, this.totalSpecialsCreated, this.totalSpecialsTriggered, this.shuffles]
        .concat(this.cleared);
    }
  }

  // --------------------------------------------------------------- agents
  class RandomAgent {
    constructor(seed) { this.name = 'random'; this.rng = new Rng(seed); }
    choose(st) { const m = st.validMoves(); return m[this.rng.nextInt(m.length)]; }
  }

  function greedyScore(goals, before, sim, res) {
    let score = 0;
    goals.forEach((g, k) => {
      const p0 = Math.min(before[k], g.target), p1 = Math.min(sim.progress(k), g.target);
      score += Math.floor((p1 - p0) * 10000 / g.target);
    });
    if (sim.status === WON) score += 1000000;
    return score + res.specialsCreated * 50 + res.tilesCleared;
  }

  class GreedyAgent {
    constructor(seed) { this.name = 'greedy'; this.rng = new Rng(seed); }
    choose(st) {
      const moves = st.validMoves(), det = this.rng.nextU64(), before = st.goalProgress();
      let best = -Infinity, bestMoves = [];
      for (const m of moves) {
        const sim = st.clone();
        sim.rng = new Rng(det);
        const res = sim.applyMove(m[0], m[1]);
        const s = greedyScore(st.goals, before, sim, res);
        if (s > best) { best = s; bestMoves = [m]; } else if (s === best) bestMoves.push(m);
      }
      return bestMoves[this.rng.nextInt(bestMoves.length)];
    }
  }

  class MctsAgent {
    constructor(seed, iterations = 200, rolloutDepth = 3, exploration = 0.7) {
      this.name = 'mcts' + iterations; this.rng = new Rng(seed);
      this.iterations = iterations; this.rolloutDepth = rolloutDepth; this.c = exploration;
    }
    choose(st) {
      const rootMoves = st.validMoves();
      if (rootMoves.length === 1) return rootMoves[0];
      const key = m => m[0] * 4099 + m[1];
      const root = { move: null, parent: null, children: new Map(), visits: 0, total: 0 };
      for (let it = 0; it < this.iterations; it++) {
        const sim = st.clone();
        sim.rng = new Rng(this.rng.nextU64());
        let node = root;
        while (sim.status === PLAYING) {
          const avail = node === root ? rootMoves : sim.validMoves();
          const untried = avail.filter(m => !node.children.has(key(m)));
          if (untried.length) {
            const m = untried[this.rng.nextInt(untried.length)];
            const child = { move: m, parent: node, children: new Map(), visits: 0, total: 0 };
            node.children.set(key(m), child);
            sim.applyMove(m[0], m[1]);
            node = child;
            break;
          }
          const logN = Math.log(node.visits);
          let bestV = -1, bestC = null;
          for (const m of avail) {
            const ch = node.children.get(key(m));
            const v = ch.total / ch.visits + this.c * Math.sqrt(logN / ch.visits);
            if (v > bestV) { bestV = v; bestC = ch; }
          }
          sim.applyMove(bestC.move[0], bestC.move[1]);
          node = bestC;
        }
        for (let d = 0; sim.status === PLAYING && d < this.rolloutDepth; d++) {
          const ms = sim.validMoves();
          const m = ms[this.rng.nextInt(ms.length)];
          sim.applyMove(m[0], m[1]);
        }
        const r = sim.status === WON ? 0.6 + 0.4 * sim.movesLeft / st.movesTotal : 0.6 * sim.progressFraction();
        for (let x = node; x; x = x.parent) { x.visits++; x.total += r; }
      }
      let best = null;
      for (const m of rootMoves) {
        const ch = root.children.get(key(m));
        if (!ch) continue;
        if (!best || ch.visits > best.visits || (ch.visits === best.visits && ch.total > best.total)) best = ch;
      }
      return best.move;
    }
  }

  function makeAgent(spec, seed) {
    if (spec === 'random') return new RandomAgent(seed);
    if (spec === 'greedy') return new GreedyAgent(seed);
    if (spec.startsWith('mcts')) {
      let body = spec.slice(4), depth = 3;
      const d = body.indexOf('d');
      if (d >= 0) { depth = +body.slice(d + 1); body = body.slice(0, d); }
      return new MctsAgent(seed, +body, depth);
    }
    throw new Error('unknown agent ' + spec);
  }

  const gameSeed = (levelId, run) => derive(fnv1a64(levelId), run);
  const agentSeed = (levelId, spec, run) => derive(fnv1a64(levelId + '/' + spec), run);

  const api = {
    Rng, fnv1a64, derive, GameState, validateLevel, RandomAgent, GreedyAgent, MctsAgent, makeAgent,
    gameSeed, agentSeed, STATUS_NAMES,
    VOID, EMPTY, TILE, BOX, STONE, NONE, ROCKET_H, ROCKET_V, BOMB, COLOR_BOMB, PLAYING, WON, LOST, STUCK
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Kahin = api;
})(typeof self !== 'undefined' ? self : this);
