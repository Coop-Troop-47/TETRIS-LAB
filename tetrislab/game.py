"""Game orchestration for TETRIS-LAB.

The :class:`Game` class runs the interactive loop: it owns the state machine
(menu / countdown / playing / paused / game over), applies input to the core
engine, animates line clears, persists high scores and drives the renderer.

This module also hosts :func:`run_bot_game`, the headless bot loop used by
``--demo`` and by the test-suite to exercise the full engine end-to-end.
"""

from __future__ import annotations

import math
import random
import time
from typing import List, Optional

from . import highscores
from .core import TetrisCore, ClearResult
from .input import Key, KeyEvent
from .render import RenderData

CLEAR_NAMES = {1: "SINGLE!", 2: "DOUBLE!", 3: "TRIPLE!", 4: "TETRIS!"}
TSPIN_NAMES = {0: "T-SPIN!", 1: "T-SPIN SINGLE!", 2: "T-SPIN DOUBLE!", 3: "T-SPIN TRIPLE!"}

FLASH_SECONDS = 0.5
MESSAGE_SECONDS = 1.1
COUNTDOWN_SECONDS = 3.6


def render_data_from_core(core: TetrisCore, state: str = "playing", **overrides) -> RenderData:
    """Build a RenderData snapshot from a core (used by the bot demo too)."""
    data = RenderData(
        grid=core.grid(),
        ghost=core.ghost_cells(),
        hold=core.hold,
        queue=core.queue[:5],
        score=core.score,
        level=core.level,
        start_level=core.start_level,
        lines=core.lines,
        combo=core.combo,
        b2b=core.b2b,
        pieces=core.pieces_placed,
        state=state,
    )
    for key, value in overrides.items():
        setattr(data, key, value)
    return data


