"""Отправка блюд по расписанию."""
import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone

from loguru import logger
from vkbottle import VKAPIError

from bot.db import Database

CHECK_EVERY_SECONDS = 20
# пользователь запретил сообщения или ограничил это настройками приватности
UNREACHABLE_CODES = {901, 902}
# ключ сообщества удалён или недействителен
AUTH_CODES = {5, 27}
AUTH_RETRY_SECONDS = 300


class KeyRejected(Exception):
    """ВК не принял ключ сообщества."""

Send = Callable[[int, str], Awaitable[None]]


def next_time(previous: datetime, interval_days: int, now: datetime) -> datetime:
    """Следующая выдача в будущем. Пропущенные за время простоя не копятся."""
    step = timedelta(days=interval_days)
    result = previous + step
    while result <= now:
        result += step
    return result


async def send_due(db: Database, send: Send, now: datetime) -> None:
    """Отправляет блюдо всем, у кого подошло время."""
    for user_id, planned, interval_days in db.get_schedules():
        send_at = datetime.fromisoformat(planned)
        if send_at > now:
            continue
        try:
            dish = db.pick_next(user_id)
            if dish is not None:
                dish_id, name = dish
                await send(user_id, f"Сегодня предлагаю приготовить: {name}")
                db.commit_issue(user_id, dish_id)
        except VKAPIError as error:
            if error.code in AUTH_CODES:
                raise KeyRejected from error
            if error.code not in UNREACHABLE_CODES:
                logger.warning("Не отправил пользователю {}: {}", user_id, error)
                continue  # попробуем на следующей проверке
            logger.info("Пользователь {} не принимает сообщения", user_id)
        except Exception:
            # сбой у одного пользователя не должен останавливать рассылку
            logger.exception("Не отправил пользователю {}", user_id)
            continue
        following = next_time(send_at, interval_days, now)
        db.move_schedule(user_id, planned, following.isoformat())


async def run_sender(db: Database, send: Send) -> None:
    while True:
        try:
            await send_due(db, send, datetime.now(timezone.utc))
        except KeyRejected:
            logger.error(
                "ВК не принимает ключ сообщества (ошибка 5 или 27). Создайте новый ключ, "
                "впишите его в .env и перезапустите бота. Повторю через {} с.",
                AUTH_RETRY_SECONDS,
            )
            await asyncio.sleep(AUTH_RETRY_SECONDS)
            continue
        except Exception:
            logger.exception("Ошибка в цикле рассылки")
        await asyncio.sleep(CHECK_EVERY_SECONDS)
