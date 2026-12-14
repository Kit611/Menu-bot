"""Кнопки под полем ввода. Нажатие отправляет боту подпись кнопки как обычный текст."""
from vkbottle import Keyboard, KeyboardButtonColor, Text

from bot.db import (
    ADDING,
    ASK_TIME,
    ASK_TIMEZONE,
    CONFIRM_COOKING,
    COOKING,
    DELETING,
    WAITING_INTERVAL,
    WAITING_LIST,
)

PRIMARY = KeyboardButtonColor.PRIMARY
SECONDARY = KeyboardButtonColor.SECONDARY
POSITIVE = KeyboardButtonColor.POSITIVE
NEGATIVE = KeyboardButtonColor.NEGATIVE


def button_rows(
    state: str | None, has_dishes: bool, has_schedule: bool, paused: bool = False
) -> list[list[tuple]]:
    """Какие кнопки показывать на текущем шаге диалога."""
    cancel = [("Отмена", SECONDARY)]
    edit = [("Добавить", POSITIVE), ("Удалить", NEGATIVE)]

    if state is None or (state == WAITING_LIST and not has_dishes):
        return [[("Начать", PRIMARY)]]
    if state == CONFIRM_COOKING:
        return [[("Да", POSITIVE), ("Нет", NEGATIVE)], cancel]
    if state in (WAITING_LIST, ADDING, DELETING, COOKING):
        return [cancel]
    if state == WAITING_INTERVAL:
        days = [(label, PRIMARY) for label in ("Каждый день", "Через день", "Каждые 3 дня")]
        # при первой настройке оставляем доступ к списку
        return [days, cancel] if has_schedule else [days, [*edit, ("Мой список", SECONDARY)]]
    if state == ASK_TIME:
        return [[(label, PRIMARY) for label in ("09:00", "12:00", "17:00")], cancel]
    if state == ASK_TIMEZONE:
        return [[("Время по Москве", PRIMARY)], cancel]
    pause = [("Возобновить", POSITIVE)] if paused else [("Пауза", SECONDARY)]
    return [
        [("Что сейчас?", PRIMARY), ("Сейчас готовлю", PRIMARY)],
        edit,
        [("Мой список", SECONDARY), ("Интервал", SECONDARY), *pause],
    ]


def build_keyboard(
    state: str | None, has_dishes: bool, has_schedule: bool, paused: bool = False
) -> str:
    keyboard = Keyboard(one_time=False)
    for index, row in enumerate(button_rows(state, has_dishes, has_schedule, paused)):
        if index:
            keyboard.row()
        for label, color in row:
            keyboard.add(Text(label), color=color)
    return keyboard.get_json()
