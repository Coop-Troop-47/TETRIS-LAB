"""TETRIS-LAB core engine.

Tetrominoes, SRS rotation with wall kicks, the board, the 7-bag randomizer,
guideline scoring (combo / back-to-back / T-spins), hold, ghost projection and
lock delay.

This module is pure logic with no I/O: it never touches the terminal, so it is
fully unit-testable and can run headless (used by the ``--demo`` bot and by the
test-suite).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Board geometry
# ---------------------------------------------------------------------------

COLS = 10
HIDDEN_ROWS = 2
VISIBLE_ROWS = 20
ROWS = HIDDEN_ROWS + VISIBLE_ROWS
EMPTY = 0

# Gravity (seconds per row), classic Guideline curve.
def seconds_per_row(level: int) -> float:
    return max(0.016, (0.8 - (level - 1) * 0.007) ** (level - 1))


# ---------------------------------------------------------------------------
# Tetromino shapes (SRS spawn orientations)
# ---------------------------------------------------------------------------

_SPAWNS: Dict[str, Tuple[Tuple[int, int], ...]] = {
    # (x, y) offsets inside the piece's bounding box. y grows downwards.
    "I": ((0, 1), (1, 1), (2, 1), (3, 1)),  # 4x4 box, horizontal bar on row 1
    "J": ((0, 0), (0, 1), (1, 1), (2, 1)),
    "L": ((2, 0), (0, 1), (1, 1), (2, 1)),
    "O": ((0, 0), (1, 0), (0, 1), (1, 1)),
    "S": ((1, 0), (2, 0), (0, 1), (1, 1)),
    "T": ((1, 0), (0, 1), (1, 1), (2, 1)),
    "Z": ((0, 0), (1, 0), (1, 1), (2, 1)),
}

_BOX: Dict[str, int] = {"I": 4, "J": 3, "L": 3, "O": 2, "S": 3, "T": 3, "Z": 3}


def _rotate_cw(cells: Sequence[Tuple[int, int]], size: int) -> Tuple[Tuple[int, int], ...]:
    """Rotate cells 90° clockwise inside a size x size box (screen coords)."""
    return tuple(sorted((size - 1 - y, x) for x, y in cells))


def _build_states(spawn: Sequence[Tuple[int, int]], size: int) -> Tuple[Tuple[Tuple[int, int], ...], ...]:
    states = [tuple(sorted(spawn))]
    for _ in range(3):
        nxt = _rotate_cw(states[-1], size)
        if nxt == states[0]:
            break
        states.append(nxt)
    return tuple(states)


SHAPES: Dict[str, Tuple[Tuple[Tuple[int, int], ...], ...]] = {
    ptype: _build_states(spawn, _BOX[ptype]) for ptype, spawn in _SPAWNS.items()
}

PIECE_TYPES: Tuple[str, ...] = tuple(SHAPES.keys())


# ---------------------------------------------------------------------------
# SRS wall-kick tables. Keyed (source rotation, target rotation); rotations
# are 0 = spawn, 1 = CW, 2 = 180, 3 = CCW. Offsets are (dx, dy), y down.
# ---------------------------------------------------------------------------

_JLSTZ_KICKS: Dict[Tuple[int, int], Tuple[Tuple[int, int], ...]] = {
    (0, 1): ((0, 0), (-1, 0), (-1, 1), (0, -2), (-1, -2)),
    (1, 0): ((0, 0), (1, 0), (1, -1), (0, 2), (1, 2)),
    (1, 2): ((0, 0), (1, 0), (1, -1), (0, 2), (1, 2)),
    (2, 1): ((0, 0), (-1, 0), (-1, 1), (0, -2), (-1, -2)),
    (2, 3): ((0, 0), (1, 0), (1, 1), (0, -2), (1, -2)),
    (3, 2): ((0, 0), (-1, 0), (-1, -1), (0, 2), (-1, 2)),
    (3, 0): ((0, 0), (-1, 0), (-1, -1), (0, 2), (-1, 2)),
    (0, 3): ((0, 0), (1, 0), (1, 1), (0, -2), (1, -2)),
}

_I_KICKS: Dict[Tuple[int, int], Tuple[Tuple[int, int], ...]] = {
    (0, 1): ((0, 0), (-2, 0), (1, 0), (-2, -1), (1, 2)),
    (1, 0): ((0, 0), (2, 0), (-1, 0), (2, 1), (-1, -2)),
    (1, 2): ((0, 0), (-1, 0), (2, 0), (-1, 2), (2, -1)),
    (2, 1): ((0, 0), (1, 0), (-2, 0), (1, -2), (-2, 1)),
    (2, 3): ((0, 0), (2, 0), (-1, 0), (2, 1), (-1, -2)),
    (3, 2): ((0, 0), (-2, 0), (1, 0), (-2, -1), (1, 2)),
    (3, 0): ((0, 0), (-1, 0), (2, 0), (-1, 2), (2, -1)),
    (0, 3): ((0, 0), (1, 0), (-2, 0), (1, -2), (-2, 1)),
}

_KICKS: Dict[str, Dict[Tuple[int, int], Tuple[Tuple[int, int], ...]]] = {
    "I": _I_KICKS,
    "O": {},
    "J": _JLSTZ_KICKS,
    "L": _JLSTZ_KICKS,
    "S": _JLSTZ_KICKS,
    "T": _JLSTZ_KICKS,
    "Z": _JLSTZ_KICKS,
}

# Guideline colors (ANSI 256 palette indices).
PIECE_COLORS: Dict[str, int] = {
    "I": 51,   # cyan
    "J": 27,   # blue
    "L": 208,  # orange
    "O": 226,  # yellow
    "S": 46,   # green
    "T": 141,  # purple
    "Z": 196,  # red
}
# 16-color fallbacks (used when the terminal has no 256-color support).
PIECE_COLORS_16: Dict[str, int] = {
    "I": 36, "J": 34, "L": 33, "O": 33, "S": 32, "T": 35, "Z": 31,
}


# ---------------------------------------------------------------------------
# Scoring (Guideline)
# ---------------------------------------------------------------------------

SCORE_LINES = {1: 100, 2: 300, 3: 500, 4: 800}
SCORE_TSPIN = {0: 400, 1: 800, 2: 1200, 3: 1600}
COMBO_BONUS = 50
B2B_MULTIPLIER = 1.5
SOFT_DROP_POINTS = 1
HARD_DROP_POINTS = 2

# Lock delay / DAS constants (seconds).
LOCK_DELAY = 0.5
MAX_LOCK_RESETS = 15
DAS = 0.170
ARR = 0.040


@dataclass(frozen=True)
class Piece:
    """A falling tetromino: type, rotation state, and top-left position."""

    ptype: str
    rot: int = 0
    x: int = 3
    y: int = 0

    @property
    def cells(self) -> Tuple[Tuple[int, int], ...]:
        return tuple(
            (self.x + dx, self.y + dy) for dx, dy in SHAPES[self.ptype][self.rot]
        )

    def with_offset(self, dx: int = 0, dy: int = 0, rot: Optional[int] = None) -> "Piece":
        return Piece(self.ptype, self.rot if rot is None else rot, self.x + dx, self.y + dy)


@dataclass
class ClearResult:
    """Outcome of a line clear, used for scoring and animations."""

    lines: int = 0
    tspin: bool = False
    # Rows (absolute board indices) that were cleared, for flash animation.
    rows: Tuple[int, ...] = ()
    # Scoring modifiers resolved against the previous combo/b2b state.
    combo: int = 0
    b2b: bool = False
    points: int = 0

    @property
    def is_tetris(self) -> bool:
        return self.lines == 4


class TetrisCore:
    """The complete game state: board, active piece, bag, scoring.

    The class exposes the primitive operations (move, rotate, drop, hold,
    tick) and applies all Tetris Guideline rules internally. It knows nothing
    about terminals or input; drive it from a game loop.
    """

    def __init__(self, rng: Optional[random.Random] = None, start_level: int = 1) -> None:
        self.rng = rng or random.Random()
        self.start_level = max(1, start_level)
        self.board: List[List[int]] = [[EMPTY] * COLS for _ in range(ROWS)]
        self.bag: List[str] = []
        self.queue: List[str] = []
        self.hold: Optional[str] = None
        self.can_hold: bool = True

        self.piece: Optional[Piece] = None
        self.ghost_y: int = 0

        self.score: int = 0
        self.lines: int = 0
        self.level: int = self.start_level
        self.combo: int = -1          # -1 = no active combo
        self.b2b: bool = False
        self.pieces_placed: int = 0
        self.soft_drop_cells: int = 0
        self.hard_drop_cells: int = 0
        self.max_combo: int = 0
        self.game_over: bool = False

        # Lock-delay bookkeeping.
        self._lock_timer: float = 0.0
        self._lock_resets: int = 0
        self._resting: bool = False
        self.last_move_was_rotation: bool = False

        self._refill_queue()
        self._spawn_piece()

    # -- RNG --------------------------------------------------------------

    def _next_from_bag(self) -> str:
        if not self.bag:
            self.bag = list(PIECE_TYPES)
            self.rng.shuffle(self.bag)
        return self.bag.pop()

    def _refill_queue(self, count: int = 5) -> None:
        while len(self.queue) < count:
            self.queue.append(self._next_from_bag())

    # -- Board queries ------------------------------------------------------

    def get(self, x: int, y: int) -> int:
        if y < 0 or x < 0 or x >= COLS or y >= ROWS:
            return EMPTY
        return self.board[y][x]

    def collides(self, piece: Piece) -> bool:
        for x, y in piece.cells:
            if x < 0 or x >= COLS or y >= ROWS:
                return True
            if y >= 0 and self.board[y][x] != EMPTY:
                return True
        return False

    def ghost_position(self, piece: Piece) -> int:
        """Lowest y the piece can fall to, given the current board."""
        y = piece.y
        while not self.collides(piece.with_offset(dy=y + 1 - piece.y)):
            y += 1
        return y

    # -- Piece lifecycle ----------------------------------------------------

    def _spawn_piece(self) -> None:
        if self.queue:
            ptype = self.queue.pop(0)
        else:
            ptype = self._next_from_bag()
        self._refill_queue()
        spawn = Piece(ptype)
        self.piece = spawn
        self.ghost_y = self.ghost_position(spawn)
        self.can_hold = True
        self._lock_timer = 0.0
        self._lock_resets = 0
        self._resting = False
        self.last_move_was_rotation = False
        if self.collides(spawn):
            self.game_over = True
            self.piece = None

    def hold_piece(self) -> None:
        if not self.can_hold or self.piece is None:
            return
        current = self.piece.ptype
        if self.hold is None:
            self.hold = current
            self._spawn_piece()
        else:
            self.hold, incoming = current, self.hold
            self.piece = Piece(incoming)
            self.ghost_y = self.ghost_position(self.piece)
        self.can_hold = False
        self._lock_timer = 0.0
        self._lock_resets = 0
        self._resting = False
        self.last_move_was_rotation = False

    # -- Movement ------------------------------------------------------------

    def move(self, dx: int) -> bool:
        if self.piece is None or self.game_over:
            return False
        moved = self.piece.with_offset(dx=dx)
        if not self.collides(moved):
            self.piece = moved
            self.ghost_y = self.ghost_position(self.piece)
            self._bump_lock_timer()
            return True
        return False

    def rotate(self, direction: int) -> bool:
        """Rotate the piece; direction +1 = CW, -1 = CCW. Applies SRS kicks.

        Returns True if the rotation (possibly with a kick) succeeded.
        """
        if self.piece is None or self.game_over:
            return False
        src = self.piece.rot
        dst = (src + direction) % 4
        if self.piece.ptype == "O":
            return False
        kicks = _KICKS[self.piece.ptype].get((src, dst), ((0, 0),))
        for dx, dy in kicks:
            candidate = self.piece.with_offset(dx=dx, dy=dy, rot=dst)
            if not self.collides(candidate):
                self.piece = candidate
                self.ghost_y = self.ghost_position(self.piece)
                self.last_move_was_rotation = True
                self._bump_lock_timer()
                return True
        return False

    def soft_drop_step(self) -> bool:
        """Move the piece down one cell. Returns True if it moved."""
        if self.piece is None or self.game_over:
            return False
        moved = self.piece.with_offset(dy=1)
        if not self.collides(moved):
            self.piece = moved
            self.ghost_y = self.ghost_position(self.piece)
            self.soft_drop_cells += 1
            self.score += SOFT_DROP_POINTS
            self._bump_lock_timer()
            return True
        return False

    def hard_drop(self) -> ClearResult:
        """Instantly drop the piece, lock it, clear lines and score."""
        if self.piece is None or self.game_over:
            return ClearResult()
        drop = self.ghost_position(self.piece) - self.piece.y
        self.hard_drop_cells += drop
        self.score += drop * HARD_DROP_POINTS
        self.piece = self.piece.with_offset(dy=drop)
        self.ghost_y = self.ghost_position(self.piece)
        result = self._lock_piece()
        self._spawn_piece()
        return result

    # -- Locking and clearing -------------------------------------------------

    def _lock_piece(self) -> ClearResult:
        assert self.piece is not None
        for x, y in self.piece.cells:
            if 0 <= x < COLS and 0 <= y < ROWS:
                self.board[y][x] = PIECE_TYPES.index(self.piece.ptype) + 1
        self.pieces_placed += 1
        return self._clear_lines()

    def _clear_lines(self) -> ClearResult:
        full: List[int] = []
        for y in range(ROWS):
            if all(cell != EMPTY for cell in self.board[y]):
                full.append(y)
        result = ClearResult(lines=len(full), rows=tuple(full))
        if not full:
            # T-spin with no lines still scores.
            if self._is_tspin():
                self.combo = -1
                points = SCORE_TSPIN[0] * self.level
                self.score += points
                result.tspin = True
                result.points = points
                return result
            self.combo = -1
            return result

        for y in sorted(full, reverse=True):
            del self.board[y]
        for _ in full:
            self.board.insert(0, [EMPTY] * COLS)

        tspin = self._is_tspin()
        result.tspin = tspin

        # Combo increments on every consecutive line-clear (any clear type).
        self.combo += 1
        self.max_combo = max(self.max_combo, self.combo)

        # Base points.
        if tspin:
            points = SCORE_TSPIN[len(full)] * self.level
        else:
            points = SCORE_LINES[len(full)] * self.level

        # Back-to-back: consecutive tetris/T-spin clears get a 1.5x bonus.
        b2b_worthy = tspin or len(full) == 4
        if b2b_worthy:
            if self.b2b:
                points = int(points * B2B_MULTIPLIER)
                result.b2b = True
            self.b2b = True
        else:
            self.b2b = False

        if self.combo > 0:
            points += COMBO_BONUS * self.combo * self.level

        self.score += points
        result.combo = self.combo
        result.points = points
        self.lines += len(full)
        self.level = self.start_level + self.lines // 10
        return result

    def _is_tspin(self) -> bool:
        """True if the last locked piece was a T rotated via a wall kick with
        at least three of the four diagonal corner cells occupied."""
        if self.piece is None or self.piece.ptype != "T" or not self.last_move_was_rotation:
            return False
        # Center cell of the T in board coordinates.
        cx = self.piece.x + 1
        cy = self.piece.y + 1
        corners = ((cx - 1, cy - 1), (cx + 1, cy - 1), (cx - 1, cy + 1), (cx + 1, cy + 1))
        occupied = sum(1 for x, y in corners if self.get(x, y) != EMPTY)
        return occupied >= 3

    # -- Gravity / lock delay --------------------------------------------------

    def _bump_lock_timer(self) -> None:
        if self._resting and self._lock_resets < MAX_LOCK_RESETS:
            self._lock_timer = 0.0
            self._lock_resets += 1

    def can_resting(self) -> bool:
        if self.piece is None:
            return False
        return self.collides(self.piece.with_offset(dy=1))

    def tick(self, dt: float) -> Optional[ClearResult]:
        """Advance gravity and lock-delay timers. Returns a ClearResult when a
        piece locks as the result of gravity (hard drops handle their own)."""
        if self.piece is None or self.game_over:
            return None

        gravity = seconds_per_row(self.level)
        self._gravity_accumulator = getattr(self, "_gravity_accumulator", 0.0)
        self._gravity_accumulator += dt

        if self.can_resting():
            self._resting = True
            self._lock_timer += dt
            if self._lock_timer >= LOCK_DELAY:
                return self._lock_and_spawn()
            return None

        self._resting = False
        self._lock_timer = 0.0

        steps = 0
        while self._gravity_accumulator >= gravity and steps < ROWS:
            self._gravity_accumulator -= gravity
            steps += 1
            if self.piece is None:
                break
            moved = self.piece.with_offset(dy=1)
            if not self.collides(moved):
                self.piece = moved
                self.ghost_y = self.ghost_position(self.piece)
            else:
                self._resting = True
                break
        return None

    def _lock_and_spawn(self) -> ClearResult:
        if self.piece is None:
            return ClearResult()
        result = self._lock_piece()
        self._spawn_piece()
        return result

    # -- Introspection (used by renderers and the bot) -------------------------

    def grid(self) -> List[List[int]]:
        """Board with the active piece stamped on top (ghost not included)."""
        grid = [row[:] for row in self.board]
        if self.piece is not None:
            color = PIECE_TYPES.index(self.piece.ptype) + 1
            for x, y in self.piece.cells:
                if y >= 0:
                    grid[y][x] = color
        return grid

    def ghost_cells(self) -> List[Tuple[int, int]]:
        if self.piece is None:
            return []
        gx = self.piece.x
        gy = self.ghost_y
        return [(gx + dx, gy + dy) for dx, dy in SHAPES[self.piece.ptype][self.piece.rot]]

    def column_heights(self) -> List[int]:
        heights: List[int] = []
        for x in range(COLS):
            h = 0
            for y in range(ROWS):
                if self.board[y][x] != EMPTY:
                    h = ROWS - y
                    break
            heights.append(h)
        return heights
