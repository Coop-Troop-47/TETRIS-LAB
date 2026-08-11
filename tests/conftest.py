"""Shared pytest fixtures for TETRIS-LAB tests."""

import pytest


@pytest.fixture(autouse=True)
def tmp_scores(tmp_path, monkeypatch):
    """Redirect the high-score file to a temp path so tests never touch the
    real ~/.tetrislab_scores.json."""
    from tetrislab import highscores

    monkeypatch.setattr(highscores, "_SCORE_FILE", str(tmp_path / "scores.json"))
