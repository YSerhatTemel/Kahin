"""Kâhin match-3 rules: Python reference implementation of docs/RULES.md.

Mirrors csharp/Kahin.Core/GameState*.cs: the same steps under the same names, so
the two can be compared side by side. Invariant kept everywhere: color[i] >= 0
exactly when cell i holds a tile that is not a color bomb, so color[i] is also
the cell's match color.
"""

import functools
import json
import struct
from itertools import compress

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
    """Runs of three or more that share cells; starts as one run."""

    __slots__ = ("cells", "has_h", "has_v", "max_len", "inter")

    def __init__(self, run, horizontal):
        self.cells = set(run)
        self.has_h = horizontal
        self.has_v = not horizontal
        self.max_len = len(run)
        self.inter = set()  # the cells where a horizontal and a vertical run cross

    def join(self, other):
        self.inter |= other.inter | (self.cells & other.cells)
        self.cells |= other.cells
        self.has_h |= other.has_h
        self.has_v |= other.has_v
        self.max_len = max(self.max_len, other.max_len)


# Agents spend most of their time looking for valid moves and matches, so those scans compare the
# whole board at once. The board becomes one big integer with a byte ("lane") per cell, cell 0 in
# the lowest byte; bit c of a lane is set when the cell's match color is c. Shifting by one lane
# moves the board by one column, shifting by w lanes moves it by one row, and "&" keeps the cells
# where two boards have the same color. _valid_pair and _line_at are the plain form of the same
# rules (docs/RULES.md §5); tests/test_core.py checks that both agree.
#
# These tables turn a byte per cell into lanes. -1 (no color) is 255 as a byte.
_COLOR_BIT = bytes(1 << c if c < 8 else 0 for c in range(256))
_HAS_COLOR = bytes(255 if c < 8 else 0 for c in range(256))
_HAS_SPECIAL = bytes(0 if s == NONE else 255 for s in range(256))


def _lanes(cells):
    return int.from_bytes(cells, "little")


class _Shape:
    """Lookup tables for one board size; get them from _shape(w, h), which makes them only once."""

    def __init__(self, w, h):
        n = w * h
        self.signed_bytes = struct.Struct(f"{n}b").pack
        self.has_left = _lanes(bytes(255 if i % w > 0 else 0 for i in range(n)))
        self.has_right = _lanes(bytes(255 if i % w < w - 1 else 0 for i in range(n)))
        self.swaps = [(i, j) for i in range(n) for j in (i + 1, i + w)]
        self.neighbours = [[j for j, ok in ((i - w, i >= w), (i - 1, i % w > 0),
                                            (i + 1, i % w < w - 1), (i + w, i + w < n)) if ok]
                           for i in range(n)]


