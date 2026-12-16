import os
import time

import pytest

from app import monitor
from app.core import state
from app.core.config import get_settings


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "state_dir", str(tmp_path))
    monkeypatch.setattr(get_settings(), "storage_dir", str(tmp_path))
    monkeypatch.setattr(monitor, "api_up", lambda: True)
    return tmp_path


def test_silence_from_the_worker_or_the_backup_is_a_problem(folder):
    now = time.time()
    found = monitor.problems(now, now)
    assert {"worker", "backup"} <= set(found)  # never ran
    state.beat("worker")
    state.beat("backup")
    assert not set(monitor.problems(time.time(), now)) & {"worker", "backup", "api", "errors"}
    for name, hours in (("worker", 1), ("backup", 27)):
        os.utime(folder / name, (now - hours * 3600,) * 2)
    assert {"worker", "backup"} <= set(monitor.problems(now, now))


def test_unexpected_errors_are_counted_once(folder):
    before = time.time() - 5
    state.record_error()
    state.record_error()
    assert state.errors_since(before) == 2 and state.errors_since(time.time() + 1) == 0
    assert "2 unexpected" in monitor.problems(time.time(), before)["errors"]


def test_an_alert_is_sent_when_something_changes_not_every_time():
    told: dict[str, float] = {}
    assert monitor.changes({"api": "down"}, told, 0) == ["down"]
    assert monitor.changes({"api": "down"}, told, 300) == []
    assert monitor.changes({"api": "down"}, told, monitor.REPEAT) == ["down"]
    assert monitor.changes({}, told, monitor.REPEAT + 1) == ["Resolved: api."]
