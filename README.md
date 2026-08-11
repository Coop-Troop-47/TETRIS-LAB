# TETRIS-LAB

A cross-platform, terminal-native ASCII Tetris — engineered like the hardware.

TETRIS-LAB is a fully-featured Tetris that runs in any terminal on macOS,
Windows and Linux. It implements the Tetris Guideline properly: SRS rotation
with wall kicks, a 7-bag randomizer, hold, ghost piece, T-spins, combo and
back-to-back scoring, lock delay and a real gravity curve. It renders through
ncurses when available and falls back to pure ANSI escape sequences with zero
dependencies, so it runs even where nothing is installed.

```
┌──────────────────────┐  HOLD
  │                    │
  │                    │      ████
  │                    │    ████
  │                    │
  │                    │
  │                    │
  │                    │
  │                    │    NEXT
  │   TETRIS!  +1800
  │                    │
  │                    │      ████████
  │                    │
  │        ██          │      ████
  │      ██████        │      ████
  │██      ████    ██  │
  │    ████    ████  ██│      ████
  │████    ████    ████│        ████
  │████████  ████████  │
  │  ████████    ██████│          ██
  │                    │      ██████
                              ██
                              ██████
                            SCORE 0012345
      L/R move  D soft  SPACE drop  UP rot  Z ccw  C hold  P pause  Q quit
```

## Features

- **Real rotation** — SRS rotation with the official wall-kick tables
  (including the I-piece kicks). Floor kicks work; T-spins are detected via
  the 3-corner rule.
- **Guideline randomizer** — 7-bag, so no long droughts and no repeats until
  the bag is exhausted.
- **Hold + 5-piece next queue + ghost piece** — plan your stack.
- **Guideline scoring** — single/double/triple/tetris, T-spin single/double/
  triple, combo bonuses, back-to-back (1.5x) for consecutive tetris/T-spins,
  soft-drop and hard-drop points.
- **Gravity curve** — the classic `(0.8 − (l−1)·0.007)^(l−1)` seconds-per-row
  formula; levels rise every 10 lines.
- **Lock delay** — 0.5s with reset-on-move (capped at 15 resets), so slides
  and spins behave like real Tetris.
- **Polish** — line-clear flash animation, countdown, pause screen, stats
  (PPS, time, max combo), persistent top-10 high scores with name entry.
- **Two renderers** — ncurses when available; otherwise a pure-ANSI renderer
  that works in Windows Terminal, iTerm2, gnome-terminal, kitty, etc. No
  third-party runtime dependencies.
- **Pure ASCII mode** — `--ascii` swaps the Unicode blocks for `##`/`::`
  glyphs, for terminals that can't do Unicode.
- **A bot** — `tetris --demo` runs the built-in heuristic bot live (or
  headless), which doubles as a full engine smoke test.
- **Tests** — 50 unit/integration tests covering rotation, kicks, clearing,
  scoring, the bag, the bot and the renderers, run on macOS/Windows/Linux in CI.

## Install

Requires Python 3.9+.

```bash
# from a checkout
python -m venv .venv
.venv/bin/pip install -e .        # Windows: .venv\Scripts\pip install -e .

# or directly
pip install -e .
```

On Windows the curses backend is used when `windows-curses` is installed
(`pip install -e ".[curses-win]"`); otherwise the ANSI backend is selected
automatically — no install required.

## Play

```bash
tetris                # or: python -m tetrislab
```

| Key | Action |
|-----|--------|
| ← → | move |
| ↓   | soft drop |
| ↑ / W | rotate clockwise |
| Z / X | rotate counter-clockwise |
| Space | hard drop |
| C | hold |
| P | pause |
| R | restart |
| Q | quit |

### Options

```
tetris [--start-level N] [--name NAME] [--ascii] [--no-color]
       [--backend auto|curses|ansi] [--demo [N]] [--no-render] [--seed N]
       [--highscores] [--version]
```

```bash
tetris --start-level 5          # start at level 5
tetris --ascii                  # pure ASCII glyphs
tetris --demo                   # watch the bot play
tetris --demo 20 --no-render    # headless bot benchmark (great for CI)
tetris --highscores             # print the local high-score table
```

## Architecture

```
tetrislab/
├── core.py        # engine: pieces, SRS + kicks, board, 7-bag, scoring, lock delay
├── render.py      # CursesRenderer + AnsiRenderer, pixel-font title logo
├── input.py       # CursesBackend / TermiosBackend / WinBackend -> KeyEvent
├── game.py        # state machine (menu/countdown/play/pause/game over), bot loop
├── bot.py         # heuristic bot (holes / height / bumpiness / lines)
├── highscores.py  # atomic JSON top-10 persistence
└── cli.py         # argument parsing + backend selection
```

The engine (`core.py`) is pure logic with no I/O — every rule is unit-testable
and runs headless. Renderers consume a `RenderData` snapshot, so adding a new
frontend (a GUI, a web export, a video recorder) never touches gameplay code.

## Testing

```bash
pip install pytest
pytest tests/ -v
```

CI runs the full suite on Ubuntu, macOS and Windows (Python 3.9–3.12) plus a
headless bot benchmark.

## License

MIT — see [LICENSE](LICENSE). Built by Cooper Matthews.
