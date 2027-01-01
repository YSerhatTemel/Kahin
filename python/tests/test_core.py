"""Hand-checked rule scenarios and random-play invariants for the Python core.

The scenario boards put a row of stones on top ("lid"), so no new tiles fall in
and every expected board below can be worked out by hand from docs/RULES.md.
"""

import glob
import os
import random

import pytest

from kahin.core import (BOX, COLOR_BOMB, EMPTY, LOST, NONE, PLAYING, STONE, STUCK, TILE, VOID, WON,
                        GameState, GoalSpec, Level)
from kahin.rng import Rng, derive, fnv1a64

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LEVELS = sorted(glob.glob(os.path.join(ROOT, "levels", "*.json")))


def snap(*rows):
    """'S2 0- 1h 0-1' -> 'S20,0-0,1h0,0-1' (a third character is the ice layers)."""
    return "/".join(",".join(t if len(t) == 3 else t + "0" for t in r.split()) for r in rows)


def state(rows, goals=None, moves=10, colors=4, seed=1):
    goals = goals or [GoalSpec("color", 0, 99)]
    return GameState.from_snapshot(snap(*rows), colors, seed, moves, goals)


# ------------------------------------------------------------------ RNG


def test_splitmix64_reference_values():
    r = Rng(0)
    assert [r.next_u64() for _ in range(3)] == [0xE220A8397B1DCDAF, 0x6E789E6AA1B965F4, 0x06C45D188009454F]


def test_fnv1a64_reference_values():
    assert fnv1a64("") == 0xCBF29CE484222325
    assert fnv1a64("a") == 0xAF63DC4C8601EC8C


def test_derive_is_stable_and_distinct():
    assert derive(42, 0) == derive(42, 0)
    assert len({derive(42, k) for k in range(1000)}) == 1000


# ------------------------------------------------------------ scenarios


def test_match3_then_gravity_and_win():
    st = state(["S2 S2 S2 S2", "0- 1- 2- 3-", "2- 3- 0- 1-", "3- 0- 1- 2-", "1- 1- 0- 1-"],
               goals=[GoalSpec("color", 1, 3)])
    res = st.apply_move(18, 19)
    assert st.snapshot() == snap("S2 S2 S2 S2", ".. .. .. 3-", "0- 1- 2- 1-", "2- 3- 0- 2-", "3- 0- 1- 0-")
    assert res.to_list() == [1, 3, 0, 0, 0]
    assert st.cleared[1] == 3
    assert st.status == WON


def test_four_in_a_row_makes_vertical_rocket_at_swap_cell():
    st = state(["S2 S2 S2 S2 S2", "0- 1- 2- 3- 0-", "2- 3- 0- 2- 1-", "3- 2- 1- 0- 2-", "1- 1- 0- 1- 3-"])
    res = st.apply_move(17, 22)
    assert st.snapshot() == snap("S2 S2 S2 S2 S2", ".. .. 2- .. 0-", "0- 1- 0- 3- 1-", "2- 3- 0- 2- 2-",
                                 "3- 2- 1v 0- 3-")
    assert res.to_list() == [1, 4, 0, 1, 0]
    assert st.status == PLAYING


def test_rocket_activation_hits_stone_and_leaves_column_empty_then_shuffles():
    st = state(["S2 S2 S2 S2 S2", "0- 1- 2- 3- 0-", "2- 3- 0- 2- 1-", "3- 2- 1- 0- 2-", "1- 1- 0- 1- 3-"])
    st.apply_move(17, 22)
    res = st.apply_move(17, 22)  # the rocket at 22 swaps up to 17 and fires down column 2
    assert res.to_list() == [1, 4, 1, 0, 1]
    assert st.hp[2] == 1 and st.kind[2] == STONE
    assert [st.kind[i] for i in (7, 12, 17, 22)] == [EMPTY] * 4
    # nothing can move any more, so the board was recolored (kinds stay, colors change)
    assert st.shuffles == 1
    assert st.status == PLAYING and st.has_valid_move() and not st.has_any_match()


def test_l_shape_makes_bomb_and_cascade_follows():
    st = state(["S2 S2 S2 S2 S2", "0- 2- 3- 0- 2-", "2- 3- 1- 2- 0-", "3- 0- 1- 3- 2-", "1- 1- 0- 1- 3-"])
    res = st.apply_move(22, 23)
    assert st.snapshot() == snap("S2 S2 S2 S2 S2", ".. .. .. .. 2-", "0- .. .. 0- 0-", "2- 2- .. 2- 2-",
                                 "3- 0- 1b 0- 3-")
    assert res.to_list() == [2, 8, 0, 1, 0]
    assert st.cleared[1] == 5 and st.cleared[3] == 3