class Game:
    """Interactive single-player game. Owns the state machine and the loop."""

    def __init__(
        self,
        renderer,
        input_backend,
        start_level: int = 1,
        player_name: str = "YOU",
        seed: Optional[int] = None,
    ) -> None:
        self.renderer = renderer
        self.input = input_backend
        self.start_level = max(1, start_level)
        self.player_name = player_name[:12] or "YOU"
        self.rng = random.Random(seed)

        self.core = TetrisCore(rng=self.rng, start_level=self.start_level)
        self.state = "menu"
        self.countdown = 0.0
        self.elapsed = 0.0
        self.flash_rows: tuple = ()
        self.flash_timer = 0.0
        self.clear_message = ""
        self.message_timer = 0.0
        self.quit = False
        self._name_entry = False
        self._saved = False

    # -- main loop ----------------------------------------------------------

    def run(self) -> int:
        """Run the game loop until the player quits. Returns final score."""
        self.renderer.enter()
        try:
            last = time.monotonic()
            while not self.quit:
                now = time.monotonic()
                dt = min(now - last, 0.1)
                last = now
                keys = self.input.poll(16)
                self._handle_keys(keys)
                self._update(dt)
                self.renderer.draw(self._render_data())
                time.sleep(0.003)
        finally:
            self.renderer.exit()
        return self.core.score

    # -- state transitions ----------------------------------------------------

    def _start_game(self) -> None:
        self.core = TetrisCore(rng=self.rng, start_level=self.start_level)
        self.state = "countdown"
        self.countdown = COUNTDOWN_SECONDS
        self.elapsed = 0.0
        self.flash_rows = ()
        self.flash_timer = 0.0
        self.clear_message = ""
        self.message_timer = 0.0
        self._name_entry = False
        self._saved = False

    def _restart(self) -> None:
        self._start_game()

    def _to_menu(self) -> None:
        self.state = "menu"
        self.flash_rows = ()
        self.flash_timer = 0.0
        self.clear_message = ""

    def _handle_clear(self, result: ClearResult) -> None:
        if result.lines:
            self.flash_rows = result.rows
            self.flash_timer = FLASH_SECONDS
        if result.tspin or result.lines:
            if result.tspin:
                name = TSPIN_NAMES.get(result.lines, "T-SPIN!")
            else:
                name = CLEAR_NAMES.get(result.lines, "CLEAR!")
            msg = f"{name}  +{result.points}"
            if result.b2b:
                msg += "  B2B!"
            if result.combo > 0:
                msg += f"  COMBO x{result.combo + 1}"
            self.clear_message = msg
            self.message_timer = MESSAGE_SECONDS

    # -- input ---------------------------------------------------------------

    def _handle_keys(self, events: List[KeyEvent]) -> None:
        for event in events:
            key = event.key
            if self.state == "menu":
                if key == Key.CONFIRM:
                    self._start_game()
                elif key == Key.QUIT:
                    self.quit = True
            elif self.state == "countdown":
                if key == Key.QUIT:
                    self.quit = True
            elif self.state == "playing":
                self._handle_play_key(key)
            elif self.state == "paused":
                if key in (Key.PAUSE, Key.CONFIRM):
                    self.state = "playing"
                elif key == Key.RESTART:
                    self._restart()
                elif key == Key.QUIT:
                    self.quit = True
            elif self.state == "gameover":
                self._handle_gameover_key(event)

    def _handle_play_key(self, key: Key) -> None:
        # Input is ignored during the line-clear flash (brief and intentional).
        if self.flash_timer > 0 and key not in (Key.PAUSE, Key.QUIT, Key.RESTART):
            return
        if key == Key.LEFT:
            self.core.move(-1)
        elif key == Key.RIGHT:
            self.core.move(1)
        elif key == Key.DOWN:
            self.core.soft_drop_step()
        elif key == Key.ROT_CW:
            self.core.rotate(1)
        elif key == Key.ROT_CCW:
            self.core.rotate(-1)
        elif key == Key.HARD_DROP:
            self._handle_clear(self.core.hard_drop())
        elif key == Key.HOLD:
            self.core.hold_piece()
        elif key == Key.PAUSE:
            self.state = "paused"
        elif key == Key.RESTART:
            self._restart()
        elif key == Key.QUIT:
            self.quit = True

    def _handle_gameover_key(self, event: KeyEvent) -> None:
        key = event.key
        if self._name_entry:
            if key == Key.CONFIRM:
                self._finish_name_entry()
            elif key == Key.BACKSPACE:
                self.player_name = self.player_name[:-1]
            elif key == Key.TEXT and len(self.player_name) < 12:
                self.player_name += event.char
            elif key == Key.QUIT:
                self._finish_name_entry()
            return
        if key == Key.CONFIRM:
            self._to_menu()
        elif key == Key.RESTART:
            self._restart()
        elif key == Key.QUIT:
            self.quit = True

    def _finish_name_entry(self) -> None:
        if not self._saved:
            self._saved = True
            highscores.save_score(
                self.player_name, self.core.score, self.core.lines,
                self.core.level, self.core.start_level,
            )
        self._name_entry = False

    # -- update ---------------------------------------------------------------

    def _update(self, dt: float) -> None:
        if self.state == "countdown":
            self.countdown -= dt
            if self.countdown <= 0.0:
                self.state = "playing"
        elif self.state == "playing":
            if self.flash_timer > 0.0:
                self.flash_timer -= dt
                if self.flash_timer <= 0.0:
                    self.flash_rows = ()
            if self.message_timer > 0.0:
                self.message_timer -= dt
                if self.message_timer <= 0.0:
                    self.clear_message = ""
            # Gravity pauses during the flash, as in the Guideline.
            if self.flash_timer <= 0.0:
                self.elapsed += dt
                result = self.core.tick(dt)
                if result is not None:
                    self._handle_clear(result)
                if self.core.game_over:
                    self._enter_gameover()

    def _enter_gameover(self) -> None:
        self.state = "gameover"
        self.flash_rows = ()
        self.flash_timer = 0.0
        qualifies = highscores.qualifies(self.core.score)
        self._name_entry = qualifies
        self._saved = False
        if not qualifies:
            self._saved = True

    # -- rendering --------------------------------------------------------------

    def _message(self) -> str:
        if self.state == "countdown":
            remaining = int(math.ceil(self.countdown))
            return "GO!" if remaining <= 0 else str(remaining)
        if self.state == "paused":
            return "PAUSED\n\n[p] resume   [r] restart   [q] quit"
        if self.state == "gameover":
            head = "NEW HIGH SCORE!" if self._saved and self.core.score > 0 else "GAME OVER"
            lines = [head, "", f"score  {self.core.score}", f"lines  {self.core.lines}", f"level  {self.core.level}"]
            if self._name_entry:
                lines += ["", "your name:", self.player_name + "\u2588"]
            else:
                lines += ["", "[enter] menu   [r] restart"]
            return "\n".join(lines)
        if self.state == "playing":
            return self.clear_message
        return ""

    def _render_data(self) -> RenderData:
        pps = self.core.pieces_placed / self.elapsed if self.elapsed > 0 else 0.0
        return render_data_from_core(
            self.core,
            state=self.state,
            flash_rows=self.flash_rows,
            message=self._message(),
            elapsed=self.elapsed,
            pps=pps,
            player_name=self.player_name,
        )


def run_bot_game(
    core: TetrisCore,
    renderer=None,
    frame_dt: float = 0.05,
    seed: Optional[int] = None,
) -> TetrisCore:
    """Drive a core to game over using the heuristic bot.

    With a renderer, the game is drawn each frame (watchable ``--demo`` mode);
    without one it runs as fast as possible (headless smoke test).
    """
    from .bot import choose_move

    rng = core.rng
    while not core.game_over:
        if core.piece is None:
            break
        rot, x = choose_move(core)
        guard = 0
        while core.piece is not None and core.piece.rot != rot and guard < 4:
            core.rotate(1)
            guard += 1
        if core.piece is not None:
            dx = x - core.piece.x
            step = 1 if dx > 0 else -1
            for _ in range(abs(dx)):
                if not core.move(step):
                    break
        if core.piece is not None:
            core.hard_drop()
        if renderer is not None:
            data = render_data_from_core(core)
            renderer.draw(data)
            time.sleep(frame_dt)
    return core
