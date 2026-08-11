"""Tests for the game layer: state machine, bot, renderers and CLI."""

import random

import pytest

from tetrislab.core import ClearResult, TetrisCore
from tetrislab.game import Game, render_data_from_core, run_bot_game
from tetrislab.input import Key, KeyEvent
from tetrislab.render import AnsiRenderer, RenderData


class StubRenderer:
    def __init__(self):
        self.draws = []
        self.entered = False
        self.exited = False

    def enter(self):
        self.entered = True

    def exit(self):
        self.exited = True

    def draw(self, data):
        self.draws.append(data)

    def size(self):
        return (80, 24)


class StubInput:
    def __init__(self, script=None):
        self.script = list(script or [])
        self.polls = 0

    def poll(self, timeout_ms):
        self.polls += 1
        if self.script:
            return [self.script.pop(0)]
        return []


def play_to_game_over(game, guard=5000):
    """Drive the game with hard drops until it reaches the game-over state."""
    game._update(4.0)  # finish the countdown
    assert game.state == "playing"
    while game.state == "playing" and guard > 0:
        game._handle_keys([KeyEvent(Key.HARD_DROP)])
        game._update(0.01)
        guard -= 1
    assert game.state == "gameover"


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------

def test_menu_to_playing():
    game = Game(StubRenderer(), StubInput(), seed=1)
    assert game.state == "menu"
    game._handle_keys([KeyEvent(Key.CONFIRM)])
    assert game.state == "countdown"
    game._update(10.0)
    assert game.state == "playing"


def test_quit_from_menu():
    game = Game(StubRenderer(), StubInput())
    game._handle_keys([KeyEvent(Key.QUIT)])
    assert game.quit


def test_pause_resume():
    game = Game(StubRenderer(), StubInput(), seed=1)
    game._start_game()
    game.state = "playing"
    game._handle_keys([KeyEvent(Key.PAUSE)])
    assert game.state == "paused"
    game._handle_keys([KeyEvent(Key.PAUSE)])
    assert game.state == "playing"


def test_full_game_to_game_over():
    game = Game(StubRenderer(), StubInput(), seed=1)
    game._start_game()
    play_to_game_over(game)
    assert game.core.score > 0
    assert len(game.core.board) == 22


def test_run_quits_cleanly():
    renderer = StubRenderer()
    game = Game(renderer, StubInput(script=[KeyEvent(Key.QUIT)]))
    game.run()
    assert renderer.entered and renderer.exited


def test_input_ignored_during_flash():
    game = Game(StubRenderer(), StubInput(), seed=1)
    game._start_game()
    game._update(4.0)
    game.flash_timer = 0.3
    piece_before = game.core.piece
    game._handle_keys([KeyEvent(Key.HARD_DROP)])
    assert game.core.piece is piece_before


def test_handle_clear_message():
    game = Game(StubRenderer(), StubInput(), seed=1)
    result = ClearResult(lines=4, rows=(18, 19, 20, 21), combo=0, b2b=True, points=1200)
    game._handle_clear(result)
    assert game.clear_message == "TETRIS!  +1200  B2B!"
    assert game.flash_timer > 0


def test_gameover_name_entry(tmp_path, monkeypatch):
    from tetrislab import highscores

    monkeypatch.setattr(highscores, "_SCORE_FILE", str(tmp_path / "scores.json"))
    game = Game(StubRenderer(), StubInput(), seed=1)
    game._start_game()
    play_to_game_over(game)
    if game._name_entry:
        game._handle_keys([KeyEvent(Key.TEXT, "C")])
        game._handle_keys([KeyEvent(Key.TEXT, "O")])
        game._handle_keys([KeyEvent(Key.CONFIRM)])
        assert game.player_name == "YOUCO"  # default "YOU" is editable
        assert not game._name_entry
        assert game._saved is True


def test_restart_from_gameover():
    game = Game(StubRenderer(), StubInput(), seed=1)
    game._start_game()
    play_to_game_over(game)
    if game._name_entry:
        game._handle_keys([KeyEvent(Key.CONFIRM)])  # finish the name entry
    game._handle_keys([KeyEvent(Key.RESTART)])
    assert game.state == "countdown"
    assert game.core.score == 0