def test_five_in_a_row_makes_color_bomb_and_color_bomb_clears_a_color():
    st = state(["S2 S2 S2 S2 S2", "0- 1- 3- 0- 1-", "1- 3- 0- 1- 3-", "3- 0- 2- 3- 0-", "2- 2- 0- 2- 2-"])
    res = st.apply_move(17, 22)
    assert st.snapshot() == snap("S2 S2 S2 S2 S2", ".. .. 3- .. ..", "0- 1- 0- 0- 1-", "1- 3- 0- 1- 3-",
                                 "3- 0- ** 3- 0-")
    assert res.to_list() == [1, 5, 0, 1, 0]
    res = st.apply_move(17, 22)  # color bomb + a tile of color 0
    assert st.snapshot() == snap("S2 S2 S2 S2 S2", ".. .. .. .. ..", ".. .. .. .. ..", "1- .. .. .. ..",
                                 "** 1- .. 1- 1-")
    assert res.to_list() == [2, 12, 0, 1, 1]
    assert st.cleared[0] == 6 and st.cleared[3] == 5


def test_box_next_to_match_breaks_and_ice_under_match_clears():
    st = state(["S2 S2 S2 S2", "0- 1- 2- 3-", "1- 2- 3- 0-", "2- B1 1- 2-", "0-1 0-1 3- 0-"],
               goals=[GoalSpec("box"), GoalSpec("ice")])
    assert [g.target for g in st.goals] == [1, 2]
    res = st.apply_move(18, 19)
    assert st.snapshot() == snap("S2 S2 S2 S2", ".. .. .. 3-", "0- .. 2- 0-", "1- 1- 3- 2-", "2- 2- 1- 3-")
    assert res.to_list() == [1, 3, 1, 0, 0]
    assert st.boxes_destroyed == 1 and st.ice_cleared == 2
    assert st.status == WON


def test_rocket_plus_rocket_clears_row_and_column():
    st = state(["S2 S2 S2 S2", "0- 1- 2- 3-", "1- 2- 3- 0-", "2- 3h 0v 1-", "3- 0- 1- 2-"])
    res = st.apply_move(13, 14)
    assert res.to_list() == [1, 7, 1, 0, 2]
    assert st.cleared == [1, 2, 2, 2, 0, 0]
    assert st.hp[2] == 1
    assert [st.kind[i] for i in (6, 10, 14, 18)] == [EMPTY] * 4
    assert st.shuffles == 1


def test_bomb_plus_bomb_clears_five_by_five():
    st = state(["S2 S2 S2 S2 S2 S2", "0- 1- 2- 3- 0- 1-", "1- 2- 3- 0- 1- 2-", "2- 3- 0b 0b 2- 3-",
                "3- 0- 1- 2- 3- 0-", "0- 1- 2- 3- 0- 1-", "1- 2- 3- 0- 1v 3-"])
    res = st.apply_move(20, 21)  # 5x5 around (3,3): x 1..5, y 1..5; the rocket at (4,6) is outside
    assert res.to_list() == [1, 25, 0, 0, 2]
    assert st.snapshot() == snap("S2 S2 S2 S2 S2 S2", "0- .. .. .. .. ..", "1- .. .. .. .. ..",
                                 "2- .. .. .. .. ..", "3- .. .. .. .. ..", "0- .. .. .. .. ..",
                                 "1- 2- 3- 0- 1v 3-")


CHAIN_BOARD = ["S2 S2 S2 S2 S2", "0- 1- 2- 3- 0-", "1- 2- 3- 0- 1-", "2- 3- 0h 1v 2-", "3- 0- 1- 2- 3-",
               "0- 1- 2- 3- 0-"]


def test_rocket_without_chain():
    st = state(CHAIN_BOARD)
    res = st.apply_move(17, 22)  # rocket H moves down to 22 and clears row 4 only
    assert res.to_list() == [1, 5, 0, 0, 1]
    assert st.snapshot() == snap("S2 S2 S2 S2 S2", ".. .. .. .. ..", "0- 1- 2- 3- 0-", "1- 2- 3- 0- 1-",
                                 "2- 3- 1- 1v 2-", "0- 1- 2- 3- 0-")


def test_rocket_chain_triggers_second_rocket():
    st = state(CHAIN_BOARD)
    res = st.apply_move(16, 17)  # rocket H moves left to 16; row 3 holds the rocket V at 18
    assert res.to_list() == [1, 9, 1, 0, 2]
    assert st.cleared[:4] == [2, 1, 3, 3]
    assert st.hp[3] == 1
    assert [st.kind[i] for i in (8, 13, 18, 23, 28)] == [EMPTY] * 5


def test_invalid_moves_are_rejected():
    st = state(["S2 S2 S2 S2", "0- 1- 2- 3-", "2- 3- 0- 1-", "3- 0- 1- 2-", "1- 1- 0- 1-"])
    for a, b in [(4, 5), (4, 9), (0, 4), (3, 4), (18, 23)]:
        assert not st.is_valid_move(a, b)
        with pytest.raises(ValueError):
            st.apply_move(a, b)


def test_valid_move_order():
    st = state(["S2 S2 S2 S2", "0- 1- 2- 3-", "2- 3- 0- 1-", "3- 0- 1- 2-", "1- 1- 0- 1-"])
    moves = st.valid_moves()
    assert moves == sorted(moves)
    assert (18, 19) in moves
    assert all(st.is_valid_move(a, b) for a, b in moves)


