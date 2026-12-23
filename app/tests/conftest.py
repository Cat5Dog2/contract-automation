"""共通フィクスチャ。"""

import pytest
from itsdangerous import TimestampSigner

from contracts_app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.db"),
        "ANSWERS_PATH": str(tmp_path / "answers.md"),
    })


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def runner(app):
    return app.test_cli_runner()


class Clock:
    def __init__(self):
        self.now = 1_800_000_000

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    """署名の時刻を固定し、任意の秒数だけ進める。"""
    clock = Clock()
    monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda self: clock.now)
    return clock
