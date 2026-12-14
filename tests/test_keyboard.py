import json

from bot.db import ADDING, READY, WAITING_LIST
from bot.keyboard import build_keyboard


def labels(state, has_dishes=True, has_schedule=True):
    data = json.loads(build_keyboard(state, has_dishes, has_schedule))
    return [button["action"]["label"] for row in data["buttons"] for button in row]


def test_buttons_depend_on_step():
    assert labels(WAITING_LIST, has_dishes=False) == ["Начать"]
    assert labels(WAITING_LIST) == ["Отмена"]
    assert labels(ADDING) == ["Отмена"]
    assert labels(READY) == ["Что сейчас?", "Сейчас готовлю", "Добавить", "Удалить", "Мой список", "Интервал", "Пауза"]


def test_pause_button_switches():
    data = json.loads(build_keyboard(READY, True, True, paused=True))
    names = [b["action"]["label"] for row in data["buttons"] for b in row]
    assert "Возобновить" in names and "Пауза" not in names
