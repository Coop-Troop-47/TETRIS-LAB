"""Renderers for TETRIS-LAB.

Two backends draw the same logical layout (board + side panels + overlays):

* :class:`CursesRenderer` — ncurses (built into macOS/Linux; ``windows-curses``
  on Windows). The default when curses imports cleanly.
* :class:`AnsiRenderer` — pure ANSI escape sequences with no dependencies.
  Used as an automatic fallback and on Windows when ``windows-curses`` is not
  installed. Works in Windows Terminal, iTerm2, gnome-terminal, etc.

Both renderers consume a :class:`RenderData` snapshot, so the game layer
produces one data structure and neither renderer cares how it was made.
"""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .core import COLS, PIECE_COLORS, PIECE_COLORS_16, PIECE_TYPES, VISIBLE_ROWS

# ---------------------------------------------------------------------------
# Glyphs
# ---------------------------------------------------------------------------

_BLOCK = {"fill": "\u2588\u2588", "ghost": "\u2591\u2591", "empty": "  "}
_ASCII = {"fill": "##", "ghost": "::", "empty": "  "}
_BORDER_BLOCK = ("\u250c", "\u2510", "\u2514", "\u2518", "\u2500", "\u2502")  # ┌ ┐ └ ┘ ─ │
_BORDER_ASCII = ("+", "+", "+", "+", "-", "|")


# ---------------------------------------------------------------------------
# A tiny 5x5 pixel font for the title screen (and only the letters we need).
# ---------------------------------------------------------------------------

