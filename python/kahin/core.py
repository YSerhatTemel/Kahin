"""Kâhin match-3 rules: Python reference implementation of docs/RULES.md.

Mirrors csharp/Kahin.Core/GameState.cs method by method, so the two can be
compared side by side. Invariant kept everywhere: color[i] >= 0 exactly when
cell i holds a tile that is not a color bomb, so color[i] is also the cell's
match color.
"""

import json
from collections import deque

from .rng import Rng

# Cell kinds
VOID, EMPTY, TILE, BOX, STONE = 0, 1, 2, 3, 4
# Specials
NONE, ROCKET_H, ROCKET_V, BOMB, COLOR_BOMB = 0, 1, 2, 3, 4
# Game status
PLAYING, WON, LOST, STUCK = 0, 1, 2, 3
STATUS_NAMES = ("playing", "won", "lost", "stuck")
GOAL_TYPES = ("color", "box", "stone", "ice")

_SPECIAL_CHARS = "-hvb"  # NONE, ROCKET_H, ROCKET_V, BOMB
_ROCKETS = (ROCKET_H, ROCKET_V)
MAX_SHUFFLE_ATTEMPTS = 100
MAX_WAVES_PER_MOVE = 1000


class GoalSpec:
    """A goal as written in a level file; count 0 means 'all on the board'."""

    __slots__ = ("type", "color", "count")

    def __init__(self, type_, color=-1, count=0):
        if type_ not in GOAL_TYPES:
            raise ValueError(f"unknown goal type {type_!r}")
        self.type = type_
        self.color = color
        self.count = count

    def to_dict(self):
        d = {"type": self.type}
        if self.type == "color":
            d["color"] = self.color
        if self.count:
            d["count"] = self.count
        return d


class Goal:
    """A goal with its resolved target."""

    __slots__ = ("type", "color", "target")

    def __init__(self, type_, color, target):
        self.type = type_
        self.color = color
        self.target = target


class Level:
    __slots__ = ("id", "name", "width", "height", "colors", "moves", "grid", "goals")

    def __init__(self, id, name, width, height, colors, moves, grid, goals):
        self.id = id
        self.name = name
        self.width = width
        self.height = height
        self.colors = colors
        self.moves = moves
        self.grid = list(grid)
        self.goals = list(goals)
        self.validate()

    @staticmethod
    def from_dict(d):
        goals = [GoalSpec(g["type"], g.get("color", -1), g.get("count", 0)) for g in d["goals"]]
        return Level(d["id"], d.get("name", d["id"]), d["width"], d["height"], d["colors"],
                     d["moves"], d["grid"], goals)

    @staticmethod
    def load(path):
        with open(path, encoding="utf-8") as f:
            return Level.from_dict(json.load(f))

    def to_dict(self):
        return {"id": self.id, "name": self.name, "width": self.width, "height": self.height,
                "colors": self.colors, "moves": self.moves, "grid": self.grid,
                "goals": [g.to_dict() for g in self.goals]}

    def validate(self):
        if not (3 <= self.width <= 10 and 3 <= self.height <= 10):
            raise ValueError(f"{self.id}: board size must be 3..10")
        if not (3 <= self.colors <= 6):
            raise ValueError(f"{self.id}: colors must be 3..6")
        if self.moves < 1:
            raise ValueError(f"{self.id}: moves must be >= 1")
        if len(self.grid) != self.height or any(len(r) != self.width for r in self.grid):
            raise ValueError(f"{self.id}: grid does not match width/height")
        for row in self.grid:
            for ch in row:
                if ch not in ".#BSID":
                    raise ValueError(f"{self.id}: bad grid character {ch!r}")
        if not self.goals:
            raise ValueError(f"{self.id}: at least one goal is needed")
        for g in self.goals:
            if g.type == "color" and not (0 <= g.color < self.colors and g.count > 0):
                raise ValueError(f"{self.id}: color goal needs a valid color and a count")


