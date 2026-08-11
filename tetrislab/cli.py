"""TETRIS-LAB command-line entry point.

Run ``tetris`` for the game. See ``tetris --help`` for every option.
"""

from __future__ import annotations

import argparse
import random
import sys
from typing import List, Optional

from . import __version__, highscores
from .core import TetrisCore


def _build_renderer(args) -> tuple:
    """Return (renderer, input_backend) honouring --backend/--ascii/--no-color."""
    from .render import AnsiRenderer, CursesRenderer

    use_curses = args.backend in ("auto", "curses")
    if use_curses:
        try:
            import curses  # noqa: F401

            renderer = CursesRenderer(color=not args.no_color, ascii_mode=args.ascii)
            return renderer, renderer.make_input()
        except ImportError:
            if args.backend == "curses":
                print("curses is not available on this system (install windows-curses on Windows).",
                      file=sys.stderr)
                sys.exit(1)
        except Exception:
            if args.backend == "curses":
                raise
    renderer = AnsiRenderer(color=not args.no_color, ascii_mode=args.ascii)
    return renderer, renderer.make_input()


def _run_demo(args) -> int:
    """Headless (or rendered) bot games. Returns 0 on success."""
    count = args.demo
    rng = random.Random(args.seed)
    renderer = None
    if args.render and sys.stdout.isatty():
        from .render import AnsiRenderer

        renderer = AnsiRenderer(color=not args.no_color, ascii_mode=args.ascii)
        renderer.enter()

    from .game import run_bot_game

    results: List[tuple] = []
    try:
        for i in range(count):
            core = TetrisCore(rng=rng, start_level=args.start_level)
            core = run_bot_game(core, renderer=renderer, seed=args.seed)
            results.append(
                (core.score, core.lines, core.level, core.pieces_placed, core.max_combo)
            )
            if renderer is None:
                print(
                    f"game {i + 1:>3}/{count}: score={core.score:>7}  "
                    f"lines={core.lines:>4}  level={core.level:>3}  "
                    f"pieces={core.pieces_placed:>4}  max_combo={core.max_combo}",
                    flush=True,
                )
    finally:
        if renderer is not None:
            renderer.exit()

    if renderer is None and results:
        scores = [r[0] for r in results]
        lines = [r[1] for r in results]
        print("-" * 52)
        print(
            f"avg score {sum(scores) // len(scores):>7}   "
            f"best {max(scores):>7}   "
            f"total lines {sum(lines)}"
        )
    return 0


def _run_interactive(args) -> int:
    from .game import Game

    renderer, input_backend = _build_renderer(args)
    game = Game(
        renderer,
        input_backend,
        start_level=args.start_level,
        player_name=args.name or "YOU",
        seed=args.seed,
    )
    game.run()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tetris",
        description="TETRIS-LAB — a cross-platform terminal ASCII Tetris. "
        "SRS rotation, wall kicks, T-spins, hold, ghost piece, combo/B2B scoring.",
        epilog="controls: arrows/WASD move & rotate, space hard drop, "
        "C hold, P pause, R restart, Q quit",
    )
    parser.add_argument("--version", action="version", version=f"tetrislab {__version__}")
    parser.add_argument(
        "--start-level", "-l", type=int, default=1, metavar="N",
        help="start at level N (default 1); gravity follows the Guideline curve",
    )
    parser.add_argument(
        "--name", "-n", default=None, metavar="NAME",
        help="player name used for the high-score table (default: YOU)",
    )
    parser.add_argument(
        "--ascii", action="store_true",
        help="pure ASCII glyphs (##/::) instead of Unicode blocks",
    )
    parser.add_argument(
        "--no-color", action="store_true",
        help="disable ANSI/curses colors",
    )
    parser.add_argument(
        "--backend", choices=("auto", "curses", "ansi"), default="auto",
        help="renderer backend (default: curses when available, ANSI otherwise)",
    )
    parser.add_argument(
        "--demo", nargs="?", const=1, type=int, default=None, metavar="N",
        help="run N games played by the built-in bot (default 1); "
        "renders live on a TTY, headless otherwise",
    )
    parser.add_argument(
        "--no-render", action="store_true",
        help="force headless demo even on a TTY",
    )
    parser.add_argument(
        "--seed", type=int, default=None, metavar="N",
        help="seed the RNG for reproducible runs",
    )
    parser.add_argument(
        "--highscores", action="store_true",
        help="print the local high-score table and exit",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.highscores:
        print(highscores.print_table())
        return 0

    args.render = not args.no_render
    if args.demo is not None:
        return _run_demo(args)
    return _run_interactive(args)


if __name__ == "__main__":
    sys.exit(main())
