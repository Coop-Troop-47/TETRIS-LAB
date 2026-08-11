"""A simple Tetris bot for TETRIS-LAB.

Used by ``--demo`` mode: the bot plays games end-to-end, which doubles as a
headless smoke test of the whole engine (and is fun to watch with a renderer).

The policy is a greedy search: for every rotation and every column, simulate
the resulting board and score it with a classic heuristic (holes, aggregate
height, bumpiness, lines cleared). No tree search — it's deliberately simple
so it is fast and deterministic.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from .core import COLS, ROWS, SHAPES, TetrisCore

# Heuristic weights.
W_HOLES = 8.0
W_HEIGHT = 0.55
W_BUMPINESS = 0.7
W_LINES = 12.0
W_CLEARED_WELL = 4.0


def _heuristic(grid: List[List[int]]) -> float:
    """Lower is better."""
    heights = [0] * COLS
    holes = 0
    for x in range(COLS):
        seen_block = False
        for y in range(ROWS):
            if grid[y][x] != 0:
                if not seen_block:
                    seen_block = True
                heights[x] = ROWS - y
            elif seen_block:
                holes += 1
    aggregate = sum(heights)
    bumpiness = sum(abs(heights[i] - heights[i + 1]) for i in range(COLS - 1))
    return W_HOLES * holes + W_HEIGHT * aggregate + W_BUMPINESS * bumpiness


def _simulate_place(grid: List[List[int]], ptype: str, rot: int, x: int) -> Tuple[float, int]:
    """Place ptype at column x / rotation rot on a copy of grid.

    Returns (heuristic_score, lines_cleared). Unplaceable positions (piece
    does not fit at any y) return an infinite score so they are never chosen.
    """
    cells = SHAPES[ptype][rot]
    drop_y = 0
    while True:
        collision = False
        for dx, dy in cells:
            gx, gy = x + dx, drop_y + dy
            if gx < 0 or gx >= COLS or gy >= ROWS or (gy >= 0 and grid[gy][gx] != 0):
                collision = True
                break
        if collision:
            drop_y -= 1
            break
        drop_y += 1

    if drop_y < 0:
        return float("inf"), 0

    copy = [row[:] for row in grid]
    for dx, dy in cells:
        gx, gy = x + dx, drop_y + dy
        if 0 <= gy < ROWS and 0 <= gx < COLS:
            copy[gy][gx] = 1

    cleared = 0
    remaining = []
    for row in copy:
        if all(cell != 0 for cell in row):
            cleared += 1
        else:
            remaining.append(row)
    copy = remaining
    for _ in range(cleared):
        copy.insert(0, [0] * COLS)

    score = _heuristic(copy) - W_LINES * cleared
    # Slight preference for clearing a flat "well" (columns 3-6 are the sweet
    # spot in Tetris). This keeps the bot from spreading the stack.
    left, right = min(3, x), max(6, x + 1)
    well = sum(1 for c in range(left, right) if c == x)
    score -= W_CLEARED_WELL * well
    return score, cleared


def choose_move(core: TetrisCore) -> Tuple[int, int]:
    """Return the best (rotation, column) for the current piece."""
    assert core.piece is not None
    best: Optional[Tuple[float, int, int]] = None
    grid = core.board
    for rot in range(len(SHAPES[core.piece.ptype])):
        for x in range(COLS):
            score, cleared = _simulate_place(grid, core.piece.ptype, rot, x)
            if best is None or score < best[0] or (score == best[0] and cleared > best[1]):
                best = (score, cleared, rot * COLS + x)
    assert best is not None
    return best[2] // COLS, best[2] % COLS
