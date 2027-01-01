/* Kâhin rules, JavaScript port of python/kahin/core.py (docs/RULES.md).
   Verified against the golden files by web/test-golden.js. Works in browsers, workers and Node. */
(function (root) {
  'use strict';

  const MASK = (1n << 64n) - 1n;

  // High 32 bits of the unsigned product of two 32-bit numbers.
  function mulHigh(a, b) {
    const a0 = a & 0xFFFF, a1 = a >>> 16, b0 = b & 0xFFFF, b1 = b >>> 16;
    const m = (Math.imul(a1, b0) + (Math.imul(a0, b0) >>> 16)) | 0;
    const k = (Math.imul(a0, b1) + (m & 0xFFFF)) | 0;
    return (Math.imul(a1, b1) + (m >>> 16) + (k >>> 16)) | 0;
  }

  // SplitMix64 (RULES.md §2). The 64-bit state is kept as two 32-bit halves: the same numbers as
  // with BigInt, without making several BigInts for every tile that falls in.
  class Rng {
    constructor(seed) { this.hi = 0; this.lo = 0; this.outHi = 0; this.outLo = 0; this.state = seed; }
    get state() { return BigInt(this.hi >>> 0) << 32n | BigInt(this.lo >>> 0); }
    set state(seed) {
      const s = BigInt.asUintN(64, BigInt(seed));
      this.hi = Number(s >> 32n) | 0; this.lo = Number(s & 0xFFFFFFFFn) | 0;
    }
    _next() {
      const lo = (this.lo + 0x7F4A7C15) | 0;                                   // state += 0x9E3779B97F4A7C15
      const hi = (this.hi + (0x9E3779B9 | 0) + ((lo >>> 0) < 0x7F4A7C15 ? 1 : 0)) | 0;
      this.lo = lo; this.hi = hi;
      let a = lo ^ (lo >>> 30 | hi << 2), b = hi ^ hi >>> 30;                  // z ^ (z >> 30)
      let h = (mulHigh(a, 0x1CE4E5B9) + Math.imul(a, 0xBF58476D) + Math.imul(b, 0x1CE4E5B9)) | 0;
      let l = Math.imul(a, 0x1CE4E5B9);                                        // * 0xBF58476D1CE4E5B9
      a = l ^ (l >>> 27 | h << 5); b = h ^ h >>> 27;                           // z ^ (z >> 27)
      h = (mulHigh(a, 0x133111EB) + Math.imul(a, 0x94D049BB) + Math.imul(b, 0x133111EB)) | 0;
      l = Math.imul(a, 0x133111EB);                                            // * 0x94D049BB133111EB
      this.outHi = h ^ h >>> 31; this.outLo = l ^ (l >>> 31 | h << 1);         // z ^ (z >> 31)
    }
    nextU64() { this._next(); return BigInt(this.outHi >>> 0) << 32n | BigInt(this.outLo >>> 0); }
    nextInt(n) {
      if (n <= 0) throw new Error('n must be positive');
      this._next();
      return (this.outHi >>> 0) % n;
    }
    copyFrom(r) { this.hi = r.hi; this.lo = r.lo; }
    // the same as this.state = r.nextU64()
    seedFrom(r) { r._next(); this.hi = r.outHi; this.lo = r.outLo; }
    clone() { const r = new Rng(0); r.copyFrom(this); return r; }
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

  // -------------------------------------------------------------- packed rows
  // Agents spend most of their time looking for valid moves and matches, so those scans compare a
  // whole row of cells at once. A row is two numbers, one for colors 0-2 and one for colors 3-5,
  // with 3 bits per cell; a bit is set when the cell has that match color. Shifting by 3 bits moves
  // a row by one cell, "&" keeps the cells where both rows have the same color. _validPair and
  // _lineAt are the plain form of the same rule (RULES.md §5).
  const MAX_PACKED = 10;        // 10 cells * 3 bits: the largest board of RULES.md §1
  const CELL_ONES = 0x9249249;  // the lowest bit of each of the 10 cells
  const cellsWithAny = row => (row | row >>> 1 | row >>> 2) & CELL_ONES;
  const allBits = cells => (cells << 3) - cells;
  // for every cell, the colors that two of its neighbours in the row already line up
  const lineInRow = r => (r << 3 & r << 6) | (r >>> 3 & r >>> 6) | (r << 3 & r >>> 3);

  // The cells of row r whose swap with the right neighbour makes a line: each tile needs a line in
  // its new cell, without the cell it came from. Two tiles of the same color do not count.
  // full has all bits of the cells that hold a tile with a color.
  function swapsRight(rows, r, full) {
    const here = rows[r], right = here >>> 3, up = rows[r - 1], below = rows[r + 1];
    const column = (up & rows[r - 2]) | (below & rows[r + 2]) | (up & below);
    const intoHere = ((here << 3 & here << 6) | column) & full;
    const intoRight = (((right & here >>> 6) | column) & full) >>> 3;
    return (right & ~here & intoHere) | (here & ~right & intoRight);
  }
  // the same for the neighbour below
  function swapsDown(rows, r, full, fullBelow) {
    const here = rows[r], below = rows[r + 1];
    const intoHere = (lineInRow(here) | (rows[r - 1] & rows[r - 2])) & full;
    const intoBelow = (lineInRow(below) | (rows[r + 2] & rows[r + 3])) & fullBelow;
    return (below & ~here & intoHere) | (here & ~below & intoBelow);
  }

  // Working memory for scans and moves, shared by all states: nothing in it has to outlive a call.
  let work = null;
  function workFor(st) {
    if (work && work.n >= st.n && work.h >= st.h) return work;
    const n = Math.max(st.n, 100), h = Math.max(st.h, 10);
    const list = (len, make) => Array.from({ length: len }, make);
    work = {
      n, h,
      low: new Int32Array(h + 5), high: new Int32Array(h + 5), specials: new Int32Array(h + 1), // board row y is [y + 2]; specials [y]
      runs: list(Math.floor(2 * n / 3) + 1, () => ({ horizontal: false, line: 0, from: 0, length: 0, parent: 0 })),
      groups: list(Math.floor(n / 3) + 1, () => ({ first: 0, count: 0, inter: -1, color: 0, special: NONE, anchor: -1 })),
      groupCells: new Int32Array(n),
      hit: new Uint8Array(n), hits: new Int32Array(n), hitCount: 0,                 // cells hit in this wave: marks and list
      triggered: new Uint8Array(n), queue: new Int32Array(n), queueCount: 0         // specials that fire, first in first out
    };
    return work;
  }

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
      const n = this.n, cells = this.cells = new Int8Array(5 * n); // one block, so that a copy is one call
      this.kind = cells.subarray(0, n);
      this.color = cells.subarray(n, 2 * n).fill(-1);
      this.special = cells.subarray(2 * n, 3 * n);
      this.hp = cells.subarray(3 * n, 4 * n);
      this.ice = cells.subarray(4 * n, 5 * n);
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
      const st = new GameState(this.w, this.h, this.numColors, new Rng(0));
      st.copyFrom(this);
      return st;
    }
    sameShape(o) { return this.w === o.w && this.h === o.h && this.numColors === o.numColors; }
    // Like clone, but into this state, which must have the same shape: agents reuse one board for
    // all their simulations. The listener stays.
    copyFrom(o) {
      if (!this.sameShape(o)) throw new Error('the boards differ in size or number of colors');
      this.rng.copyFrom(o.rng);
      this.cells.set(o.cells);
      this.goals = o.goals; // never changes after setup
      this.movesTotal = o.movesTotal; this.movesLeft = o.movesLeft; this.movesUsed = o.movesUsed; this.status = o.status;
      for (let c = 0; c < 6; c++) this.cleared[c] = o.cleared[c];
      this.boxesDestroyed = o.boxesDestroyed; this.stonesDestroyed = o.stonesDestroyed; this.iceCleared = o.iceCleared;
      this.totalWaves = o.totalWaves; this.totalTilesCleared = o.totalTilesCleared;
      this.totalSpecialsCreated = o.totalSpecialsCreated; this.totalSpecialsTriggered = o.totalSpecialsTriggered;
      this.shuffles = o.shuffles;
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
    goalsDone() {
      for (let k = 0; k < this.goals.length; k++) if (this.progress(k) < this.goals[k].target) return false;
      return true;
    }
    progressFraction() {
      let t = 0;
      for (let k = 0; k < this.goals.length; k++) t += Math.min(this.progress(k), this.goals[k].target) / this.goals[k].target;
      return t / this.goals.length;
    }

    // ---------------------------------------------------------------- moves
    // A move as one number: 2 * cell for the swap with the right neighbour, + 1 for the one below.
    _moveOf(slot) { const a = slot >> 1; return [a, a + (slot & 1 ? this.w : 1)]; }
    validMoves() {
      const slots = [];
      this._moveSlots(slots);
      return slots.map(s => this._moveOf(s));
    }
    hasValidMove() { return this._moveSlots(null) > 0; }
    // Puts the valid moves into out, in the order of RULES.md §5, and returns how many there are.
    // With out null it stops at the first.
    _moveSlots(out) {
      if (this._canPack()) { this._packRows(); return this._scanMoves(out); }
      const w = this.w, n = this.n;
      let count = 0;
      for (let i = 0; i < n; i++) {
        if (i % w !== w - 1 && this._validPair(i, i + 1)) { if (!out) return 1; out[count++] = 2 * i; }
        if (i + w < n && this._validPair(i, i + w)) { if (!out) return 1; out[count++] = 2 * i + 1; }
      }
      if (out) out.length = count;
      return count;
    }
    _canPack() { return this.w <= MAX_PACKED && this.h <= MAX_PACKED && this.numColors <= 6; }
    _packRows() {
      const { low, high, specials } = workFor(this), color = this.color, special = this.special, h = this.h, rowBits = 3 * this.w;
      let i = 0;
      for (let y = 0; y < h; y++) {
        let a = 0, b = 0, s = 0;
        for (let shift = 0; shift < rowBits; shift += 3, i++) {
          const bit = 1 << color[i] & 63;                // no bit for color -1; no branch, colors are hard to predict
          a |= (bit & 7) << shift;
          b |= (bit >> 3) << shift;
          if (special[i] !== NONE) s |= 1 << shift;
        }
        low[y + 2] = a; high[y + 2] = b; specials[y] = s;
      }
      for (let y = h; y < h + 3; y++) { low[y + 2] = 0; high[y + 2] = 0; }
      specials[h] = 0;
    }
    _scanMoves(out) {           // needs _packRows first
      const { low, high, specials } = work, w = this.w, h = this.h;
      let count = 0, cells = cellsWithAny(low[2] | high[2]);
      for (let y = 0; y < h; y++) {
        const r = y + 2, cellsBelow = cellsWithAny(low[r + 1] | high[r + 1]);
        const full = allBits(cells), fullBelow = allBits(cellsBelow);
        let right = cellsWithAny(swapsRight(low, r, full) | swapsRight(high, r, full));
        let down = cellsWithAny(swapsDown(low, r, full, fullBelow) | swapsDown(high, r, full, fullBelow));
        const s = specials[y], sBelow = specials[y + 1];
        if ((s | sBelow) !== 0) {                        // a special tile can be swapped with any tile
          const tiles = cells | s;                       // color bombs have no color
          right |= (s | s >>> 3) & tiles & tiles >>> 3;
          down |= (s | sBelow) & tiles & (cellsBelow | sBelow);
        }
        if ((right | down) !== 0) {
          if (!out) return 1;
          for (let slot = 2 * y * w; (right | down) !== 0; slot += 2, right >>>= 3, down >>>= 3) {
            if (right & 1) out[count++] = slot;
            if (down & 1) out[count++] = slot + 1;
          }
        }
        cells = cellsBelow;
      }
      if (out) out.length = count;
      return count;
    }
    isValidMove(a, b) {
      if (a > b) { const t = a; a = b; b = t; }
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
      if (a > b) { const t = a; a = b; b = t; }
      if (!this.isValidMove(a, b)) throw new Error('invalid move (' + a + ', ' + b + ')');
      const res = { waves: 0, tilesCleared: 0, obstacleHits: 0, specialsCreated: 0, specialsTriggered: 0 };
      this.movesLeft--; this.movesUsed++;
      if (this.special[a] !== NONE || this.special[b] !== NONE) {
        this._activation(a, b, res);
        this._cascade(-1, -1, res);
      } else {
        const t = this.color[a]; this.color[a] = this.color[b]; this.color[b] = t;
        this._cascade(a, b, res);
      }
      this.totalWaves += res.waves; this.totalTilesCleared += res.tilesCleared;
      this.totalSpecialsCreated += res.specialsCreated; this.totalSpecialsTriggered += res.specialsTriggered;
      if (this.goalsDone()) this.status = WON;
      else if (this.movesLeft <= 0) this.status = LOST;
      else if (!this._canPack() || !this._scanMoves(null)) this._ensurePlayable(); // still packed from the last _findGroups
      return res;
    }

    // ----------------------------------------------------------- resolution
    _cascade(swapA, swapB, res) {
      for (;;) {
        const groups = this._findGroups();
        if (!groups) return;
        this._wave(groups, swapA, swapB, res);
        swapA = swapB = -1;                              // the swapped cells only count in the first wave
        if (res.waves > 1000) throw new Error('cascade did not settle');
      }
    }

    // Fills work.groups, ordered by their smallest cell, and returns how many there are. The cells of
    // a group are groupCells[first .. first + count), ascending.
    _findGroups() {
      const w = this.w, h = this.h, W = workFor(this), { runs, groups, groupCells: cells, low, high } = W, packed = this._canPack();
      let rowsWithRun = 0, columnsWithRun = 0;
      if (packed) {
        this._packRows();
        for (let r = 2; r < h + 2; r++) {
          const a = low[r], b = high[r];
          if ((a & a >>> 3 & a >>> 6 | b & b >>> 3 & b >>> 6) !== 0) rowsWithRun |= 1 << r - 2;
          columnsWithRun |= a & low[r + 1] & low[r + 2] | b & high[r + 1] & high[r + 2];
        }
        if (!rowsWithRun && !columnsWithRun) return 0;   // every cascade ends here
      }
      let nRuns = 0;
      for (let y = 0; y < h; y++) if (!packed || rowsWithRun >>> y & 1) nRuns = this._addRuns(nRuns, true, y);
      const firstVertical = nRuns;
      for (let x = 0; x < w; x++) if (!packed || columnsWithRun >>> 3 * x & 7) nRuns = this._addRuns(nRuns, false, x);

      const find = r => { while (runs[r].parent !== r) { runs[r].parent = runs[runs[r].parent].parent; r = runs[r].parent; } return r; };
      for (let k = firstVertical; k < nRuns; k++) {      // only a horizontal and a vertical run can share a cell
        for (let j = 0; j < firstVertical; j++) {
          const v = runs[k], u = runs[j];
          if (v.line < u.from || v.line >= u.from + u.length || u.line < v.from || u.line >= v.from + v.length) continue;
          const ra = find(j), rb = find(k);
          if (ra !== rb) runs[Math.max(ra, rb)].parent = Math.min(ra, rb);
        }
      }

      let used = 0, nGroups = 0;
      for (let id = 0; id < nRuns; id++) {
        if (runs[id].parent !== id) continue;
        const g = groups[nGroups], first = used;
        let inter = -1, hasH = false, hasV = false, maxLen = 0, fourHorizontal = false;
        for (let r = id; r < nRuns; r++) {
          if (find(r) !== id) continue;
          const { horizontal, line, from, length } = runs[r];
          for (let j = from; j < from + length; j++) {
            const cell = horizontal ? line * w + j : j * w + line;
            let at = used;
            while (at > first && cells[at - 1] > cell) at--;
            if (at > first && cells[at - 1] === cell) {  // already there: two runs cross here
              if (inter < 0 || cell < inter) inter = cell;
              continue;
            }
            for (let m = used; m > at; m--) cells[m] = cells[m - 1];
            cells[at] = cell;
            used++;
          }
          if (horizontal) hasH = true; else hasV = true;
          if (length > maxLen) maxLen = length;
          if (length === 4) fourHorizontal = horizontal;
        }
        g.first = first; g.count = used - first; g.inter = inter; g.color = this.color[cells[first]];
        g.special = maxLen >= 5 ? COLOR_BOMB : hasH && hasV ? BOMB : maxLen === 4 ? (fourHorizontal ? ROCKET_V : ROCKET_H) : NONE;
        let slot = nGroups++;
        for (; slot > 0 && cells[groups[slot - 1].first] > cells[first]; slot--) groups[slot] = groups[slot - 1];
        groups[slot] = g;
      }
      return nGroups;
    }

    // Adds the runs of one row or column and returns the new number of runs.
    _addRuns(count, horizontal, line) {
      const color = this.color, runs = work.runs, w = this.w;
      const start = horizontal ? line * w : line, step = horizontal ? 1 : w, length = horizontal ? w : this.h;
      let from = 0;
      while (from < length) {
        const c = color[start + from * step];
        let to = from + 1;
        while (to < length && color[start + to * step] === c) to++;
        if (c >= 0 && to - from >= 3) {
          const run = runs[count];
          run.horizontal = horizontal; run.line = line; run.from = from; run.length = to - from; run.parent = count++;
        }
        from = to;
      }
      return count;
    }

    _anchor(g, swapA, swapB) {
      const cells = work.groupCells, first = g.first, end = first + g.count, w = this.w;
      if (swapA >= 0) {
        for (let k = first; k < end; k++) if (cells[k] === swapA) return swapA;
        for (let k = first; k < end; k++) if (cells[k] === swapB) return swapB;
      }
      if (g.special === BOMB) return g.inter;
      // the first cell of the lowest row: the cells are ascending, so walk back from the last one
      let k = end - 1;
      const row = Math.floor(cells[k] / w);
      while (k > first && Math.floor(cells[k - 1] / w) === row) k--;
      return cells[k];
    }

    _startWave() {
      const W = workFor(this);
      W.hit.fill(0); W.triggered.fill(0);
      W.hitCount = W.queueCount = 0;
      return W;
    }
    _hit(i) {
      const W = work;
      if (this.kind[i] === VOID || W.hit[i]) return;
      W.hit[i] = 1; W.hits[W.hitCount++] = i;
    }
    _trigger(i) {
      const W = work;
      if (this.special[i] === NONE || W.triggered[i]) return;
      W.triggered[i] = 1; W.queue[W.queueCount++] = i;
    }
    // Hits and triggers every cell of a rectangle (both ends included), cut to the board.
    _hitArea(x0, y0, x1, y1) {
      x0 = Math.max(0, x0); x1 = Math.min(this.w - 1, x1); y1 = Math.min(this.h - 1, y1);
      for (let y = Math.max(0, y0); y <= y1; y++)
        for (let i = y * this.w + x0; i <= y * this.w + x1; i++) { this._hit(i); this._trigger(i); }
    }
    _hitColor(c) {
      if (c >= 0) for (let i = 0; i < this.n; i++) if (this.color[i] === c) { this._hit(i); this._trigger(i); }
    }

    _mostCommonColor() {
      const counts = new Array(this.numColors).fill(0);
      for (let i = 0; i < this.n; i++) { const c = this.color[i]; if (c >= 0) counts[c]++; }
      let best = -1, bestN = 0;
      for (let c = 0; c < this.numColors; c++) if (counts[c] > bestN) { best = c; bestN = counts[c]; }
      return best;
    }

    _runTriggers(W, res) {
      const w = this.w, h = this.h;
      for (let head = 0; head < W.queueCount; head++) {
        const c = W.queue[head], s = this.special[c], y = Math.floor(c / w), x = c % w;
        res.specialsTriggered++;
        if (s === ROCKET_H) this._hitArea(0, y, w - 1, y);
        else if (s === ROCKET_V) this._hitArea(x, 0, x, h - 1);
        else if (s === BOMB) this._hitArea(x - 1, y - 1, x + 1, y + 1);
        else { this._hit(c); this._hitColor(this._mostCommonColor()); }
      }
    }

    // the area of two swapped rockets or bombs, centered on cell b
    _hitCombo(sa, sb, b) {
      const w = this.w, h = this.h, y = Math.floor(b / w), x = b % w;
      if (sa === BOMB && sb === BOMB) { this._hitArea(x - 2, y - 2, x + 2, y + 2); return; }
      const reach = sa === BOMB || sb === BOMB ? 1 : 0;
      this._hitArea(0, y - reach, w - 1, y + reach);
      this._hitArea(x - reach, 0, x + reach, h - 1);
    }

    // A cell is hit at most once per wave and its hit does not depend on other cells, so the index
    // order of RULES.md §6 gives the same result as the order of the list.
    _applyHits(W, res) {
      const { kind, color, special, hp, ice } = this;
      for (let k = 0; k < W.hitCount; k++) {
        const i = W.hits[k], what = kind[i];
        if (what === BOX || what === STONE) {
          res.obstacleHits++;
          hp[i]--;
          if (hp[i] <= 0) {
            if (what === BOX) this.boxesDestroyed++; else this.stonesDestroyed++;
            kind[i] = EMPTY; hp[i] = 0;
          }
        } else {
          if (what === TILE) {
            const col = color[i];
            if (col >= 0) this.cleared[col]++;
            kind[i] = EMPTY; color[i] = -1; special[i] = NONE;
            res.tilesCleared++;
          }
          if (ice[i] > 0) { ice[i]--; if (ice[i] === 0) this.iceCleared++; }
        }
      }
    }

    _hitObstacle(i) { const k = this.kind[i]; if (k === BOX || k === STONE) this._hit(i); }

    _wave(nGroups, swapA, swapB, res) {
      const w = this.w, n = this.n, W = this._startWave(), { groups, groupCells: cells } = W;
      for (let k = 0; k < nGroups; k++) {
        const g = groups[k];
        g.anchor = g.special !== NONE ? this._anchor(g, swapA, swapB) : -1;
        for (let j = g.first; j < g.first + g.count; j++) { this._hit(cells[j]); this._trigger(cells[j]); }
      }
      this._runTriggers(W, res);
      for (let k = 0; k < nGroups; k++) {
        const g = groups[k];
        for (let j = g.first; j < g.first + g.count; j++) {
          const c = cells[j], x = c % w;
          if (c >= w) this._hitObstacle(c - w);
          if (x > 0) this._hitObstacle(c - 1);
          if (x < w - 1) this._hitObstacle(c + 1);
          if (c + w < n) this._hitObstacle(c + w);
        }
      }
      this._applyHits(W, res);
      for (let k = 0; k < nGroups; k++) {
        const { special, anchor, color } = groups[k];
        if (special === NONE) continue;
        this.kind[anchor] = TILE;
        this.color[anchor] = special === COLOR_BOMB ? -1 : color;
        this.special[anchor] = special;
        res.specialsCreated++;
      }
      this._gravityRefill();
      res.waves++;
      this._report(W, nGroups, res);
    }

    _activation(a, b, res) {
      const n = this.n, color = this.color, special = this.special, W = this._startWave();
      const sa = special[a], sb = special[b];
      if (sa !== NONE && sb !== NONE) {
        if (sa === COLOR_BOMB && sb === COLOR_BOMB) {
          W.triggered[a] = W.triggered[b] = 1;
          res.specialsTriggered += 2;
          this._hitArea(0, 0, this.w - 1, this.h - 1);
        } else if (sa === COLOR_BOMB || sb === COLOR_BOMB) {
          const cb = sa === COLOR_BOMB ? a : b, other = cb === a ? b : a;
          const c = color[other], t = special[other];
          W.triggered[cb] = 1; res.specialsTriggered++;
          this._hit(cb);
          this._trigger(other);
          for (let i = 0; i < n; i++) {
            if (i === a || i === b || color[i] !== c) continue;
            if (special[i] === NONE) special[i] = t;
            this._trigger(i);
          }
        } else {
          W.triggered[a] = W.triggered[b] = 1;
          res.specialsTriggered += 2;
          this._hit(a); this._hit(b);
          this._hitCombo(sa, sb, b);
        }
      } else {
        const sCell = sa !== NONE ? a : b, other = sCell === a ? b : a;
        const t = color[a]; color[a] = color[b]; color[b] = t;
        special[a] = sb; special[b] = sa;
        if (special[other] === COLOR_BOMB) {
          W.triggered[other] = 1; res.specialsTriggered++;
          this._hit(other);
          this._hitColor(color[sCell]);
        } else {
          this._trigger(other);
        }
      }
      this._runTriggers(W, res);
      this._applyHits(W, res);
      this._gravityRefill();
      res.waves++;
      this._report(W, 0, res);
    }

    _report(W, nGroups, res) {
      if (!this.waveListener) return;
      const hits = Array.from(W.hits.subarray(0, W.hitCount)).sort((p, q) => p - q);
      const created = W.groups.slice(0, nGroups).filter(g => g.special !== NONE).map(g => g.anchor);
      this.waveListener({ index: res.waves - 1, hits, created, board: this.snapshot() });
    }

    _gravityRefill() {
      const { kind, color, special, w, n } = this;
      for (let x = 0; x < w; x++) {
        // Walk up the column. Every cell between free and i is empty or void; the next tile drops to free.
        let free = n - w + x;
        for (let i = free; i >= 0; i -= w) {
          const k = kind[i];
          if (k === TILE) {
            while (kind[free] === VOID) free -= w;
            if (free !== i) {
              kind[free] = TILE; color[free] = color[i]; special[free] = special[i];
              kind[i] = EMPTY; color[i] = -1; special[i] = NONE;
            }
            free -= w;
          } else if (k === BOX || k === STONE) {
            free = i - w;                                // nothing falls through a blocker
          }
        }
        // What is left above the first blocker is refilled, from the lowest cell up.
        for (let i = free; i >= 0; i -= w) {
          if (kind[i] === VOID) continue;
          kind[i] = TILE; color[i] = this.rng.nextInt(this.numColors); special[i] = NONE;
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
      const pos = [];
      for (let i = 0; i < this.n; i++) if (this.kind[i] === TILE && this.special[i] === NONE) pos.push(i);
      for (let attempt = 0; attempt < 100; attempt++) {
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
  // The board an agent simulates on is reused; the state it is given is never changed.
  function startSim(agent, st) {
    if (agent.sim && agent.sim.sameShape(st)) agent.sim.copyFrom(st); else agent.sim = st.clone();
    return agent.sim;
  }
  function playSlot(st, slot) { const a = slot >> 1; return st.applyMove(a, a + (slot & 1 ? st.w : 1)); }

  class RandomAgent {
    constructor(seed) { this.name = 'random'; this.rng = new Rng(seed); this.moves = []; }
    choose(st) { const count = st._moveSlots(this.moves); return st._moveOf(this.moves[this.rng.nextInt(count)]); }
  }

  function greedyScore(goals, before, sim, res) {
    let score = 0;
    for (let k = 0; k < goals.length; k++) {
      const target = goals[k].target, p0 = Math.min(before[k], target), p1 = Math.min(sim.progress(k), target);
      score += Math.floor((p1 - p0) * 10000 / target);
    }
    if (sim.status === WON) score += 1000000;
    return score + res.specialsCreated * 50 + res.tilesCleared;
  }

  class GreedyAgent {
    constructor(seed) { this.name = 'greedy'; this.rng = new Rng(seed); this.moves = []; this.sim = null; }
    choose(st) {
      const count = st._moveSlots(this.moves), det = new Rng(this.rng.nextU64()), before = st.goalProgress();
      let best = -Infinity, bestMoves = [];
      for (let k = 0; k < count; k++) {
        const m = this.moves[k], sim = startSim(this, st);
        sim.rng.copyFrom(det);
        const res = playSlot(sim, m);
        const s = greedyScore(st.goals, before, sim, res);
        if (s > best) { best = s; bestMoves = [m]; } else if (s === best) bestMoves.push(m);
      }
      return st._moveOf(bestMoves[this.rng.nextInt(bestMoves.length)]);
    }
  }

  class Node {
    constructor(move, parent) {
      this.move = move; this.parent = parent; this.firstChild = null; this.nextSibling = null; this.visits = 0; this.total = 0;
    }
  }

  class MctsAgent {
    constructor(seed, iterations = 200, rolloutDepth = 3, exploration = 0.7) {
      this.name = 'mcts' + iterations; this.rng = new Rng(seed);
      this.iterations = iterations; this.rolloutDepth = rolloutDepth; this.c = exploration;
      this.sim = null;
      this.childOf = []; // the current node's child per move; empty between uses
    }
    choose(st) {
      const rootMoves = [], moves = [], untried = [], childOf = this.childOf, rng = this.rng;
      st._moveSlots(rootMoves);
      if (rootMoves.length === 1) return st._moveOf(rootMoves[0]);
      while (childOf.length < 2 * st.n) childOf.push(null);
      const setChildren = node => { for (let c = node.firstChild; c; c = c.nextSibling) childOf[c.move] = c; };
      const clearChildren = node => { for (let c = node.firstChild; c; c = c.nextSibling) childOf[c.move] = null; };
      const root = new Node(-1, null);
      for (let it = 0; it < this.iterations; it++) {
        const sim = startSim(this, st);
        sim.rng.seedFrom(rng);
        let node = root;
        while (sim.status === PLAYING) {
          const avail = node === root ? rootMoves : moves;
          if (node !== root) sim._moveSlots(moves);
          setChildren(node);
          untried.length = 0;
          for (let k = 0; k < avail.length; k++) if (childOf[avail[k]] === null) untried.push(avail[k]);
          let next = null;
          const expand = untried.length > 0;
          if (expand) {
            next = new Node(untried[rng.nextInt(untried.length)], node);
          } else {
            const logN = Math.log(node.visits);
            let bestV = -1;
            for (let k = 0; k < avail.length; k++) {
              const ch = childOf[avail[k]];
              const v = ch.total / ch.visits + this.c * Math.sqrt(logN / ch.visits);
              if (v > bestV) { bestV = v; next = ch; }
            }
          }
          clearChildren(node);
          if (expand) { next.nextSibling = node.firstChild; node.firstChild = next; }
          playSlot(sim, next.move);
          node = next;
          if (expand) break;
        }
        for (let d = 0; sim.status === PLAYING && d < this.rolloutDepth; d++) {
          const count = sim._moveSlots(moves);
          playSlot(sim, moves[rng.nextInt(count)]);
        }
        const r = sim.status === WON ? 0.6 + 0.4 * sim.movesLeft / st.movesTotal : 0.6 * sim.progressFraction();
        for (let x = node; x; x = x.parent) { x.visits++; x.total += r; }
      }
      let best = null;
      setChildren(root);
      for (const m of rootMoves) {
        const ch = childOf[m];
        if (!ch) continue;
        if (!best || ch.visits > best.visits || (ch.visits === best.visits && ch.total > best.total)) best = ch;
      }
      clearChildren(root);
      return st._moveOf(best.move);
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
