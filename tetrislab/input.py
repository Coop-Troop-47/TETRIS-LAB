"""Input backends for TETRIS-LAB.

Three backends implement the same tiny interface::

    poll(timeout_ms) -> List[KeyEvent]

* :class:`CursesBackend`   — used with the curses renderer (ncurses on
  Unix/macOS, ``windows-curses`` on Windows).
* :class:`TermiosBackend`  — raw-mode terminal input for the ANSI renderer on
  Unix-like systems (Linux, macOS).
* :class:`WinBackend`      — ``msvcrt`` input for the ANSI renderer on Windows.

Every event carries a semantic :class:`Key` plus an optional character payload
(for text entry), so the game layer never has to care which platform it is
running on.
"""

from __future__ import annotations

import sys
import time
from enum import Enum
from typing import List, NamedTuple, Optional


class Key(str, Enum):
    LEFT = "left"
    RIGHT = "right"
    DOWN = "down"
    ROT_CW = "rot_cw"       # up arrow
    ROT_CCW = "rot_ccw"     # z / ctrl
    HARD_DROP = "hard_drop"  # space
    HOLD = "hold"            # c / shift
    PAUSE = "pause"          # p / esc
    RESTART = "restart"      # r
    QUIT = "quit"            # q
    CONFIRM = "confirm"      # enter
    UP = "up"                # menu navigation
    BACKSPACE = "backspace"
    TEXT = "text"            # any printable character; payload in KeyEvent.char


class KeyEvent(NamedTuple):
    key: Key
    char: str = ""


class BaseInput:
    def poll(self, timeout_ms: float) -> List[KeyEvent]:
        raise NotImplementedError

    def read_text(self, prompt: str) -> str:
        """Blocking single-line text entry (used for the high-score name)."""
        raise NotImplementedError


class CursesBackend(BaseInput):
    """Keyboard input for the curses renderer."""

    _CHAR_KEYS = {
        " ": Key.HARD_DROP,
        "\n": Key.CONFIRM,
        "\r": Key.CONFIRM,
        "\x1b": Key.PAUSE,
        "\x7f": Key.BACKSPACE,
        "\x08": Key.BACKSPACE,
    }
    _NAMED = {
        "KEY_LEFT": Key.LEFT,
        "KEY_RIGHT": Key.RIGHT,
        "KEY_DOWN": Key.DOWN,
        "KEY_UP": Key.UP,
        "KEY_BACKSPACE": Key.BACKSPACE,
        "KEY_ENTER": Key.CONFIRM,
        "KEY_RESIZE": None,
    }

    def __init__(self, window) -> None:
        import curses  # imported lazily so headless mode never touches it

        self._window = window
        self._curses = curses
        window.nodelay(True)
        window.keypad(True)

    def _map(self, ch: int) -> Optional[KeyEvent]:
        if ch == -1:
            return None
        name = self._curses.keyname(ch).decode("utf-8", "replace")
        if name in self._NAMED:
            key = self._NAMED[name]
            return KeyEvent(key) if key is not None else None
        if name.startswith("KEY_"):
            return None
        try:
            char = chr(ch)
        except ValueError:
            return None
        if char in self._CHAR_KEYS:
            return KeyEvent(self._CHAR_KEYS[char])
        lower = char.lower()
        if lower == "q":
            return KeyEvent(Key.QUIT)
        if lower == "p":
            return KeyEvent(Key.PAUSE)
        if lower == "r":
            return KeyEvent(Key.RESTART)
        if lower == "c":
            return KeyEvent(Key.HOLD)
        if lower == "z" or lower == "x":
            return KeyEvent(Key.ROT_CCW)
        if lower == "w":
            return KeyEvent(Key.ROT_CW)
        if char.isprintable():
            return KeyEvent(Key.TEXT, char)
        return None

    def poll(self, timeout_ms: float) -> List[KeyEvent]:
        events: List[KeyEvent] = []
        self._window.timeout(int(timeout_ms))
        while True:
            ch = self._window.getch()
            if ch == -1:
                break
            event = self._map(ch)
            if event is not None:
                events.append(event)
        return events

    def read_text(self, prompt: str) -> str:
        buf: List[str] = []
        while True:
            ch = self._window.getch()
            if ch == -1:
                time.sleep(0.02)
                continue
            event = self._map(ch)
            if event is None:
                continue
            if event.key == Key.CONFIRM:
                return "".join(buf)
            if event.key == Key.BACKSPACE:
                if buf:
                    buf.pop()
            elif event.key == Key.QUIT:
                return "".join(buf)
            elif event.key == Key.TEXT:
                if len(buf) < 12:
                    buf.append(event.char)


