"""Record a full bot game and encode it as an MP4 demo video.

Runs the heuristic bot while capturing a RenderData snapshot after every
action (rotation, movement, falling, lock), renders each snapshot to a bitmap
via the ANSI renderer + Pillow, and encodes the sequence with ffmpeg
(system ffmpeg, or the bundled binary from imageio-ffmpeg).

Usage:
    python tools/make_video.py [--out TETRIS-LAB-demo.mp4] [--seed 7] [--fps 30]
"""

from __future__ import annotations

import argparse
import io
import os
import random
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tetrislab.core import TetrisCore
from tetrislab.game import render_data_from_core
from tetrislab.render import AnsiRenderer, RenderData

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_FRAMES_PER_ACTION = 3


class Recorder:
    """Pretends to be a renderer: captures RenderData snapshots instead."""

    def __init__(self) -> None:
        self.frames: list = []
        self._clock = 0.0

    def capture(self, core: TetrisCore) -> None:
        self._clock += 0.1
        data = render_data_from_core(
            core,
            state="playing",
            elapsed=self._clock,
            pps=core.pieces_placed / self._clock if self._clock > 0 else 0.0,
        )
        self.frames.append(data)

    def draw(self, data: RenderData) -> None:
        self.frames.append(data)


def play_for_video(core: TetrisCore, recorder: Recorder) -> None:
    """Drive a bot game, capturing a frame after every action."""
    from tetrislab.bot import choose_move

    while not core.game_over and core.piece is not None:
        rot, x = choose_move(core)
        guard = 0
        while core.piece is not None and core.piece.rot != rot and guard < 4:
            core.rotate(1)
            guard += 1
            recorder.capture(core)
        if core.piece is not None:
            dx = x - core.piece.x
            step = 1 if dx > 0 else -1
            for _ in range(abs(dx)):
                if not core.move(step):
                    break
                recorder.capture(core)
        if core.piece is not None:
            while not core.collides(core.piece.with_offset(dy=1)):
                core.soft_drop_step()
                recorder.capture(core)
            core.hard_drop()
            recorder.capture(core)


def _text_frame(data: RenderData) -> str:
    """Render a RenderData snapshot through the ANSI renderer, ANSI stripped."""
    buf = io.StringIO()
    real = sys.stdout
    sys.stdout = buf
    try:
        renderer = AnsiRenderer(color=False, ascii_mode=False)
        renderer.enter()
        renderer.draw(data)
        renderer.exit()
    finally:
        sys.stdout = real
    raw = buf.getvalue()
    return _ANSI_RE.sub("", raw)


def _font(size: int):
    from PIL import ImageFont

    candidates = [
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/cour.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _frame_to_image(text: str, scale: int = 2):
    from PIL import Image, ImageDraw

    lines = [ln.rstrip("\r\n") for ln in text.splitlines() if ln.strip() != ""]
    font = _font(15)
    ascent, descent = font.getmetrics()
    line_h = ascent + descent + 2
    char_w = max(8, int(font.getlength("M")))
    width = max(len(ln) for ln in lines) * char_w
    height = len(lines) * line_h
    img = Image.new("RGB", (width * scale, height * scale), (8, 8, 12))
    draw = ImageDraw.Draw(img)
    y = 2
    for ln in lines:
        draw.text((2, y), ln, fill=(205, 210, 220), font=font)
        y += line_h
    return img.resize((width * scale, height * scale), Image.NEAREST)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="TETRIS-LAB-demo.mp4")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()

    try:
        from PIL import Image
    except ImportError:
        print("Pillow is required: pip install pillow", file=sys.stderr)
        return 1

    # -- play the game and record ------------------------------------------
    core = TetrisCore(rng=random.Random(args.seed))
    recorder = Recorder()
    play_for_video(core, recorder)
    print(f"recorded {len(recorder.frames)} action frames "
          f"(score={core.score}, lines={core.lines}, pieces={core.pieces_placed})")

    # -- build the frame sequence ------------------------------------------
    menu = RenderData(state="menu")
    over = render_data_from_core(core, state="gameover", message="GAME OVER")

    sequence = (
        [menu] * (args.fps)                      # 1s title screen
        + [f for f in recorder.frames for _ in range(_FRAMES_PER_ACTION)]
        + [over] * (args.fps * 2)                # 2s game-over card
    )
    print(f"encoding {len(sequence)} video frames at {args.fps}fps ...")

    images = []
    for i, data in enumerate(sequence):
        images.append(_frame_to_image(_text_frame(data)))
        if (i + 1) % 100 == 0:
            print(f"  rendered {i + 1}/{len(sequence)}")

    # -- encode with ffmpeg -------------------------------------------------
    ffmpeg = None
    try:
        import imageio_ffmpeg

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        import shutil

        ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        print("ffmpeg not found — install it or `pip install imageio-ffmpeg`", file=sys.stderr)
        return 1

    import subprocess

    out = args.out
    cmd = [
        ffmpeg, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{images[0].width}x{images[0].height}",
        "-r", str(args.fps), "-i", "-",
        "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "medium",
        "-movflags", "+faststart", out,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    assert proc.stdin is not None
    for img in images:
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        print(f"ffmpeg failed with exit code {rc}", file=sys.stderr)
        return 1
    size = os.path.getsize(out)
    print(f"wrote {out} ({size / 1e6:.1f} MB, {images[0].width}x{images[0].height}, {args.fps}fps)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