class MoveResult:
    __slots__ = ("waves", "tiles_cleared", "obstacle_hits", "specials_created", "specials_triggered")

    def __init__(self):
        self.waves = 0
        self.tiles_cleared = 0
        self.obstacle_hits = 0
        self.specials_created = 0
        self.specials_triggered = 0

    def to_list(self):
        return [self.waves, self.tiles_cleared, self.obstacle_hits,
                self.specials_created, self.specials_triggered]


class _Group:
    __slots__ = ("cells", "cell_set", "color", "has_h", "has_v", "max_len", "four_horizontal", "inter")


class GameState:
    def __init__(self, width, height, num_colors, rng):
        self.w = width
        self.h = height
        self.n = width * height
        self.num_colors = num_colors
        self.rng = rng
        n = self.n
        self.kind = [VOID] * n
        self.color = [-1] * n
        self.special = [NONE] * n
        self.hp = [0] * n
        self.ice = [0] * n
        self.goals = []
        self.moves_total = 0
        self.moves_left = 0
        self.moves_used = 0
        self.status = PLAYING
        # goal counters
        self.cleared = [0] * 6
        self.boxes_destroyed = 0
        self.stones_destroyed = 0
        self.ice_cleared = 0
        # statistics
        self.total_waves = 0
        self.total_tiles_cleared = 0
        self.total_specials_created = 0
        self.total_specials_triggered = 0
        self.shuffles = 0

    # ------------------------------------------------------------------ setup

    @staticmethod
    def from_level(level, seed):
        st = GameState(level.width, level.height, level.colors, Rng(seed))
        st.moves_total = st.moves_left = level.moves
        w = level.width
        for y, row in enumerate(level.grid):
            for x, ch in enumerate(row):
                i = y * w + x
                if ch == "#":
                    st.kind[i] = VOID
                elif ch == "B":
                    st.kind[i] = BOX
                    st.hp[i] = 1
                elif ch == "S":
                    st.kind[i] = STONE
                    st.hp[i] = 2
                else:
                    st.kind[i] = TILE
                    st.ice[i] = 0 if ch == "." else (1 if ch == "I" else 2)
        st._fill_no_match([i for i in range(st.n) if st.kind[i] == TILE])
        st._resolve_goals(level.goals)
        st._ensure_playable()
        return st

    @staticmethod
    def from_snapshot(snapshot, num_colors, seed, moves_left, goal_specs):
        rows = snapshot.split("/")
        cells = [r.split(",") for r in rows]
        h = len(cells)
        w = len(cells[0])
        st = GameState(w, h, num_colors, Rng(seed))
        st.moves_total = st.moves_left = moves_left
        for y, row in enumerate(cells):
            if len(row) != w:
                raise ValueError("snapshot rows differ in length")
            for x, tok in enumerate(row):
                if len(tok) != 3 or tok[2] not in "012":
                    raise ValueError(f"bad snapshot cell {tok!r}")
                i = y * w + x
                st.ice[i] = int(tok[2])
                c0, c1 = tok[0], tok[1]
                if c0 == "#":
                    st.kind[i] = VOID
                elif c0 == ".":
                    st.kind[i] = EMPTY
                elif c0 == "B":
                    st.kind[i] = BOX
                    st.hp[i] = int(c1)
                elif c0 == "S":
                    st.kind[i] = STONE
                    st.hp[i] = int(c1)
                elif c0 == "*":
                    st.kind[i] = TILE
                    st.special[i] = COLOR_BOMB
                elif c0.isdigit() and c1 in _SPECIAL_CHARS:
                    if int(c0) >= num_colors:
                        raise ValueError(f"color {c0} out of range")
                    st.kind[i] = TILE
                    st.color[i] = int(c0)
                    st.special[i] = _SPECIAL_CHARS.index(c1)
                else:
                    raise ValueError(f"bad snapshot cell {tok!r}")
        st._resolve_goals(goal_specs)
        return st

    def _resolve_goals(self, goal_specs):
        self.goals = []
        for g in goal_specs:
            if g.type == "color":
                target = g.count
            elif g.type == "box":
                target = g.count or sum(1 for k in self.kind if k == BOX)
            elif g.type == "stone":
                target = g.count or sum(1 for k in self.kind if k == STONE)
            else:
                target = g.count or sum(1 for v in self.ice if v > 0)
            if target <= 0:
                raise ValueError(f"goal {g.type} has nothing to collect")
            self.goals.append(Goal(g.type, g.color, target))

    def clone(self):
        st = GameState.__new__(GameState)
        st.w, st.h, st.n, st.num_colors = self.w, self.h, self.n, self.num_colors
        st.rng = self.rng.clone()
        st.kind = self.kind[:]
        st.color = self.color[:]
        st.special = self.special[:]
        st.hp = self.hp[:]
        st.ice = self.ice[:]
        st.goals = self.goals  # goals never change after setup
        st.moves_total, st.moves_left, st.moves_used = self.moves_total, self.moves_left, self.moves_used
        st.status = self.status
        st.cleared = self.cleared[:]
        st.boxes_destroyed, st.stones_destroyed, st.ice_cleared = (
            self.boxes_destroyed, self.stones_destroyed, self.ice_cleared)
        st.total_waves = self.total_waves
        st.total_tiles_cleared = self.total_tiles_cleared
        st.total_specials_created = self.total_specials_created
        st.total_specials_triggered = self.total_specials_triggered
        st.shuffles = self.shuffles
        return st

    # ------------------------------------------------------------------ goals

    def goal_progress(self):
        out = []
        for g in self.goals:
            if g.type == "color":
                out.append(self.cleared[g.color])
            elif g.type == "box":
                out.append(self.boxes_destroyed)
            elif g.type == "stone":
                out.append(self.stones_destroyed)
            else:
                out.append(self.ice_cleared)
        return out

    def goals_done(self):
        return all(p >= g.target for p, g in zip(self.goal_progress(), self.goals))

    def progress_fraction(self):
        prog = self.goal_progress()
        total = 0.0
        for p, g in zip(prog, self.goals):
            total += min(p, g.target) / g.target
        return total / len(self.goals)

    # ------------------------------------------------------------------ moves

    def valid_moves(self):
        out = []
        w, n, kind = self.w, self.n, self.kind
        for i in range(n):
            if kind[i] != TILE:
                continue
            if i % w != w - 1 and self._valid_pair(i, i + 1):
                out.append((i, i + 1))
            if i + w < n and self._valid_pair(i, i + w):
                out.append((i, i + w))
        return out

    def has_valid_move(self):
        w, n, kind = self.w, self.n, self.kind
        for i in range(n):
            if kind[i] != TILE:
                continue
            if i % w != w - 1 and self._valid_pair(i, i + 1):
                return True
            if i + w < n and self._valid_pair(i, i + w):
                return True
        return False

    def is_valid_move(self, a, b):
        if a > b:
            a, b = b, a
        if a < 0 or b >= self.n:
            return False
        adjacent = (b == a + 1 and a % self.w != self.w - 1) or b == a + self.w
        return adjacent and self._valid_pair(a, b)

    def _valid_pair(self, a, b):
        if self.kind[a] != TILE or self.kind[b] != TILE:
            return False
        if self.special[a] != NONE or self.special[b] != NONE:
            return True
        ca, cb = self.color[a], self.color[b]
        if ca == cb:
            return False
        self.color[a], self.color[b] = cb, ca
        ok = self._line_at(a) or self._line_at(b)
        self.color[a], self.color[b] = ca, cb
        return ok

    def _line_at(self, i):
        color = self.color
        c = color[i]
        if c < 0:
            return False
        w, n = self.w, self.n
        x = i % w
        cnt = 1
        j, xx = i - 1, x - 1
        while xx >= 0 and color[j] == c:
            cnt += 1
            j -= 1
            xx -= 1
        j, xx = i + 1, x + 1
        while xx < w and color[j] == c:
            cnt += 1
            j += 1
            xx += 1
        if cnt >= 3:
            return True
        cnt = 1
        j = i - w
        while j >= 0 and color[j] == c:
            cnt += 1
            j -= w
        j = i + w
        while j < n and color[j] == c:
            cnt += 1
            j += w
        return cnt >= 3

    def has_any_match(self):
        color, w, n = self.color, self.w, self.n
        for i in range(n):
            c = color[i]
            if c < 0:
                continue
            if i % w <= w - 3 and color[i + 1] == c and color[i + 2] == c:
                return True
            if i + 2 * w < n and color[i + w] == c and color[i + 2 * w] == c:
                return True
        return False

    def apply_move(self, a, b):
        if self.status != PLAYING:
            raise ValueError("the level is over")
        if a > b:
            a, b = b, a
        if not self.is_valid_move(a, b):
            raise ValueError(f"invalid move ({a}, {b})")
        res = MoveResult()
        self.moves_left -= 1
        self.moves_used += 1
        if self.special[a] != NONE or self.special[b] != NONE:
            self._activation(a, b, res)
            self._cascade(None, res)
        else:
            self.color[a], self.color[b] = self.color[b], self.color[a]
            self._cascade((a, b), res)
        self.total_waves += res.waves
        self.total_tiles_cleared += res.tiles_cleared
        self.total_specials_created += res.specials_created
        self.total_specials_triggered += res.specials_triggered
        if self.goals_done():
            self.status = WON
        elif self.moves_left <= 0:
            self.status = LOST
        else:
            self._ensure_playable()
        return res

    # ------------------------------------------------------------- resolution

    def _cascade(self, swap_cells, res):
        first = True
        while True:
            groups = self._find_groups()
            if not groups:
                return
            self._wave(groups, swap_cells if first else None, res)
            first = False
            if res.waves > MAX_WAVES_PER_MOVE:
                raise RuntimeError("cascade did not settle")

    def _find_groups(self):
        w, h, color = self.w, self.h, self.color
        runs = []  # (cells, horizontal)
        for y in range(h):
            base = y * w
            x = 0
            while x < w:
                c = color[base + x]
                if c < 0:
                    x += 1
                    continue
                x2 = x + 1
                while x2 < w and color[base + x2] == c:
                    x2 += 1
                if x2 - x >= 3:
                    runs.append(([base + k for k in range(x, x2)], True))
                x = x2
        for x in range(w):
            y = 0
            while y < h:
                c = color[y * w + x]
                if c < 0:
                    y += 1
                    continue
                y2 = y + 1
                while y2 < h and color[y2 * w + x] == c:
                    y2 += 1
                if y2 - y >= 3:
                    runs.append(([k * w + x for k in range(y, y2)], False))
                y = y2
        if not runs:
            return []
        parent = list(range(len(runs)))

        def find(r):
            while parent[r] != r:
                parent[r] = parent[parent[r]]
                r = parent[r]
            return r

        owner = {}
        for r_idx, (cells, _) in enumerate(runs):
            for c in cells:
                o = owner.get(c)
                if o is None:
                    owner[c] = r_idx
                else:
                    ra, rb = find(o), find(r_idx)
                    if ra != rb:
                        parent[max(ra, rb)] = min(ra, rb)
        by_root = {}
        for r_idx in range(len(runs)):
            by_root.setdefault(find(r_idx), []).append(r_idx)
        groups = []
        for run_ids in by_root.values():
            g = _Group()
            cell_set, hcells, vcells = set(), set(), set()
            g.has_h = g.has_v = False
            g.max_len = 0
            g.four_horizontal = False
            for r_idx in run_ids:
                cells, horizontal = runs[r_idx]
                cell_set.update(cells)
                if horizontal:
                    g.has_h = True
                    hcells.update(cells)
                else:
                    g.has_v = True
                    vcells.update(cells)
                if len(cells) > g.max_len:
                    g.max_len = len(cells)
                if len(cells) == 4:
                    g.four_horizontal = horizontal
            g.cells = sorted(cell_set)
            g.cell_set = cell_set
            g.inter = sorted(hcells & vcells)
            g.color = color[g.cells[0]]
            groups.append(g)
        groups.sort(key=lambda gr: gr.cells[0])
        return groups

    @staticmethod
    def _special_for(g):
        if g.max_len >= 5:
            return COLOR_BOMB
        if g.has_h and g.has_v:
            return BOMB
        if g.max_len == 4:
            return ROCKET_V if g.four_horizontal else ROCKET_H
        return NONE

    def _anchor(self, g, special, swap_cells):
        if swap_cells is not None:
            for s in swap_cells:
                if s in g.cell_set:
                    return s
        if special == BOMB:
            return g.inter[0]
        w = self.w
        best = g.cells[0]
        by, bx = divmod(best, w)
        for c in g.cells:
            y, x = divmod(c, w)
            if y > by or (y == by and x < bx):
                best, by, bx = c, y, x
        return best

    def _hit(self, i, hitmark, hitlist):
        if self.kind[i] == VOID or hitmark[i]:
            return
        hitmark[i] = 1
        hitlist.append(i)

    def _most_common_color(self):
        counts = [0] * self.num_colors
        for c in self.color:
            if c >= 0:
                counts[c] += 1
        best, best_n = -1, 0
        for c in range(self.num_colors):
            if counts[c] > best_n:
                best, best_n = c, counts[c]
        return best

    def _area(self, c):
        s = self.special[c]
        w, h, n = self.w, self.h, self.n
        y, x = divmod(c, w)
        if s == ROCKET_H:
            return list(range(y * w, y * w + w))
        if s == ROCKET_V:
            return list(range(x, n, w))
        if s == BOMB:
            return [yy * w + xx
                    for yy in range(max(0, y - 1), min(h, y + 2))
                    for xx in range(max(0, x - 1), min(w, x + 2))]
        if s == COLOR_BOMB:
            col = self._most_common_color()
            cells = [c]
            if col >= 0:
                cells.extend(i for i in range(n) if self.color[i] == col)
            return cells
        return []

    def _combo_area(self, sa, sb, b):
        w, h, n = self.w, self.h, self.n
        y, x = divmod(b, w)
        if sa in _ROCKETS and sb in _ROCKETS:
            rows, cols = [y], [x]
        elif sa == BOMB and sb == BOMB:
            return [yy * w + xx
                    for yy in range(max(0, y - 2), min(h, y + 3))
                    for xx in range(max(0, x - 2), min(w, x + 3))]
        else:  # rocket + bomb
            rows = [r for r in (y - 1, y, y + 1) if 0 <= r < h]
            cols = [c for c in (x - 1, x, x + 1) if 0 <= c < w]
        cells = []
        for r in rows:
            cells.extend(range(r * w, r * w + w))
        for c in cols:
            cells.extend(range(c, n, w))
        return cells

    def _run_triggers(self, queue, triggered, hitmark, hitlist, res):
        kind, special = self.kind, self.special
        while queue:
            c = queue.popleft()
            res.specials_triggered += 1
            for e in self._area(c):
                self._hit(e, hitmark, hitlist)
                if kind[e] == TILE and special[e] != NONE and not triggered[e]:
                    triggered[e] = 1
                    queue.append(e)

    def _apply_hits(self, hitlist, adjlist, res):
        cells = sorted(hitlist + adjlist)
        kind = self.kind
        for i in cells:
            k = kind[i]
            if k == BOX or k == STONE:
                res.obstacle_hits += 1
                self.hp[i] -= 1
                if self.hp[i] <= 0:
                    if k == BOX:
                        self.boxes_destroyed += 1
                    else:
                        self.stones_destroyed += 1
                    kind[i] = EMPTY
                    self.hp[i] = 0
            else:
                if k == TILE:
                    col = self.color[i]
                    if col >= 0:
                        self.cleared[col] += 1
                    kind[i] = EMPTY
                    self.color[i] = -1
                    self.special[i] = NONE
                    res.tiles_cleared += 1
                if self.ice[i] > 0:
                    self.ice[i] -= 1
                    if self.ice[i] == 0:
                        self.ice_cleared += 1

    def _wave(self, groups, swap_cells, res):
        n, w, h = self.n, self.w, self.h
        kind, special = self.kind, self.special
        plans = []
        for g in groups:
            sp = self._special_for(g)
            plans.append((g, sp, self._anchor(g, sp, swap_cells) if sp != NONE else -1))
        hitmark = bytearray(n)
        hitlist = []
        triggered = bytearray(n)
        queue = deque()
        for g in groups:
            for c in g.cells:
                self._hit(c, hitmark, hitlist)
                if special[c] != NONE and not triggered[c]:
                    triggered[c] = 1
                    queue.append(c)
        self._run_triggers(queue, triggered, hitmark, hitlist, res)
        adjmark = bytearray(n)
        adjlist = []
        for g in groups:
            for c in g.cells:
                y, x = divmod(c, w)
                for nb, ok in ((c - w, y > 0), (c - 1, x > 0), (c + 1, x < w - 1), (c + w, y < h - 1)):
                    if ok and (kind[nb] == BOX or kind[nb] == STONE) and not hitmark[nb] and not adjmark[nb]:
                        adjmark[nb] = 1
                        adjlist.append(nb)
        self._apply_hits(hitlist, adjlist, res)
        for g, sp, anchor in plans:
            if sp != NONE:
                kind[anchor] = TILE
                self.color[anchor] = -1 if sp == COLOR_BOMB else g.color
                special[anchor] = sp
                res.specials_created += 1
        self._gravity_refill()
        res.waves += 1

    def _activation(self, a, b, res):
        n = self.n
        kind, color, special = self.kind, self.color, self.special
        hitmark = bytearray(n)
        hitlist = []
        triggered = bytearray(n)
        queue = deque()
        sa, sb = special[a], special[b]
        if sa != NONE and sb != NONE:
            if sa == COLOR_BOMB and sb == COLOR_BOMB:
                triggered[a] = triggered[b] = 1
                res.specials_triggered += 2
                for i in range(n):
                    self._hit(i, hitmark, hitlist)
                    if kind[i] == TILE and special[i] != NONE and not triggered[i]:
                        triggered[i] = 1
                        queue.append(i)
            elif sa == COLOR_BOMB or sb == COLOR_BOMB:
                cb = a if sa == COLOR_BOMB else b
                other = b if cb == a else a
                c, t = color[other], special[other]
                triggered[cb] = 1
                res.specials_triggered += 1
                self._hit(cb, hitmark, hitlist)
                triggered[other] = 1
                queue.append(other)
                for i in range(n):
                    if i == a or i == b:
                        continue
                    if kind[i] == TILE and color[i] == c:
                        if special[i] == NONE:
                            special[i] = t
                        if not triggered[i]:
                            triggered[i] = 1
                            queue.append(i)
            else:
                triggered[a] = triggered[b] = 1
                res.specials_triggered += 2
                self._hit(a, hitmark, hitlist)
                self._hit(b, hitmark, hitlist)
                for e in self._combo_area(sa, sb, b):
                    self._hit(e, hitmark, hitlist)
                    if kind[e] == TILE and special[e] != NONE and not triggered[e]:
                        triggered[e] = 1
                        queue.append(e)
        else:
            s_cell = a if sa != NONE else b
            other = b if s_cell == a else a
            color[a], color[b] = color[b], color[a]
            special[a], special[b] = special[b], special[a]
            if special[other] == COLOR_BOMB:
                c = color[s_cell]
                triggered[other] = 1
                res.specials_triggered += 1
                self._hit(other, hitmark, hitlist)
                for i in range(n):
                    if color[i] == c:
                        self._hit(i, hitmark, hitlist)
                        if special[i] != NONE and not triggered[i]:
                            triggered[i] = 1
                            queue.append(i)
            else:
                triggered[other] = 1
                queue.append(other)
        self._run_triggers(queue, triggered, hitmark, hitlist, res)
        self._apply_hits(hitlist, [], res)
        self._gravity_refill()
        res.waves += 1

    # ----------------------------------------------------- gravity and refill

    def _gravity_refill(self):
        w, h, kind = self.w, self.h, self.kind
        for x in range(w):
            seg = []
            top = True
            for y in range(h + 1):
                if y == h:
                    self._settle(seg, top)
                    break
                i = y * w + x
                k = kind[i]
                if k == BOX or k == STONE:
                    self._settle(seg, top)
                    seg = []
                    top = False
                elif k != VOID:
                    seg.append(i)

    def _settle(self, seg, refill):
        if not seg:
            return
        kind, color, special = self.kind, self.color, self.special
        tiles = [(color[i], special[i]) for i in seg if kind[i] == TILE]
        empties = len(seg) - len(tiles)
        if empties == 0:
            return
        for k, i in enumerate(seg):
            if k < empties:
                kind[i] = EMPTY
                color[i] = -1
                special[i] = NONE
            else:
                kind[i] = TILE
                color[i], special[i] = tiles[k - empties]
        if refill:
            for k in range(empties - 1, -1, -1):
                i = seg[k]
                kind[i] = TILE
                color[i] = self.rng.next_int(self.num_colors)
                special[i] = NONE

    # --------------------------------------------------------- generation

    def _fill_no_match(self, positions):
        color, w = self.color, self.w
        for i in positions:
            x = i % w
            while True:
                c = self.rng.next_int(self.num_colors)
                if x >= 2 and color[i - 1] == c and color[i - 2] == c:
                    continue
                if i >= 2 * w and color[i - w] == c and color[i - 2 * w] == c:
                    continue
                break
            color[i] = c

    def _ensure_playable(self):
        if self.has_valid_move():
            return
        self.shuffles += 1
        for _ in range(MAX_SHUFFLE_ATTEMPTS):
            positions = [i for i in range(self.n) if self.kind[i] == TILE and self.special[i] == NONE]
            for i in positions:
                self.color[i] = -1
            self._fill_no_match(positions)
            if not self.has_any_match() and self.has_valid_move():
                return
        self.status = STUCK

    # ----------------------------------------------------------- snapshots

    def snapshot(self):
        rows = []
        w = self.w
        for y in range(self.h):
            cells = []
            for x in range(w):
                i = y * w + x
                k = self.kind[i]
                if k == VOID:
                    s = "##"
                elif k == EMPTY:
                    s = ".."
                elif k == BOX:
                    s = "B" + str(self.hp[i])
                elif k == STONE:
                    s = "S" + str(self.hp[i])
                elif self.special[i] == COLOR_BOMB:
                    s = "**"
                else:
                    s = str(self.color[i]) + _SPECIAL_CHARS[self.special[i]]
                cells.append(s + str(self.ice[i]))
            rows.append(",".join(cells))
        return "/".join(rows)

    def status_name(self):
        return STATUS_NAMES[self.status]

    def counters(self):
        """All integer counters compared by the golden tests."""
        return [self.moves_left, self.moves_used, self.status, self.boxes_destroyed,
                self.stones_destroyed, self.ice_cleared, self.total_waves, self.total_tiles_cleared,
                self.total_specials_created, self.total_specials_triggered, self.shuffles] + self.cleared
