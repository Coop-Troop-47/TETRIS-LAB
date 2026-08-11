"""Generate a static frame of a mid-game state for the README screenshot.

Renders a realistic position (stack, active piece, ghost, hold, queue,
stats) through the ANSI renderer and writes the captured frame to
docs/screenshot.txt (raw, with ANSI codes) and prints a plain-text version.
"""

import re
import sys

sys.path.insert(0, ".")

from tetrislab.core import TetrisCore, Piece
from tetrislab.game import render_data_from_core
from tetrislab.render import AnsiRenderer, RenderData

# Build a realistic mid-game state by hand.
import random

core = TetrisCore(rng=random.Random(99))
for row, cells in {
    20: {1, 2, 3, 4, 7, 8, 9},
    19: {0, 1, 2, 3, 5, 6, 7, 8},
    18: {0, 1, 4, 5, 8, 9},
    17: {2, 3, 6, 7, 9},
    16: {0, 4, 5, 8},
}.items():
    for col in cells:
        core.board[row][col] = (row + col) % 7 + 1

core.piece = Piece("T", rot=0, x=3, y=14)
core.ghost_y = core.ghost_position(core.piece)
core.hold = "S"
core.queue = ["I", "O", "Z", "L", "J"]
core.score = 12345
core.level = 3
core.lines = 25
core.combo = 2
core.b2b = True
core.pieces_placed = 41

data = render_data_from_core(
    core,
    state="playing",
    message="TETRIS!  +1800",
    elapsed=153.0,
    pps=41 / 153,
)

import io
import os

os.environ["LINES"] = "30"  # pretend the terminal is 30 rows tall

buf = io.StringIO()
real_stdout = sys.stdout
sys.stdout = buf
try:
    renderer = AnsiRenderer(color=False, ascii_mode=False)
    renderer.enter()
    renderer.draw(data)
    renderer.exit()
finally:
    sys.stdout = real_stdout

frame = buf.getvalue()
# Strip the screen-clear sequences and resize padding for a compact preview.
frame = frame.replace("\x1b[H", "").replace("\x1b[?1049h", "").replace("\x1b[?25l", "").replace("\x1b[?25h", "").replace("\x1b[?1049l", "")
lines = [ln.rstrip() for ln in frame.split("\r\n") if ln.strip() != ""]
open("docs/screenshot.txt", "w", encoding="utf-8").write("\n".join(lines))
print("\n".join(lines))