_shape = functools.lru_cache(maxsize=None)(_Shape)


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
        for p, g in zip(self.goal_progress(), self.goals):
            if p < g.target:
                return False
        return True

    def progress_fraction(self):
        prog = self.goal_progress()
        total = 0.0
        for p, g in zip(prog, self.goals):
            total += min(p, g.target) / g.target
        return total / len(self.goals)

    # ------------------------------------------------------------------ moves

    def valid_moves(self):
        across, down = self._scan_swaps()
        chosen = bytearray(2 * self.n)  # for every cell: the swap to the right, then the swap down
        chosen[::2] = across.to_bytes(self.n, "little")
        chosen[1::2] = down.to_bytes(self.n, "little")
        return list(compress(_shape(self.w, self.h).swaps, chosen))

    def has_valid_move(self):
        return any(self._scan_swaps())

    def _scan_swaps(self):
        """Yields the cells that can swap with their right neighbour, then those that can swap
        with the cell below, as lanes (not 0 = valid)."""
        shape, row = _shape(self.w, self.h), 8 * self.w
        colors = shape.signed_bytes(*self.color)
        here = _lanes(colors.translate(_COLOR_BIT))
        tiles = _lanes(colors.translate(_HAS_COLOR))
        special = 0
        if any(self.special):
            special = _lanes(bytes(self.special).translate(_HAS_SPECIAL))
            tiles |= special  # color bombs have no color
        left, right = (here << 8) & shape.has_left, (here >> 8) & shape.has_right
        up, below = here << row, here >> row
        # for every cell, the colors that two of its neighbours already line up
        left2, right2 = left & left << 8, right & right >> 8
        up2, below2 = up & up << row, below & below >> row
        in_row = left2 | right2 | left & right
        in_column = up2 | below2 | up & below
        # Two tiles of different colors: one of them needs a line in its new cell, without the
        # cell it came from. A special tile can be swapped with any tile.
        lines = (here ^ right) & (right & (left2 | in_column) | here & (right2 | in_column) >> 8)
        yield (lines | special | special >> 8) & tiles & tiles >> 8 & shape.has_right
        lines = (here ^ below) & (below & (in_row | up2) | here & (in_row | below2) >> row)
        yield (lines | special | special >> row) & tiles & tiles >> row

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
        """The groups of matching cells, ordered by their smallest cell."""
        w, n = self.w, self.n
        shape = _shape(w, self.h)
        here = _lanes(shape.signed_bytes(*self.color).translate(_COLOR_BIT))
        right, below = (here >> 8) & shape.has_right, here >> 8 * w
        groups = []
        # lanes that are not 0 where a cell and the next two in the row (the column) match
        for lanes, step in ((here & right & right >> 8, 1), (here & below & below >> 8 * w, w)):
            if not lanes:
                continue
            starts = list(compress(range(n), lanes.to_bytes(n, "little")))
            for first in starts:
                if first - step in starts:
                    continue  # inside a longer run
                last = first
                while last + step in starts:
                    last += step
                group = _Group(range(first, last + 3 * step, step), step == 1)
                for other in [g for g in groups if not g.cells.isdisjoint(group.cells)]:
                    groups.remove(other)
                    group.join(other)
                groups.append(group)
        groups.sort(key=lambda g: min(g.cells))
        return groups

    @staticmethod
    def _special_for(g):
        if g.max_len >= 5:
            return COLOR_BOMB
        if g.has_h and g.has_v:
            return BOMB
        if g.max_len == 4:
            return ROCKET_V if g.has_h else ROCKET_H
        return NONE

    def _anchor(self, g, special, swap_cells):
        if swap_cells is not None:
            for s in swap_cells:
                if s in g.cells:
                    return s
        if special == BOMB:
            return min(g.inter)
        lowest_row = max(g.cells) // self.w
        return min(c for c in g.cells if c // self.w == lowest_row)

    def _hit(self, cells, hits, triggered, queue):
        """Hits the cells and sets off the specials among them."""
        special = self.special
        hits.update(cells)
        for i in cells:
            if special[i] != NONE and i not in triggered:
                triggered.add(i)
                queue.append(i)

    def _most_common_color(self):
        best = max(range(self.num_colors), key=self.color.count)
        return best if best in self.color else -1

    def _area(self, c):
        s = self.special[c]
        w, h, n = self.w, self.h, self.n
        y, x = divmod(c, w)
        if s == ROCKET_H:
            return range(y * w, y * w + w)
        if s == ROCKET_V:
            return range(x, n, w)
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

    def _run_triggers(self, hits, triggered, queue, res):
        for c in queue:  # first in, first out; the queue grows while specials set off others
            res.specials_triggered += 1
            self._hit(self._area(c), hits, triggered, queue)

    def _apply_hits(self, hits, res):
        kind, ice = self.kind, self.ice
        for i in sorted(hits):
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
            elif k != VOID:
                if k == TILE:
                    col = self.color[i]
                    if col >= 0:
                        self.cleared[col] += 1
                    kind[i] = EMPTY
                    self.color[i] = -1
                    self.special[i] = NONE
                    res.tiles_cleared += 1
                if ice[i] > 0:
                    ice[i] -= 1
                    if ice[i] == 0:
                        self.ice_cleared += 1

    def _wave(self, groups, swap_cells, res):
        kind, neighbours = self.kind, _shape(self.w, self.h).neighbours
        hits, triggered, queue = set(), set(), []
        created = []
        for g in groups:
            sp = self._special_for(g)
            if sp != NONE:
                color = -1 if sp == COLOR_BOMB else self.color[min(g.cells)]
                created.append((self._anchor(g, sp, swap_cells), sp, color))
            self._hit(sorted(g.cells), hits, triggered, queue)
        self._run_triggers(hits, triggered, queue, res)
        for g in groups:
            for c in g.cells:
                for nb in neighbours[c]:
                    if kind[nb] == BOX or kind[nb] == STONE:
                        hits.add(nb)
        self._apply_hits(hits, res)
        for anchor, sp, color in created:
            kind[anchor] = TILE
            self.color[anchor] = color
            self.special[anchor] = sp
            res.specials_created += 1
        self._gravity_refill()
        res.waves += 1

    def _activation(self, a, b, res):
        n = self.n
        kind, color, special = self.kind, self.color, self.special
        hits, triggered, queue = set(), set(), []
        sa, sb = special[a], special[b]
        if sa != NONE and sb != NONE:
            if sa == COLOR_BOMB and sb == COLOR_BOMB:
                triggered.update((a, b))
                res.specials_triggered += 2
                self._hit(range(n), hits, triggered, queue)
            elif sa == COLOR_BOMB or sb == COLOR_BOMB:
                cb = a if sa == COLOR_BOMB else b
                other = b if cb == a else a
                c, t = color[other], special[other]
                triggered.update((cb, other))
                res.specials_triggered += 1
                hits.add(cb)
                queue.append(other)
                for i in range(n):
                    if i == a or i == b:
                        continue
                    if kind[i] == TILE and color[i] == c:
                        if special[i] == NONE:
                            special[i] = t
                        triggered.add(i)
                        queue.append(i)
            else:
                triggered.update((a, b))
                res.specials_triggered += 2
                hits.update((a, b))
                self._hit(self._combo_area(sa, sb, b), hits, triggered, queue)
        else:
            s_cell = a if sa != NONE else b
            other = b if s_cell == a else a
            color[a], color[b] = color[b], color[a]
            special[a], special[b] = special[b], special[a]
            triggered.add(other)
            if special[other] == COLOR_BOMB:
                res.specials_triggered += 1
                hits.add(other)
                c = color[s_cell]
                self._hit([i for i in range(n) if color[i] == c], hits, triggered, queue)
            else:
                queue.append(other)
        self._run_triggers(hits, triggered, queue, res)
        self._apply_hits(hits, res)
        self._gravity_refill()
        res.waves += 1

    # ----------------------------------------------------- gravity and refill

    def _gravity_refill(self):
        w, kind, color, special = self.w, self.kind, self.color, self.special
        for x in range(w):
            column = kind[x::w]
            if EMPTY not in column:
                continue
            # Walk up from the lowest empty cell. Every cell between "free" and i is empty or
            # void; the next tile drops to "free".
            column.reverse()
            free = self.n - w + x - w * column.index(EMPTY)
            for i in range(free, -1, -w):
                k = kind[i]
                if k == TILE:
                    while kind[free] == VOID:
                        free -= w
                    if free != i:
                        kind[free], color[free], special[free] = TILE, color[i], special[i]
                        kind[i], color[i], special[i] = EMPTY, -1, NONE
                    free -= w
                elif k == BOX or k == STONE:
                    free = i - w  # nothing falls through a blocker
            # What is left above the first blocker is refilled, from the lowest cell up.
            for i in range(free, -1, -w):
                if kind[i] != VOID:
                    kind[i], color[i], special[i] = TILE, self.rng.next_int(self.num_colors), NONE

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
