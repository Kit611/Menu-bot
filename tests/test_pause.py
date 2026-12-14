import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from vkbottle import VKAPIError

from bot.db import READY, Database
from bot.dialog import handle_message
from bot.sender import KeyRejected, send_due

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
FIRST = datetime(2026, 12, 11, 14, 0, tzinfo=timezone.utc)  # 17:00 по Москве


@pytest.fixture
def db():
    database = Database(":memory:")
    for text in ("Начать", "Борщ, Плов, Каша", "1", "17:00", "по москве"):
        handle_message(database, 1, text, now=NOW)
    return database


def run(db, now, error=None):
    sent = []

    async def send(user_id, text):
        if error:
            raise error
        sent.append(text)

    asyncio.run(send_due(db, send, now))
    return sent


def test_pause_stops_sending_and_resume_does_not_flood(db):
    assert "на паузу" in handle_message(db, 1, "Пауза", now=NOW)
    assert run(db, FIRST + timedelta(days=3)) == []
    assert db.get_state(1) == READY

    later = FIRST + timedelta(days=3, hours=5)  # 20:00 по Москве
    assert "возобновлена" in handle_message(db, 1, "Возобновить", now=later)
    assert run(db, later) == []  # пропущенное не отправляется задним числом
    assert len(run(db, FIRST + timedelta(days=4))) == 1


def test_pause_edge_cases(db):
    assert "и так работает" in handle_message(db, 1, "возобновить", now=NOW)
    handle_message(db, 1, "пауза", now=NOW)
    assert "уже на паузе" in handle_message(db, 1, "пауза", now=NOW)


def test_changing_interval_keeps_pause(db):
    handle_message(db, 1, "пауза", now=NOW)
    handle_message(db, 1, "Интервал", now=NOW)
    handle_message(db, 1, "2", now=NOW)
    answer = handle_message(db, 1, "18:00", now=NOW)
    assert "на паузе" in answer
    assert run(db, FIRST + timedelta(days=5)) == []


def test_rejected_key_is_reported_not_swallowed(db):
    error = VKAPIError[27](error_msg="group auth failed", request_params=[])
    with pytest.raises(KeyRejected):
        run(db, FIRST, error=error)
    assert db.get_user(1)["next_send_at"] == FIRST.isoformat()  # попробуем снова с новым ключом
