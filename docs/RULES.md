# Kâhin core rules (v0.1)

This file is the contract between the three implementations of the game rules:
the C# core (`csharp/Kahin.Core`, used by Unity and the headless runner), the
Python reference (`python/kahin`) and the JavaScript port (`web/kahin-core.js`,
used by the browser pages). All must produce **bit-identical** boards for the
same level, seed and move list. The golden files in `golden/` are generated from
the Python reference and replayed by the C# and JavaScript tests.

If you change a rule, change it here first, then in all three implementations, then
regenerate the golden files (`python tools/make_golden.py`) and the pages
(`python web/build.py`).

## 1. Board and cells

- The board is `W × H` (3–10 each). Cell index `i = y * W + x`; `x` grows to the
  right, `y` grows **downward** (row 0 is the top row).
- Every cell has a **kind**: `Void` (not part of the board), `Empty`, `Tile`,
  `Box` (1 hit point) or `Stone` (2 hit points).
- A `Tile` has a **color** `0 … C-1` (C = 3–6) and a **special**: `None`,
  `RocketH` (clears its row), `RocketV` (clears its column), `Bomb` (clears the
  3×3 square around it) or `ColorBomb` (no color; color = -1).
- Every non-void cell may carry **ice** (0, 1 or 2 layers). Ice stays in the cell;
  tiles move over it. Boxes and stones never carry ice.
- Box and Stone cells are **blockers**: they do not move and tiles cannot fall
  through them.

A tile's **match color** is its color if it is a `Tile` whose special is not
`ColorBomb`; otherwise -1 (does not match). Rockets and bombs therefore match
like normal tiles of their color.

## 2. Random numbers

One generator (SplitMix64, all arithmetic mod 2^64) drives board generation,
refills and shuffles:

```
next_u64: state += 0x9E3779B97F4A7C15
          z = state
          z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9
          z = (z ^ (z >> 27)) * 0x94D049BB133111EB
          return z ^ (z >> 31)
next_int(n) = (next_u64() >> 32) % n
```

Seeds for runs are derived as `derive(base, k) = SplitMix64(base ^ (k * 0xD1B54A32D192ED03)).next_u64()`
and string ids are hashed with FNV-1a 64 over their UTF-8 bytes.

## 3. Level file

```json
{ "id": "L01", "name": "First steps", "width": 8, "height": 8,
  "colors": 5, "moves": 20,
  "grid": ["........", "..IIII..", "..."],
  "goals": [ { "type": "color", "color": 0, "count": 15 },
             { "type": "ice" } ] }
```

Grid characters: `.` random tile, `#` void, `B` box, `S` stone, `I` random tile
on 1 layer of ice, `D` random tile on 2 layers of ice.

Goal types: `color` (clear `count` tiles of `color`), `box`, `stone`, `ice`
(destroy boxes / destroy stones / fully clear ice cells). For `box`, `stone` and
`ice`, a missing or zero `count` means "all of them on the starting board".

## 4. Board generation

1. Cells are created in index order from the grid. Random tiles get color -1.
2. Random tiles are colored in index order. For each, draw `c = next_int(C)`
   until `c` would **not** complete a line of three with the two cells to the
   left or the two cells above (comparing match colors). This draws again and
   again from the same generator.
3. If the board has no valid move (§5), shuffle (§9).

## 5. Moves

A move swaps two orthogonally adjacent cells `a < b` (index order). It is
**valid** when both cells are `Tile` and either

- at least one of them is special (an **activation move**, §7), or
- both are normal, their colors differ, and after the swap a line of 3+ of the
  same match color passes through `a` or `b` (a **match move**, §6).

Valid moves are listed in this order: for `i = 0 … N-1`, first `(i, i+1)` if
`i` is not in the last column, then `(i, i+W)` if `i` is not in the last row.

Each move costs one move, even if it ends the level.

## 6. Match moves and cascades

After the swap the move is resolved in **waves** until no match is left.

**Finding groups.** Scan rows top to bottom (left to right in each row), then
columns left to right (top to bottom in each column), and record every run of
3+ cells with the same match color. Runs that share a cell are merged into one
group (union-find). Groups are ordered by their smallest cell index; cells in a
group are sorted ascending.

**Special to create**, per group:

| Condition (checked in this order) | Creates |
| --- | --- |
| a run of 5 or more | `ColorBomb` |
| a horizontal and a vertical run (L, T or + shape) | `Bomb` of the group color |
| a run of 4, horizontal | `RocketV` of the group color |
| a run of 4, vertical | `RocketH` of the group color |
| otherwise | nothing |