_FONT: Dict[str, Tuple[str, ...]] = {
    "A": (".###.", "#...#", "#####", "#...#", "#...#"),
    "B": ("####.", "#...#", "####.", "#...#", "####."),
    "C": (".####", "#....", "#....", "#....", ".####"),
    "D": ("####.", "#...#", "#...#", "#...#", "####."),
    "E": ("#####", "#....", "####.", "#....", "#####"),
    "F": ("#####", "#....", "####.", "#....", "#...."),
    "G": (".####", "#....", "#.###", "#...#", ".####"),
    "H": ("#...#", "#...#", "#####", "#...#", "#...#"),
    "I": ("..#..", "..#..", "..#..", "..#..", "..#.."),
    "J": ("..###", "...#.", "...#.", "#..#.", ".##.."),
    "K": ("#...#", "#..#.", "###..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#...#", "#...#"),
    "N": ("#...#", "##..#", "#.#.#", "#..##", "#...#"),
    "O": (".###.", "#...#", "#...#", "#...#", ".###."),
    "P": ("####.", "#...#", "####.", "#....", "#...."),
    "Q": (".###.", "#...#", "#...#", "#..#.", ".##.#"),
    "R": ("####.", "#...#", "####.", "#.#..", "#..#."),
    "S": (".####", "#....", ".###.", "....#", "####."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", ".###."),
    "V": ("#...#", "#...#", "#...#", ".#.#.", "..#.."),
    "W": ("#...#", "#...#", "#.#.#", "##.##", "#...#"),
    "X": ("#...#", ".#.#.", "..#..", ".#.#.", "#...#"),
    "Y": ("#...#", ".#.#.", "..#..", "..#..", "..#.."),
    "Z": ("#####", "...#.", "..#..", ".#...", "#####"),
    "-": (".....", ".....", "#####", ".....", "....."),
    ".": (".....", ".....", ".....", ".....", "..#.."),
    "0": (".###.", "#..#.", "#..#.", "#..#.", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "#####"),
    "2": (".###.", "#...#", "...#.", "..#..", "#####"),
    "3": ("#####", "...#.", "..##.", "....#", "####."),
    "4": ("...#.", "..##.", ".#.#.", "#####", "...#."),
    "5": ("#####", "#....", "####.", "....#", "####."),
    "6": (".###.", "#....", "####.", "#...#", ".###."),
    "7": ("#####", "...#.", "..#..", ".#...", ".#..."),
    "8": (".###.", "#...#", ".###.", "#...#", ".###."),
    "9": (".###.", "#...#", ".####", "....#", ".###."),
    " ": (".....", ".....", ".....", ".....", "....."),
}


def compose_text(text: str) -> List[str]:
    """Render a string with the pixel font. Returns 5 lines."""
    lines: List[str] = []
    for row in range(5):
        out = []
        for ch in text.upper():
            glyph = _FONT.get(ch, _FONT[" "])
            out.append(glyph[row])
        lines.append("  ".join(out))
    return lines


def _apply_color(text: str, color_code: Optional[str]) -> str:
    if color_code is None:
        return text
    return f"\x1b[{color_code}m{text}\x1b[0m"


# ---------------------------------------------------------------------------
# Render data
# ---------------------------------------------------------------------------

@dataclass
class RenderData:
    grid: List[List[int]] = field(default_factory=list)      # board + active piece
    ghost: List[Tuple[int, int]] = field(default_factory=list)
    flash_rows: Tuple[int, ...] = ()
    hold: Optional[str] = None
    queue: List[str] = field(default_factory=list)
    score: int = 0
    level: int = 1
    start_level: int = 1
    lines: int = 0
    combo: int = -1
    b2b: bool = False
    pieces: int = 0
    pps: float = 0.0
    elapsed: float = 0.0
    state: str = "menu"       # menu | countdown | playing | paused | gameover
    message: str = ""         # centered overlay text
    sub_message: str = ""     # text under the overlay (e.g. controls hint)
    menu_lines: List[str] = field(default_factory=list)
    player_name: str = "YOU"


class BaseRenderer:
    glyphs = _BLOCK
    border = _BORDER_BLOCK

    def __init__(self, color: bool = True, ascii_mode: bool = False) -> None:
        self.color = color
        self.ascii_mode = ascii_mode
        if ascii_mode:
            self.glyphs = _ASCII
            self.border = _BORDER_ASCII

    def enter(self) -> None:
        raise NotImplementedError

    def exit(self) -> None:
        raise NotImplementedError

    def draw(self, data: RenderData) -> None:
        raise NotImplementedError

    def size(self) -> Tuple[int, int]:
        raise NotImplementedError

    def min_size(self) -> Tuple[int, int]:
        return (46, 26)


# ---------------------------------------------------------------------------
# Curses renderer
# ---------------------------------------------------------------------------

class CursesRenderer(BaseRenderer):
    def __init__(self, color: bool = True, ascii_mode: bool = False) -> None:
        super().__init__(color=color, ascii_mode=ascii_mode)
        self._curses = None
        self._stdscr = None
        self._pairs: Dict[str, int] = {}
        self._pair_count = 1

    # -- lifecycle ---------------------------------------------------------

    def enter(self) -> None:
        import curses
        import locale

        locale.setlocale(locale.LC_ALL, "")
        self._curses = curses
        self._stdscr = curses.initscr()
        curses.start_color()
        curses.use_default_colors()
        curses.curs_set(0)
        curses.noecho()
        self._stdscr.keypad(True)
        # One color pair per piece type + one for the ghost + one for UI.
        for ptype in PIECE_TYPES:
            color = PIECE_COLORS[ptype] if self.color else 7
            curses.init_pair(self._pair_count, color, -1)
            self._pairs[ptype] = self._pair_count
            self._pair_count += 1
        curses.init_pair(self._pair_count, 244 if self.color else 7, -1)
        self._pairs["ghost"] = self._pair_count
        self._pair_count += 1
        curses.init_pair(self._pair_count, 7 if self.color else 7, -1)
        self._pairs["ui"] = self._pair_count
        self._pair_count += 1

    def exit(self) -> None:
        if self._curses is not None and self._stdscr is not None:
            self._curses.endwin()

    def make_input(self):
        """Return the matching input backend for this renderer."""
        from .input import CursesBackend

        return CursesBackend(self._stdscr)

    def size(self) -> Tuple[int, int]:
        if self._stdscr is None:
            return shutil.get_terminal_size()
        return (self._stdscr.getmaxyx()[1], self._stdscr.getmaxyx()[0])

    # -- drawing -------------------------------------------------------------

    def _pair(self, name: str) -> int:
        return self._curses.color_pair(self._pairs.get(name, self._pairs["ui"]))

    def _safe_addstr(self, y: int, x: int, text: str, attr: int = 0) -> None:
        try:
            self._stdscr.addstr(y, x, text, attr)
        except Exception:
            # Terminal too small or unicode glyph unsupported: degrade.
            try:
                self._stdscr.addstr(y, x, text.encode("ascii", "replace").decode())
            except Exception:
                pass

    def _draw_cell(self, y: int, x: int, cell: int, ghost: bool = False, flash: bool = False) -> None:
        if cell == 0:
            self._safe_addstr(y, x, self.glyphs["empty"])
            return
        ptype = PIECE_TYPES[cell - 1]
        attr = self._pair(ptype)
        if flash:
            attr |= self._curses.A_REVERSE
        glyph = self.glyphs["ghost"] if ghost else self.glyphs["fill"]
        self._safe_addstr(y, x, glyph, attr)

    def _draw_board(self, top: int, left: int, data: RenderData) -> None:
        h, w = self._stdscr.getmaxyx()
        board_w = 2 * COLS
        tl, tr, bl, br, hz, vt = self.border
        self._safe_addstr(top, left, tl + hz * (board_w + 2) + tr)
        for row in range(VISIBLE_ROWS):
            y = top + 1 + row
            if y >= h - 1:
                break
            self._safe_addstr(y, left, vt)
            board_row = data.grid[row + 2] if len(data.grid) > row + 2 else [0] * COLS
            ghost_row = {x for x, gy in data.ghost if gy == row + 2}
            flashing = (row + 2) in data.flash_rows
            x = left + 1
            for col in range(COLS):
                if col in ghost_row and board_row[col] == 0:
                    self._draw_cell(y, x, 7, ghost=True)
                else:
                    self._draw_cell(y, x, board_row[col], flash=flashing)
                x += 2
            self._safe_addstr(y, left + 1 + board_w, vt)
        self._safe_addstr(top + 1 + VISIBLE_ROWS, left, bl + hz * (board_w + 2) + br)

    def _draw_piece_mini(self, top: int, left: int, ptype: Optional[str]) -> None:
        from .core import SHAPES

        if ptype is None:
            return
        cells = SHAPES[ptype][0]
        min_x = min(c[0] for c in cells)
        max_x = max(c[0] for c in cells)
        min_y = min(c[1] for c in cells)
        max_y = max(c[1] for c in cells)
        for cy in range(min_y, max_y + 1):
            y = top + cy
            row = ""
            for cx in range(min_x, max_x + 1):
                row += self.glyphs["fill"] if (cx, cy) in cells else self.glyphs["empty"]
            self._safe_addstr(y, left, row, self._pair(ptype))

    def draw(self, data: RenderData) -> None:
        if self._stdscr is None:
            return
        self._stdscr.erase()
        h, w = self._stdscr.getmaxyx()

        if data.state == "menu":
            self._draw_menu(data, h, w)
            self._stdscr.refresh()
            return

        top, left = 1, 2
        panel_left = left + 2 * COLS + 6
        self._draw_board(top, left, data)

        # Side panel: HOLD / NEXT / stats.
        y = top
        if panel_left + 10 < w:
            self._safe_addstr(y, panel_left, "HOLD", self._pair("ui") | self._curses.A_BOLD)
            self._draw_piece_mini(y + 2, panel_left, data.hold)
            y += 7
            self._safe_addstr(y, panel_left, "NEXT", self._pair("ui") | self._curses.A_BOLD)
            y += 2
            for ptype in data.queue[:5]:
                self._draw_piece_mini(y, panel_left + 2, ptype)
                y += 3
            y += 2
            self._safe_addstr(y, panel_left, f"SCORE", self._pair("ui") | self._curses.A_BOLD)
            self._safe_addstr(y + 1, panel_left, f"{data.score:07d}")
            y += 4
            self._safe_addstr(y, panel_left, "LEVEL", self._pair("ui") | self._curses.A_BOLD)
            self._safe_addstr(y + 1, panel_left, f"{data.level:02d}")
            y += 4
            self._safe_addstr(y, panel_left, "LINES", self._pair("ui") | self._curses.A_BOLD)
            self._safe_addstr(y + 1, panel_left, f"{data.lines:03d}")
            y += 4
            if data.combo > 0:
                self._safe_addstr(y, panel_left, f"COMBO x{data.combo + 1}", self._pair("ui"))
                y += 2
            if data.b2b:
                self._safe_addstr(y, panel_left, "B2B!", self._pair("ui"))
                y += 2
            y += 1
            mm, ss = divmod(int(data.elapsed), 60)
            self._safe_addstr(y, panel_left, f"TIME {mm:02d}:{ss:02d}", self._pair("ui"))
            y += 2
            self._safe_addstr(y, panel_left, f"PPS {data.pps:.2f}", self._pair("ui"))

        # Center overlay messages.
        if data.message:
            msg_lines = data.message.split("\n")
            total_h = len(msg_lines) + 2
            my = top + (VISIBLE_ROWS - total_h) // 2
            for i, line in enumerate(msg_lines):
                mx = left + (2 * COLS + 2 - len(line)) // 2
                self._safe_addstr(my + 1 + i, mx, line, self._pair("ui") | self._curses.A_BOLD)

        # Bottom hint bar.
        hint = "L/R move  D soft  SPACE drop  UP rot  Z ccw  C hold  P pause  Q quit"
        if w >= len(hint):
            self._safe_addstr(h - 1, max(0, (w - len(hint)) // 2), hint, self._pair("ui"))

        self._stdscr.refresh()

    def _draw_menu(self, data: RenderData, h: int, w: int) -> None:
        logo = compose_text("TETRIS-LAB")
        total_w = max(len(line) for line in logo)
        top = max(2, (h - 20) // 2)
        left = max(0, (w - total_w) // 2)
        for i, line in enumerate(logo):
            self._safe_addstr(top + i, left, line, self._pair("ui") | self._curses.A_BOLD)
        lines = [
            "",
            "a terminal tetris, engineered like the hardware",
            "",
            "  [ENTER]  play",
            "  [Q]      quit",
            "",
            "left/right   move          down      soft drop",
            "up           rotate        z/x       rotate ccw",
            "space        hard drop     c         hold",
            "p            pause         r         restart",
            "",
            "clear 4 lines for a TETRIS. chain T-spins for B2B.",
            "hold pieces, watch the ghost, survive the gravity.",
        ]
        y = top + 8
        for line in lines:
            self._safe_addstr(y, max(0, (w - len(line)) // 2), line, self._pair("ui"))
            y += 1


# ---------------------------------------------------------------------------
# ANSI renderer (no dependencies)
# ---------------------------------------------------------------------------

class AnsiRenderer(BaseRenderer):
    def __init__(self, color: bool = True, ascii_mode: bool = False) -> None:
        super().__init__(color=color, ascii_mode=ascii_mode)
        self._colors_256 = self._detect_256color()
        self._lines: List[str] = []

    def _detect_256color(self) -> bool:
        if not self.color:
            return False
        term = os.environ.get("TERM", "")
        if "256color" in term or "xterm" in term or "screen" in term:
            return True
        if os.environ.get("COLORTERM"):
            return True
        if sys.platform == "win32":
            return True  # Windows Terminal / modern conhost support 256
        return False

    def _color_for(self, ptype: str) -> Optional[str]:
        if not self.color:
            return None
        if self._colors_256:
            return f"38;5;{PIECE_COLORS.get(ptype, 7)}"
        return f"9{PIECE_COLORS_16.get(ptype, 7)}"

    def _cell_text(self, cell: int, ghost: bool = False, flash: bool = False) -> str:
        if cell == 0:
            return self.glyphs["empty"]
        ptype = PIECE_TYPES[cell - 1]
        code = self._color_for(ptype)
        glyph = self.glyphs["ghost"] if ghost else self.glyphs["fill"]
        if flash and self.color:
            return f"\x1b[7m{_apply_color(glyph, code)}\x1b[0m"
        return _apply_color(glyph, code)

    # -- lifecycle ---------------------------------------------------------

    def _enable_vt_windows(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        except Exception:
            pass

    def enter(self) -> None:
        self._enable_vt_windows()
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H")
        sys.stdout.flush()

    def exit(self) -> None:
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()

    def make_input(self):
        """Return the matching input backend for this renderer."""
        if sys.platform == "win32":
            from .input import WinBackend

            return WinBackend()
        from .input import TermiosBackend

        return TermiosBackend()

    def size(self) -> Tuple[int, int]:
        size = shutil.get_terminal_size(fallback=(80, 24))
        return (size.columns, size.lines)

    # -- drawing ------------------------------------------------------------

    def _put(self, line: str) -> None:
        self._lines.append(line)

    def _draw_board(self, top: int, left: int, data: RenderData) -> None:
        board_w = 2 * COLS
        tl, tr, bl, br, hz, vt = self.border
        while len(self._lines) <= top:
            self._lines.append("")
        self._lines[top] = self._lines[top].ljust(left, " ") + tl + hz * (board_w + 2) + tr
        for row in range(VISIBLE_ROWS):
            y = top + 1 + row
            while len(self._lines) <= y:
                self._lines.append("")
            prefix = self._lines[y][:left].ljust(left, " ")
            board_row = data.grid[row + 2] if len(data.grid) > row + 2 else [0] * COLS
            ghost_row = {x for x, gy in data.ghost if gy == row + 2}
            flashing = (row + 2) in data.flash_rows
            cells = [vt]
            for col in range(COLS):
                if col in ghost_row and board_row[col] == 0:
                    cells.append(self._cell_text(7, ghost=True))
                else:
                    cells.append(self._cell_text(board_row[col], flash=flashing))
            cells.append(vt)
            self._lines[y] = prefix + "".join(cells)

    def _draw_piece_mini(self, top: int, left: int, ptype: Optional[str]) -> None:
        from .core import SHAPES

        if ptype is None:
            return
        cells = SHAPES[ptype][0]
        min_x = min(c[0] for c in cells)
        max_x = max(c[0] for c in cells)
        min_y = min(c[1] for c in cells)
        max_y = max(c[1] for c in cells)
        for cy in range(min_y, max_y + 1):
            y = top + cy
            while len(self._lines) <= y:
                self._lines.append("")
            row = []
            for cx in range(min_x, max_x + 1):
                row.append(self._cell_text(1) if (cx, cy) in cells else self.glyphs["empty"])
            self._lines[y] = self._lines[y].ljust(left, " ") + "".join(row)

    def draw(self, data: RenderData) -> None:
        self._lines = []
        width, height = self.size()

        if data.state == "menu":
            self._draw_menu(data, width)
            self._flush(width, height)
            return

        top, left = 1, 2
        panel_left = left + 2 * COLS + 6
        self._draw_board(top, left, data)
        if panel_left + 10 < width:
            y = top
            self._panel(y, panel_left, "HOLD", data.hold, data, width)
            y += 8
            self._panel(y, panel_left, "NEXT", None, data, width)
            y += 2
            for ptype in data.queue[:5]:
                self._draw_piece_mini(y, panel_left + 2, ptype)
                y += 3
            y += 2
            stats = [
                ("SCORE", f"{data.score:07d}"),
                ("LEVEL", f"{data.level:02d}"),
                ("LINES", f"{data.lines:03d}"),
            ]
            if data.combo > 0:
                stats.append(("COMBO", f"x{data.combo + 1}"))
            if data.b2b:
                stats.append(("B2B", "ACTIVE"))
            mm, ss = divmod(int(data.elapsed), 60)
            stats.append(("TIME", f"{mm:02d}:{ss:02d}"))
            stats.append(("PPS", f"{data.pps:.2f}"))
            for label, value in stats:
                self._put_at(y, panel_left, f"{label} {value}")
                y += 1

        if data.message:
            msg_lines = data.message.split("\n")
            my = top + (VISIBLE_ROWS - len(msg_lines)) // 2
            for i, line in enumerate(msg_lines):
                mx = left + (2 * COLS + 2 - len(line)) // 2
                self._put_at(my + i, mx, line)

        hint = "L/R move  D soft  SPACE drop  UP rot  Z ccw  C hold  P pause  Q quit"
        if width >= len(hint):
            self._put_at(height - 1, max(0, (width - len(hint)) // 2), hint)

        self._flush(width, height)

    def _put_at(self, y: int, x: int, text: str) -> None:
        while len(self._lines) <= y:
            self._lines.append("")
        line = self._lines[y]
        if len(line) < x:
            line = line.ljust(x, " ")
        self._lines[y] = line[:x] + text

    def _panel(self, y: int, x: int, label: str, ptype: Optional[str], data: RenderData, width: int) -> None:
        self._put_at(y, x, f"{label}")
        if ptype is not None:
            self._draw_piece_mini(y + 2, x, ptype)

    def _draw_menu(self, data: RenderData, width: int) -> None:
        logo = compose_text("TETRIS-LAB")
        total_w = max(len(line) for line in logo)
        left = max(0, (width - total_w) // 2)
        for i, line in enumerate(logo):
            self._put_at(i + 2, left, line)
        lines = [
            "",
            "a terminal tetris, engineered like the hardware",
            "",
            "  [ENTER]  play          [Q]  quit",
            "",
            "left/right   move          down      soft drop",
            "up           rotate        z/x       rotate ccw",
            "space        hard drop     c         hold",
            "p            pause         r         restart",
            "",
            "clear 4 lines for a TETRIS. chain T-spins for B2B.",
            "hold pieces, watch the ghost, survive the gravity.",
        ]
        for i, line in enumerate(lines):
            self._put_at(12 + i, max(0, (width - len(line)) // 2), line)

    def _flush(self, width: int, height: int) -> None:
        # Pad/trim to the terminal size so stale content never lingers.
        out = []
        for i in range(height):
            line = self._lines[i] if i < len(self._lines) else ""
            if len(line) < width:
                line += " " * (width - len(line))
            out.append(line[:width])
        sys.stdout.write("\x1b[H" + "\r\n".join(out))
        sys.stdout.flush()