def test_lost_when_moves_run_out():
    st = state(["S2 S2 S2 S2", "0- 1- 2- 3-", "2- 3- 0- 1-", "3- 0- 1- 2-", "1- 1- 0- 1-"],
               goals=[GoalSpec("color", 2, 50)], moves=1)
    st.apply_move(18, 19)
    assert st.status == LOST
    with pytest.raises(ValueError):
        st.apply_move(0, 1)


def test_stuck_when_nothing_can_ever_move():
    st = state(["S2 S2 S2", "0- B1 1-", "B1 2- B1", "1- B1 0-"], goals=[GoalSpec("color", 0, 5)], colors=3)
    st._ensure_playable()
    assert st.status == STUCK


def test_snapshot_round_trip():
    text = snap("## S1 B1 **1", "0h2 1v0 2b1 ..2", "3-0 0-1 1-2 2-0")
    st = GameState.from_snapshot(text, 4, 5, 3, [GoalSpec("color", 0, 1)])
    assert st.snapshot() == text


def random_board(rng):
    """Any size up to 12 x 12 (the rules stop at 10 x 10), with obstacles, gaps, specials and
    lines of three in places that play never reaches."""
    w, h, colors = 1 + rng.next_int(12), 1 + rng.next_int(12), 4 + rng.next_int(3)
    odd = ["##0", "..0", "B10", "S20", "**0"]
    rows = []
    for _ in range(h):
        cells = []
        for _ in range(w):
            k = rng.next_int(24)
            cells.append(odd[k] if k < 5 else f"{rng.next_int(colors)}{'hvb'[k - 5] if k < 8 else '-'}0")
        rows.append(",".join(cells))
    return GameState.from_snapshot("/".join(rows), colors, rng.next_u64(), 10, [GoalSpec("color", 0, 9999)])


def test_scans_agree_with_the_rules():
    rng = Rng(5)
    for _ in range(1000):
        st = random_board(rng)
        board = st.snapshot()
        expected = []
        for i in range(st.n):
            if i % st.w < st.w - 1 and st.is_valid_move(i, i + 1):
                expected.append((i, i + 1))
            if st.is_valid_move(i, i + st.w):
                expected.append((i, i + st.w))
        assert st.valid_moves() == expected, board
        assert st.has_valid_move() == bool(expected), board
        in_line = {i for i in range(st.n) if st._line_at(i)}
        assert {i for g in st._find_groups() for i in g.cells} == in_line, board
        assert st.has_any_match() == bool(in_line), board
        if expected:
            st.apply_move(*expected[rng.next_int(len(expected))])
            assert st.status == STUCK or not st.has_any_match(), board


# ------------------------------------------------------- level generation


@pytest.mark.parametrize("path", LEVELS, ids=[os.path.basename(p) for p in LEVELS])
def test_levels_generate_stable_playable_boards(path):
    level = Level.load(path)
    for seed in range(40):
        st = GameState.from_level(level, seed)
        assert not st.has_any_match()
        assert st.status == PLAYING and st.has_valid_move()
        assert st.snapshot() == GameState.from_level(level, seed).snapshot()


def test_different_seeds_give_different_boards():
    level = Level.load(LEVELS[0])
    boards = {GameState.from_level(level, s).snapshot() for s in range(50)}
    assert len(boards) == 50


# ----------------------------------------------------------- invariants


def check_invariants(st):
    w, h = st.w, st.h
    for i in range(st.n):
        k = st.kind[i]
        if k == TILE and st.special[i] != COLOR_BOMB:
            assert 0 <= st.color[i] < st.num_colors
        else:
            assert st.color[i] == -1
        if k != TILE:
            assert st.special[i] == NONE
        if k in (BOX, STONE):
            assert st.hp[i] >= 1 and st.ice[i] == 0
        assert 0 <= st.ice[i] <= 2
    assert not st.has_any_match()
    # no empty cell may sit in the top segment of a column (it would have been refilled)
    for x in range(w):
        for y in range(h):
            k = st.kind[y * w + x]
            if k in (BOX, STONE):
                break
            assert k != EMPTY


@pytest.mark.parametrize("path", LEVELS, ids=[os.path.basename(p) for p in LEVELS])
def test_random_play_keeps_invariants_and_is_deterministic(path):
    level = Level.load(path)
    for seed in range(6):
        runs = []
        for _ in range(2):
            st = GameState.from_level(level, seed)
            pick = random.Random(seed)
            trace = []
            while st.status == PLAYING:
                moves = st.valid_moves()
                a, b = moves[pick.randrange(len(moves))]
                before = st.clone()
                st.apply_move(a, b)
                assert before.moves_left == st.moves_left + 1  # the clone did not move
                check_invariants(st)
                trace.append(st.snapshot())
            assert st.status in (WON, LOST, STUCK)
            runs.append(trace)
        assert runs[0] == runs[1]
