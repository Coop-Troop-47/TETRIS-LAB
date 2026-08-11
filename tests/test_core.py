"""Tests for the TETRIS-LAB engine: pieces, rotation, kicks, clearing,
scoring, the bag, hold, ghost projection, gravity and lock delay."""

import random

import pytest

from tetrislab.core import (
    COLS,
    ROWS,
    PIECE_TYPES,
    SHAPES,
    Piece,
    TetrisCore,
)


# ---------------------------------------------------------------------------
# Shapes and rotation
# ---------------------------------------------------------------------------

def test_every_piece_has_four_cells():
    for ptype, states in SHAPES.items():
        for state in states:
            assert len(state) == 4


def test_rotation_state_counts():
    for ptype, states in SHAPES.items():
        if ptype == "O":
            assert len(states) == 1
        else:
            assert len(states) == 4


def test_t_spawn_cells():
    p = Piece("T", rot=0, x=3, y=0)
    assert set(p.cells) == {(4, 0), (3, 1), (4, 1), (5, 1)}


def test_t_rotated_cw_cells():
    # T spawn (top arm) rotated clockwise -> right arm.
    p = Piece("T", rot=1, x=3, y=0)
    assert set(p.cells) == {(4, 0), (4, 1), (5, 1), (4, 2)}


def test_rotation_states_are_real_rotations():
    for ptype, states in SHAPES.items():
        if ptype == "O":
            continue
        spawn = set(states[0])
        # Rotating the bounding box 90 degrees CW should preserve the set
        # when re-indexed back into the box (i.e. states are consistent).
        size = 4 if ptype == "I" else 3
        rotated = {(size - 1 - y, x) for x, y in spawn}
        assert rotated == set(states[1])


def test_spawn_does_not_collide_on_empty_board():
    core = TetrisCore(rng=random.Random(0))
    assert core.piece is not None
    assert not core.collides(core.piece)


# ---------------------------------------------------------------------------
# Movement and kicks
# ---------------------------------------------------------------------------

def test_move_blocked_by_wall():
    core = TetrisCore(rng=random.Random(0))
    core.piece = Piece("O", x=8, y=0)
    assert not core.move(1)
    assert core.piece.x == 8


def test_move_blocked_by_stack():
    core = TetrisCore(rng=random.Random(0))
    core.board[19][5] = 1
    core.piece = Piece("T", rot=0, x=3, y=18)
    assert not core.move(1)


def test_floor_kick_rotation():
    """A T piece resting on the floor rotates via the (0,-2) wall kick."""
    core = TetrisCore(rng=random.Random(0))
    core.piece = Piece("T", rot=0, x=3, y=20)
    assert core.rotate(1)
    assert core.piece.rot == 1
    assert core.piece.y == 18


def test_rotation_blocked_when_all_kicks_fail():
    core = TetrisCore(rng=random.Random(0))
    core.piece = Piece("T", rot=0, x=3, y=18)
    for y in range(ROWS):
        for x in range(COLS):
            core.board[y][x] = 1
    for cx, cy in core.piece.cells:
        core.board[cy][cx] = 0
    assert not core.rotate(1)
    assert core.piece.rot == 0


def test_rotation_sets_flag():
    core = TetrisCore(rng=random.Random(0))
    core.piece = Piece("T", rot=0, x=3, y=18)
    core.rotate(1)
    assert core.last_move_was_rotation is True


# ---------------------------------------------------------------------------
# Line clears and scoring
# ---------------------------------------------------------------------------

def test_single_line_clear():
    core = TetrisCore(rng=random.Random(0))
    core.board[21] = [1] * COLS
    core.piece = Piece("I", rot=0, x=3, y=19)
    result = core.hard_drop()
    assert result.lines == 1
    assert core.lines == 1
    assert core.score == 100
    # The cleared row is gone; the row above (with the I's footprint) shifted down.
    assert not all(cell != 0 for cell in core.board[21])


def test_tetris_clear():
    core = TetrisCore(rng=random.Random(0))
    for y in range(18, 22):
        core.board[y] = [1] * COLS
        core.board[y][6] = 0
    # I in its vertical state: the bar is at relative x=2, so piece.x = 4
    # puts the bar in column 6.
    core.piece = Piece("I", rot=1, x=4, y=18)
    result = core.hard_drop()
    assert result.lines == 4
    assert result.is_tetris
    assert core.score == 800


def test_combo_scoring():
    core = TetrisCore(rng=random.Random(0))

    def drop_single():
        core.board[21] = [1] * COLS
        core.piece = Piece("I", rot=0, x=3, y=19)
        result = core.hard_drop()
        for x in range(3, 7):  # clear the I's footprint so the next drop is clean
            core.board[20][x] = 0
        return result

    first = drop_single()
    assert first.combo == 0
    second = drop_single()
    assert second.combo == 1
    assert core.score == 100 + (100 + 50)  # single + combo bonus 50 x level


def test_back_to_back_tetris():
    core = TetrisCore(rng=random.Random(0))

    def drop_tetris():
        for y in range(18, 22):
            core.board[y] = [1] * COLS
            core.board[y][6] = 0
        core.piece = Piece("I", rot=1, x=4, y=18)  # bar lands in column 6
        return core.hard_drop()

    first = drop_tetris()
    assert not first.b2b
    assert core.b2b is True

    second = drop_tetris()
    assert second.b2b is True
    # 800 * 1.5 (B2B) + 50 (combo bonus at combo 1, level 1)
    assert second.points == 1250


