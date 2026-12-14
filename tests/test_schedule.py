import sqlite3
from datetime import datetime, timezone

import pytest

from bot.db import ASK_TIME, ASK_TIMEZONE, READY, WAITING_INTERVAL, Database
from bot.dialog import handle_message
from bot.schedule import offset_from_local_time, parse_interval, parse_time

NOW = datetime(2026, 12, 11, 12, 20, tzinfo=timezone.utc)  # 15:20 по Москве


@pytest.fixture
def db():
    database = Database(":memory:")
    say(database, "Начать")
    say(database, "Борщ, Плов")
    return database


def say(db, text):
    return handle_message(db, 1, text, now=NOW)


@pytest.mark.parametrize("text, days", [
    ("Каждый день", 1), ("через день", 2), ("Каждые 3 дня", 3), ("2", 2),
    ("раз в 10 дней", 10), ("0", None), ("31", None), ("иногда", None),
])
def test_parse_interval(text, days):
    assert parse_interval(text) == days


@pytest.mark.parametrize("text, value", [
    ("17:00", (17, 0)), ("в 9.30", (9, 30)), ("8", (8, 0)), ("24:00", None), ("12:70", None),
])
def test_parse_time(text, value):
    assert parse_time(text) == value


@pytest.mark.parametrize("local, offset", [((15, 22), 180), ((19, 20), 420), ((0, 20), 720)])
def test_offset(local, offset):
    assert offset_from_local_time(local, NOW) == offset


def test_full_setup(db):
    assert db.get_state(1) == WAITING_INTERVAL
    say(db, "Через день")
    assert db.get_state(1) == ASK_TIME
    say(db, "17:00")
    assert db.get_state(1) == ASK_TIMEZONE
    answer = say(db, "15:20")
    assert "через день в 17:00" in answer
    assert "11.12 в 17:00" in answer
    assert db.get_state(1) == READY
    assert db.get_user(1)["next_send_at"] == "2026-12-11T14:00:00+00:00"


def test_change_keeps_timezone_and_cancel_keeps_old_schedule(db):
    for text in ("1", "12:00", "Время по Москве"):
        answer = say(db, text)
    assert "12.12 в 12:00" in answer  # сегодняшние 12:00 уже прошли

    say(db, "Интервал")
    say(db, "5")
    say(db, "Отмена")
    assert db.get_user(1)["interval_days"] == 1

    say(db, "Интервал")
    say(db, "5")
    say(db, "18:00")
    assert db.get_state(1) == READY
    assert db.get_user(1)["interval_days"] == 5


def test_old_database_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE users (user_id INTEGER PRIMARY KEY, state TEXT NOT NULL)")
    old.execute("INSERT INTO users VALUES (1, 'waiting_interval')")
    old.commit()
    old.close()
    database = Database(str(path))
    assert database.get_state(1) == WAITING_INTERVAL
    assert not database.has_schedule(1)
