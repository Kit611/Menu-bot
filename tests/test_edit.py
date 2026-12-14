import pytest

from bot.db import ADDING, DELETING, WAITING_INTERVAL, WAITING_LIST, Database
from bot.dialog import handle_message
from bot.main import split_message
from bot.parser import parse_file, parse_text


@pytest.fixture
def db():
    database = Database(":memory:")
    handle_message(database, 1, "Начать")
    handle_message(database, 1, "Борщ, Плов, Каша")
    return database


def test_commas_semicolons_and_brackets():
    text = "Борщ, плов; Салат (огурцы, помидоры)\nКаша,"
    assert parse_text(text) == ["Борщ", "плов", "Салат (огурцы, помидоры)", "Каша"]


def test_file_keeps_one_dish_per_line():
    data = "Рыба, запечённая\nПлов".encode()
    assert parse_file(data, "txt") == ["Рыба, запечённая", "Плов"]


@pytest.mark.parametrize("message", ["Добавить суп, борщ", "добавить:\nсуп\nборщ"])
def test_add_in_one_message(db, message):
    answer = handle_message(db, 1, message)
    assert "Добавил: суп" in answer
    assert db.get_dishes(1) == ["Борщ", "Плов", "Каша", "суп"]
    assert sorted(db.get_queue(1)) == sorted(db.get_dishes(1))


def test_add_in_two_steps_and_by_file(db):
    handle_message(db, 1, "добавить")
    assert db.get_state(1) == ADDING
    handle_message(db, 1, "", ("Суп\nУха".encode(), "txt"))
    assert db.get_dishes(1)[-2:] == ["Суп", "Уха"]
    assert db.get_state(1) == WAITING_INTERVAL


def test_delete_by_names_and_numbers(db):
    handle_message(db, 1, "удалить 1, каша")
    assert db.get_dishes(1) == ["Плов"]


def test_delete_with_typo_asks_again(db):
    handle_message(db, 1, "удалить")
    answer = handle_message(db, 1, "борш")
    assert "Борщ" in answer
    assert db.get_state(1) == DELETING
    assert len(db.get_dishes(1)) == 3


def test_delete_everything_asks_for_new_list(db):
    handle_message(db, 1, "удалить 1,2,3")
    assert db.get_dishes(1) == []
    assert db.get_state(1) == WAITING_LIST


def test_cancel(db):
    handle_message(db, 1, "удалить")
    handle_message(db, 1, "отмена")
    assert db.get_state(1) == WAITING_INTERVAL
    assert len(db.get_dishes(1)) == 3


def test_split_long_message():
    text = "\n".join("x" * 100 for _ in range(100))
    parts = split_message(text)
    assert all(len(part) <= 4000 for part in parts)
    assert "\n".join(parts) == text
