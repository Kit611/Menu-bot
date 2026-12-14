"""Разбор интервала и времени, расчёт даты следующей выдачи."""
import re
from datetime import datetime, timedelta

MAX_INTERVAL_DAYS = 30
MOSCOW_OFFSET = 180  # смещение от UTC в минутах

DAYS_PATTERN = re.compile(r"(?:(?:раз в|каждые)\s+)?(\d{1,2})(?:\s*(?:день|дня|дней))?")
TIME_PATTERN = re.compile(r"(?:в\s+)?(\d{1,2})(?:[:.\- ](\d{2}))?")


def parse_interval(text: str) -> int | None:
    text = " ".join(text.lower().split())
    if text in ("каждый день", "ежедневно"):
        return 1
    if text == "через день":
        return 2
    match = DAYS_PATTERN.fullmatch(text)
    if match and 1 <= int(match[1]) <= MAX_INTERVAL_DAYS:
        return int(match[1])
    return None


def parse_time(text: str) -> tuple[int, int] | None:
    match = TIME_PATTERN.fullmatch(text.strip().lower())
    if not match:
        return None
    hour, minute = int(match[1]), int(match[2] or 0)
    return (hour, minute) if hour < 24 and minute < 60 else None


def offset_from_local_time(local: tuple[int, int], now_utc: datetime) -> int:
    """Смещение пояса по тому, сколько сейчас времени у пользователя."""
    diff = local[0] * 60 + local[1] - (now_utc.hour * 60 + now_utc.minute)
    diff = round(diff / 15) * 15
    return (diff + 600) % 1440 - 600  # диапазон от UTC-10 до UTC+14


def first_send_at(send_time: str, offset: int, now_utc: datetime) -> datetime:
    """Ближайший момент (в UTC), когда у пользователя будет send_time."""
    hour, minute = map(int, send_time.split(":"))
    local_now = now_utc + timedelta(minutes=offset)
    target = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= local_now:
        target += timedelta(days=1)
    return target - timedelta(minutes=offset)


def describe_interval(days: int) -> str:
    if days == 1:
        return "каждый день"
    if days == 2:
        return "через день"
    if days % 10 == 1 and days != 11:
        word = "день"
    elif days % 10 in (2, 3, 4) and days not in (12, 13, 14):
        word = "дня"
    else:
        word = "дней"
    return f"раз в {days} {word}"
