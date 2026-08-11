"""Local high-score persistence for TETRIS-LAB.

Scores live in ``~/.tetrislab_scores.json`` (a plain JSON file, top 10).
Writes are atomic: write to a temp file, then ``os.replace``.
"""

from __future__ import annotations

import json
import os
import time
from typing import Dict, List

_SCORE_FILE = os.path.join(os.path.expanduser("~"), ".tetrislab_scores.json")
_MAX_SCORES = 10


def _load() -> List[Dict]:
    try:
        with open(_SCORE_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        scores = data.get("scores", []) if isinstance(data, dict) else []
        return [s for s in scores if isinstance(s, dict)][:_MAX_SCORES]
    except (OSError, ValueError, json.JSONDecodeError):
        return []


def load_scores() -> List[Dict]:
    """Return the saved scores, best first."""
    scores = _load()
    scores.sort(key=lambda s: s.get("score", 0), reverse=True)
    return scores[:_MAX_SCORES]


def qualifies(score: int) -> bool:
    if score <= 0:
        return False
    scores = load_scores()
    if len(scores) < _MAX_SCORES:
        return True
    return score > scores[-1].get("score", 0)


def save_score(name: str, score: int, lines: int, level: int, start_level: int) -> int:
    """Insert a score; returns its 1-based rank (0 = didn't make the board)."""
    scores = _load()
    scores.append(
        {
            "name": (name or "YOU")[:12],
            "score": int(score),
            "lines": int(lines),
            "level": int(level),
            "start_level": int(start_level),
            "date": time.strftime("%Y-%m-%d"),
        }
    )
    scores.sort(key=lambda s: s.get("score", 0), reverse=True)
    scores = scores[:_MAX_SCORES]
    try:
        tmp = _SCORE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"scores": scores}, fh, indent=2)
        os.replace(tmp, _SCORE_FILE)
    except OSError:
        pass
    for i, entry in enumerate(scores):
        if entry["score"] == int(score) and entry["name"] == (name or "YOU")[:12]:
            return i + 1
    return 0


def print_table() -> str:
    """Render the high-score table as a plain string (for --highscores)."""
    scores = load_scores()
    if not scores:
        return "no scores yet — play a game!"
    lines = [f"{'#':>3}  {'NAME':<12} {'SCORE':>8} {'LINES':>5} {'LVL':>3}  DATE"]
    lines.append("-" * 46)
    for i, s in enumerate(scores, start=1):
        lines.append(
            f"{i:>3}  {s.get('name', 'YOU'):<12} {s.get('score', 0):>8} "
            f"{s.get('lines', 0):>5} {s.get('level', 1):>3}  {s.get('date', '')}"
        )
    return "\n".join(lines)