class TermiosBackend(BaseInput):
    """Raw-mode stdin reader for Unix-like systems (Linux, macOS)."""

    _SEQUENCES = {
        "\x1b[A": Key.UP,
        "\x1b[B": Key.DOWN,
        "\x1b[C": Key.RIGHT,
        "\x1b[D": Key.LEFT,
        "\x1b[1;5A": Key.ROT_CW,     # ctrl+up
        "\x1b[1;5B": Key.DOWN,        # ctrl+down = soft drop
        "\x1b[1;5C": None,           # ctrl+right (unused)
        "\x1b[1;5D": Key.ROT_CCW,    # ctrl+left
        "\x1bOA": Key.UP,
        "\x1bOB": Key.DOWN,
        "\x1bOC": Key.RIGHT,
        "\x1bOD": Key.LEFT,
        "\x1b": Key.PAUSE,
    }
    _CHAR_KEYS = {
        " ": Key.HARD_DROP,
        "\n": Key.CONFIRM,
        "\r": Key.CONFIRM,
        "\x7f": Key.BACKSPACE,
        "\x08": Key.BACKSPACE,
    }

    def __init__(self) -> None:
        import termios  # noqa: F401  (import error => not a Unix system)
        import tty

        self._tty = tty
        self._termios = termios
        self._fd = sys.stdin.fileno()
        self._old = termios.tcgetattr(self._fd)
        self._buf = ""

    def _enter_raw(self) -> None:
        self._tty.setraw(self._fd)

    def _restore(self) -> None:
        try:
            self._termios.tcsetattr(self._fd, self._termios.TCSADRAIN, self._old)
        except Exception:
            pass

    def _read_available(self, timeout_ms: float) -> str:
        import select

        chunks = ""
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            readable, _, _ = select.select([self._fd], [], [], remaining)
            if not readable:
                break
            try:
                data = sys.stdin.buffer.read(1).decode("utf-8", "replace")
            except Exception:
                data = ""
            if not data:
                break
            chunks += data
            if data != "\x1b" and not chunks.startswith("\x1b["):
                break
        return chunks

    def _map_char(self, char: str) -> Optional[KeyEvent]:
        if char in self._CHAR_KEYS:
            return KeyEvent(self._CHAR_KEYS[char])
        lower = char.lower()
        if lower == "q":
            return KeyEvent(Key.QUIT)
        if lower == "p":
            return KeyEvent(Key.PAUSE)
        if lower == "r":
            return KeyEvent(Key.RESTART)
        if lower == "c":
            return KeyEvent(Key.HOLD)
        if lower == "z" or lower == "x":
            return KeyEvent(Key.ROT_CCW)
        if lower == "w":
            return KeyEvent(Key.ROT_CW)
        if char.isprintable():
            return KeyEvent(Key.TEXT, char)
        return None

    def poll(self, timeout_ms: float) -> List[KeyEvent]:
        self._enter_raw()
        try:
            self._buf += self._read_available(timeout_ms)
            events: List[KeyEvent] = []
            while self._buf:
                matched = False
                for seq, key in sorted(self._SEQUENCES.items(), key=lambda kv: -len(kv[0])):
                    if self._buf.startswith(seq):
                        self._buf = self._buf[len(seq):]
                        if key is not None:
                            events.append(KeyEvent(key))
                        matched = True
                        break
                if matched:
                    continue
                char, self._buf = self._buf[0], self._buf[1:]
                event = self._map_char(char)
                if event is not None:
                    events.append(event)
            return events
        finally:
            self._restore()

    def read_text(self, prompt: str) -> str:
        buf: List[str] = []
        while True:
            events = self.poll(30)
            for event in events:
                if event.key == Key.CONFIRM:
                    return "".join(buf)
                if event.key == Key.BACKSPACE:
                    if buf:
                        buf.pop()
                elif event.key == Key.TEXT:
                    if len(buf) < 12:
                        buf.append(event.char)


class WinBackend(BaseInput):
    """``msvcrt``-based input for the ANSI renderer on Windows."""

    _SCAN_CODES = {
        b"H": Key.UP,
        b"P": Key.DOWN,
        b"K": Key.LEFT,
        b"M": Key.RIGHT,
        b"s": Key.ROT_CW,     # ctrl+up (legacy conhost)
        b"r": Key.ROT_CCW,    # ctrl+left
    }
    _CHAR_KEYS = {
        " ": Key.HARD_DROP,
        "\r": Key.CONFIRM,
        "\n": Key.CONFIRM,
        "\x08": Key.BACKSPACE,
    }

    def __init__(self) -> None:
        import msvcrt  # noqa: F401  (import error => not Windows)

        self._msvcrt = msvcrt

    def _map_char(self, char: str) -> Optional[KeyEvent]:
        if char in self._CHAR_KEYS:
            return KeyEvent(self._CHAR_KEYS[char])
        lower = char.lower()
        if lower == "q":
            return KeyEvent(Key.QUIT)
        if lower == "p":
            return KeyEvent(Key.PAUSE)
        if lower == "r":
            return KeyEvent(Key.RESTART)
        if lower == "c":
            return KeyEvent(Key.HOLD)
        if lower == "z" or lower == "x":
            return KeyEvent(Key.ROT_CCW)
        if lower == "w":
            return KeyEvent(Key.ROT_CW)
        if char.isprintable():
            return KeyEvent(Key.TEXT, char)
        return None

    def _read_available(self, timeout_ms: float) -> List[KeyEvent]:
        import msvcrt

        events: List[KeyEvent] = []
        deadline = time.monotonic() + timeout_ms / 1000.0
        while time.monotonic() < deadline:
            if not msvcrt.kbhit():
                time.sleep(0.002)
                continue
            first = msvcrt.getwch()
            if first in ("\x00", "\xe0"):
                if msvcrt.kbhit():
                    scan = msvcrt.getwch().encode("latin-1", "replace")
                    mapped = self._SCAN_CODES.get(scan)
                    if mapped is not None:
                        events.append(KeyEvent(mapped))
            else:
                event = self._map_char(first)
                if event is not None:
                    events.append(event)
        return events

    def poll(self, timeout_ms: float) -> List[KeyEvent]:
        return self._read_available(timeout_ms)

    def read_text(self, prompt: str) -> str:
        buf: List[str] = []
        while True:
            for event in self.poll(30):
                if event.key == Key.CONFIRM:
                    return "".join(buf)
                if event.key == Key.BACKSPACE:
                    if buf:
                        buf.pop()
                elif event.key == Key.TEXT:
                    if len(buf) < 12:
                        buf.append(event.char)
