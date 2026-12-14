import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from vkbottle import VKAPIError

from bot.db import Database
from bot.dialog import handle_message
from bot.sender import send_due

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)  # 15:00 по Москве
FIRST = datetime(2026, 12, 11, 14, 0, tzinfo=timezone.utc)  # 17:00 по Москве
DISHES = ["Борщ", "Плов", "Каша", "Уха"]


@pytest.fixture
def db():
    database = Database(":memory:")
    for text in ("Начать", ", ".join(DISHES), "1", "17:00", "по москве"):
        handle_message(database, 1, text, now=NOW)
    return database


def run(db, now, error=None):
    sent = []

    async def send(user_id, text):
        if error:
            raise error
        sent.append(text.split(": ")[1])

    asyncio.run(send_due(db, send, now))
    return sent


def planned(db):
    return datetime.fromisoformat(db.get_user(1)["next_send_at"])


def test_nothing_before_time(db):
    assert run(db, FIRST - timedelta(seconds=1)) == []


def test_sends_once_and_moves_schedule(db):
    sent = run(db, FIRST)
    assert len(sent) == 1
    assert run(db, FIRST) == []
    assert planned(db) == FIRST + timedelta(days=1)
    assert sent[0] in handle_message(db, 1, "Что сейчас?", now=FIRST)
    assert db.get_current_dish(1) == sent[0]


def test_no_repeats_in_round_and_between_rounds(db):
    sent = [run(db, FIRST + timedelta(days=day))[0] for day in range(40)]
    for start in range(0, 40, 4):
        assert sorted(sent[start:start + 4]) == sorted(DISHES)
    assert all(a != b for a, b in zip(sent, sent[1:]))


def test_missed_days_are_not_accumulated(db):
    assert len(run(db, FIRST + timedelta(days=5, hours=1))) == 1
    assert planned(db) == FIRST + timedelta(days=6)


def test_network_error_retries(db):
    run(db, FIRST, error=ConnectionError())
    assert planned(db) == FIRST
    assert len(run(db, FIRST)) == 1


def test_blocked_user_is_skipped_until_next_time(db):
    run(db, FIRST, error=VKAPIError[901](error_msg="denied", request_params=[]))
    assert planned(db) == FIRST + timedelta(days=1)


def test_deleting_current_dish(db):
    name = run(db, FIRST)[0]
    handle_message(db, 1, f"удалить {name}", now=FIRST)
    assert db.get_current_dish(1) is None
    assert run(db, FIRST + timedelta(days=1))[0] != name