# ---------------------------------------------------------------------------
# Bot
# ---------------------------------------------------------------------------

def test_bot_plays_full_game():
    core = TetrisCore(rng=random.Random(11))
    run_bot_game(core)
    assert core.game_over
    assert core.pieces_placed > 40
    assert core.lines > 0
    assert core.score > 100


def test_bot_deterministic_with_seed():
    a = TetrisCore(rng=random.Random(5))
    b = TetrisCore(rng=random.Random(5))
    run_bot_game(a)
    run_bot_game(b)
    assert a.score == b.score
    assert a.lines == b.lines
    assert a.pieces_placed == b.pieces_placed


def test_choose_move_within_bounds():
    from tetrislab.bot import choose_move

    core = TetrisCore(rng=random.Random(3))
    rot, x = choose_move(core)
    assert 0 <= rot < 4
    assert 0 <= x < 10


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------

def _sample_data():
    grid = [[0] * 10 for _ in range(22)]
    grid[20][0] = 1
    grid[20][1] = 2
    return RenderData(
        grid=grid,
        ghost=[(4, 18), (5, 18), (6, 18), (7, 18)],
        hold="T",
        queue=["I", "O", "S", "Z", "L"],
        score=1234,
        level=3,
        lines=22,
        combo=2,
        b2b=True,
        elapsed=65.0,
        state="playing",
        message="TETRIS!  +1200",
    )


def test_render_data_from_core():
    core = TetrisCore(rng=random.Random(0))
    data = render_data_from_core(core)
    assert isinstance(data, RenderData)
    assert data.score == 0
    assert len(data.queue) == 5


def test_ansi_renderer_playing(capsys):
    renderer = AnsiRenderer(color=True)
    renderer.enter()
    renderer.draw(_sample_data())
    renderer.exit()
    out = capsys.readouterr().out
    assert "\x1b[" in out  # ANSI codes were emitted
    assert "TETRIS!  +1200" in out


def test_ansi_renderer_ascii_mode(capsys):
    renderer = AnsiRenderer(color=False, ascii_mode=True)
    renderer.enter()
    renderer.draw(_sample_data())
    renderer.exit()
    out = capsys.readouterr().out
    assert "\x1b[38;5;" not in out  # no 256-color codes in ASCII mode
    assert "\x1b[9" not in out      # no 16-color codes either
    assert "##" in out              # ASCII fill glyphs
    assert "\u2588" not in out      # no Unicode blocks in ASCII mode


def test_ansi_renderer_menu(capsys):
    renderer = AnsiRenderer(color=True)
    renderer.enter()
    renderer.draw(RenderData(state="menu"))
    renderer.exit()
    out = capsys.readouterr().out
    assert "a terminal tetris" in out
    assert "####" in out  # the pixel-font logo is drawn with glyphs


def test_ansi_renderer_flash_rows(capsys):
    data = _sample_data()
    data.flash_rows = (18, 19, 20, 21)
    renderer = AnsiRenderer(color=True)
    renderer.enter()
    renderer.draw(data)
    renderer.exit()
    assert "\x1b[7m" in capsys.readouterr().out  # reverse-video flash


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def test_cli_version(capsys):
    with pytest.raises(SystemExit) as exc:
        from tetrislab.cli import main

        main(["--version"])
    assert exc.value.code == 0
    assert "tetrislab" in capsys.readouterr().out


def test_cli_highscores(capsys):
    from tetrislab.cli import main

    assert main(["--highscores"]) == 0
    out = capsys.readouterr().out
    assert "SCORE" in out or "no scores yet" in out


def test_cli_demo_headless(capsys):
    from tetrislab.cli import main

    assert main(["--demo", "2", "--seed", "1", "--no-render"]) == 0
    out = capsys.readouterr().out
    assert "1/2" in out
    assert "2/2" in out
    assert "avg score" in out