**Where it appears (anchor).** In the first wave of a match move, the swapped
cell that belongs to the group (`a` is checked before `b`). Otherwise: for a
`Bomb`, the smallest index among cells that are in both a horizontal and a
vertical run; for anything else, the cell with the largest `y`, ties broken by
the smallest `x`.

**One wave:**

1. Decide special and anchor for every group (on the board as it is).
2. Every group cell is **hit**. A special tile in a hit cell is **triggered**
   (queue, first in first out; groups and cells in order).
3. Triggered specials hit their area; specials inside the area are triggered in
   turn (each special at most once per wave):
   - `RocketH`: every cell in its row. `RocketV`: every cell in its column.
   - `Bomb`: the 3×3 square around it (inside the board).
   - `ColorBomb` (triggered by another special): its own cell and every tile
     whose match color is the most common match color on the board at that
     moment (ties: the lowest color).
4. Every Box or Stone next to (up, down, left, right) any group cell is hit.
5. Each cell is hit **at most once per wave**, whatever the reasons. Hits are
   applied in index order:
   - Box / Stone: lose 1 hit point; at 0 the cell becomes `Empty` and counts
     toward its goal.
   - Otherwise: a tile in the cell is removed (its color counts toward color
     goals, specials included; color bombs count for nothing), then 1 layer of
     ice is removed if present; ice that reaches 0 counts toward the ice goal.
     Blasts damage ice even in an empty cell.
6. New specials are placed at their anchors (on top of any ice there).
7. Gravity and refill (§8).

## 7. Activation moves

The first wave of an activation move has no match groups. Then gravity and
refill run, and the move continues with normal cascade waves (§6, without the
swap anchor rule).

- **One special `S` and one normal tile `T`:** the two tiles swap places. If
  `S` is a `ColorBomb`, it hits its own cell and every tile of `T`'s color.
  Otherwise `S` is triggered at its new cell.
- **Two specials** (combination, centered on cell `b`):
  - Rocket + Rocket: the whole row and the whole column of `b`.
  - Rocket + Bomb: the three rows and three columns centered on `b`.
  - Bomb + Bomb: the 5×5 square centered on `b`.
  - ColorBomb + Rocket/Bomb of color `c`: every normal tile of color `c` (other
    than `a` and `b`) becomes a copy of that special; all of them, every
    existing special of color `c`, and the swapped special itself (at its own
    cell) are triggered. The color bomb's cell is hit.
  - ColorBomb + ColorBomb: every cell on the board is hit.
  In the first three cases both swapped cells are hit and do not trigger again.
  Specials inside the combined area are triggered as usual.

## 8. Gravity and refill

Columns are processed left to right. Each column's non-void cells, top to
bottom, are split into **segments** by blockers. In each segment, tiles slide
down to the bottom keeping their order; ice stays in its cell. Only the top
segment (above the first blocker) is refilled: its empty cells are filled from
the lowest one upward, each with `next_int(C)` and no special. Empty cells under
a blocker stay empty until the blocker is destroyed (there is no diagonal
sliding in v0.1).

## 9. End of move, win, loss, shuffle

After the last wave:

1. If every goal is reached, the level is **won**.
2. Otherwise, if no moves are left, it is **lost**.
3. Otherwise, if no valid move exists, **shuffle**: up to 100 attempts, each
   recoloring every normal tile (specials stay) with the generation rule of §4.
   An attempt succeeds when the board has no match and at least one valid move.
   If all attempts fail, the status becomes **stuck** (counted as a loss).

## 10. Snapshot format

A board is written as rows joined by `/`, cells joined by `,`, three characters
per cell: two for the content and one digit for ice.

| Content | Meaning |
| --- | --- |
| `##` | void |
| `..` | empty |
| `B1` | box with 1 hit point |
| `S2`, `S1` | stone with 2 or 1 hit points |
| `**` | color bomb |
| digit + `-` / `h` / `v` / `b` | tile of that color: normal / RocketH / RocketV / Bomb |

Example: `0-0,3h1,..2,B10,##0` is a normal tile of color 0, a horizontal rocket
of color 3 on one layer of ice, an empty cell with two layers of ice, a box and
a void cell.

## 11. Known simplifications (v0.1)

No diagonal sliding, no 2×2 "propeller" special, no tapping a special to fire
it without a swap, no end-of-level bonus, no score. All are possible extensions;
each one needs a rule change here and regenerated golden files.