def test_tspin_detection_three_corners():
    core = TetrisCore(rng=random.Random(0))
    core.piece = Piece("T", rot=0, x=3, y=18)
    core.board[18][3] = 1
    core.board[18][5] = 1
    core.board[20][3] = 1
    core.last_move_was_rotation = True
    assert core._is_tspin() is True
    core.board[18][5] = 0
    assert core._is_tspin() is False


def test_tspin_no_lines_scores():
    core = TetrisCore(rng=random.Random(0))
    core.piece = Piece("T", rot=0, x=3, y=18)
    core.board[18][3] = 1   # corner: above-left
    core.board[18][5] = 1   # corner: above-right
    core.board[20][3] = 1   # corner: below-left (also stops the fall)
    core.rotate(1)          # sets the rotation flag
    core.rotate(-1)         # back to spawn orientation, flag still set
    result = core.hard_drop()
    assert result.lines == 0
    assert result.tspin is True
    assert result.points == 400  # T-spin with no lines, level 1


def test_level_up_after_ten_lines():
    core = TetrisCore(rng=random.Random(0))
    for _ in range(10):
        core.board[21] = [1] * COLS
        core.piece = Piece("I", rot=0, x=3, y=19)
        core.hard_drop()
        for x in range(3, 7):  # clear the I's footprint so the next drop is clean
            core.board[20][x] = 0
    assert core.lines == 10
    assert core.level == 2


# ---------------------------------------------------------------------------
# Randomizer, hold, ghost
# ---------------------------------------------------------------------------

def test_seven_bag():
    rng = random.Random(42)
    core = TetrisCore(rng=rng)
    core.bag = []  # force a fresh bag on the next draw
    seen = set()
    for _ in range(7):
        seen.add(core._next_from_bag())
    assert seen == set(PIECE_TYPES)


def test_queue_always_refills_to_five():
    core = TetrisCore(rng=random.Random(0))
    assert len(core.queue) == 5
    for _ in range(200):
        core._spawn_piece()
        assert len(core.queue) == 5


def test_hold_swap():
    core = TetrisCore(rng=random.Random(0))
    original = core.piece.ptype
    core.hold_piece()
    assert core.hold == original
    assert core.can_hold is False
    swapped_in = core.piece.ptype
    core.hold_piece()  # second hold before a drop is ignored (one hold per drop)
    assert core.hold == original
    assert core.piece.ptype == swapped_in


def test_hold_once_per_drop():
    core = TetrisCore(rng=random.Random(0))
    core.hold_piece()
    held = core.hold
    current = core.piece.ptype
    core.hold_piece()  # second hold before a drop: ignored
    assert core.hold == held
    assert core.piece.ptype == current
    core.hard_drop()   # after a drop the hold is available again
    assert core.can_hold is True


def test_ghost_position():
    core = TetrisCore(rng=random.Random(0))
    core.piece = Piece("I", rot=0, x=3, y=0)
    assert core.ghost_y == 20  # I's cells are on row+1, so bottom is row 21


def test_ghost_respects_stack():
    core = TetrisCore(rng=random.Random(0))
    core.board[15][4] = 1
    core.piece = Piece("O", x=4, y=0)
    # O occupies rows y and y+1; at y=13 its bottom row is 14, resting on the
    # block at row 15. y=14 would overlap the block, so 13 is the ghost.
    assert core.ghost_position(core.piece) == 13


# ---------------------------------------------------------------------------
# Gravity, soft/hard drop, lock delay, game over
# ---------------------------------------------------------------------------

def test_gravity_moves_piece_down():
    core = TetrisCore(rng=random.Random(0), start_level=1)
    core.piece = Piece("O", x=4, y=5)
    core.tick(1.0)  # level-1 gravity is 0.8s per row
    assert core.piece.y == 6


def test_soft_drop_scores():
    core = TetrisCore(rng=random.Random(0))
    core.piece = Piece("O", x=4, y=5)
    assert core.soft_drop_step()
    assert core.piece.y == 6
    assert core.score == 1


def test_hard_drop_scores_per_cell():
    core = TetrisCore(rng=random.Random(0))
    core.piece = Piece("O", x=4, y=5)
    core.hard_drop()
    assert core.hard_drop_cells == 15  # from y=5 down to y=20
    assert core.score == 30


def test_gravity_lock_after_lock_delay():
    core = TetrisCore(rng=random.Random(0))
    core.board[21] = [1] * COLS
    core.piece = Piece("O", x=4, y=19)
    assert core.can_resting()
    for _ in range(20):  # 2.0s > 0.5s lock delay
        core.tick(0.1)
    assert core.pieces_placed == 1
    assert core.piece is not None  # a new piece spawned


def test_game_over_on_spawn_collision():
    core = TetrisCore(rng=random.Random(0))
    for y in range(ROWS):
        core.board[y] = [1] * COLS
    core._spawn_piece()
    assert core.game_over


def test_seeded_rng_is_deterministic():
    a = TetrisCore(rng=random.Random(7))
    b = TetrisCore(rng=random.Random(7))
    for _ in range(40):
        if a.piece is not None:
            a.hard_drop()
        if b.piece is not None:
            b.hard_drop()
    assert a.queue == b.queue
    assert a.score == b.score
