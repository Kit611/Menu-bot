from datetime import datetime, timedelta, timezone

import pytest

from bot.cooking import match_dishes, parse_cooking
from bot.db import CONFIRM_COOKING, COOKING, READY, Database
from bot.dialog import handle_message

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
DISHES = ["Борщ", "Плов", "Гречневая каша", "Уха", "Рагу"]


def make_db():
    db = Database(":memory:")
    for text in ("Начать", ", ".join(DISHES), "1", "17:00", "по москве"):
        handle_message(db, 1, text, now=NOW)
    return db


def issue(db):
    dish_id, name = db.pick_next(1)
    db.commit_issue(1, dish_id)
    return name


def queue(db):
    return [name for _, name, done in db._queue_rows(1) if not done]


@pytest.mark.parametrize("text, expected", [
    ("Сегодня готовлю плов", "плов"), ("я сейчас готовлю: уху!", "уху"),
    ("Сейчас готовлю", ""), ("плов", None),
])
def test_parse_cooking(text, expected):
    assert parse_cooking(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("гречневую кашу", (["Гречневая каша"], None)),
    ("уху и всё", ([], None)),
    ("рагу", (["Рагу"], None)),
    ("плов, уху", (["Плов", "Уха"], None)),
    ("борш", ([], "Борщ")),
    ("пиццу", ([], None)),
])
def test_match(text, expected):
    assert match_dishes(text, DISHES) == expected


@pytest.mark.parametrize("attempt", range(50))
def test_other_dish_moves_to_end_and_offer_returns_later(attempt):
    db = make_db()
    offered = issue(db)
    cooked = queue(db)[1]  # не само предложенное
    handle_message(db, 1, f"готовлю {cooked}", now=NOW)
    assert db.get_current_dish(1) is None
    assert queue(db)[-1] == cooked
    assert queue(db)[0] != offered
    rest = [issue(db) for _ in DISHES]  # все блюда, включая отложенное, по разу
    assert sorted(rest) == sorted(DISHES)


def test_cooking_offered_dish_changes_nothing():
    db = make_db()
    offered = issue(db)
    before = queue(db)
    handle_message(db, 1, f"готовлю {offered}", now=NOW)
    assert queue(db) == before
    assert db.get_current_dish(1) == offered


def test_unknown_dish_postpones_offer():
    db = make_db()
    offered = issue(db)
    answer = handle_message(db, 1, "готовлю пиццу", now=NOW)
    assert offered in answer
    assert issue(db) != offered


def test_before_first_issue_order_is_kept():
    db = make_db()
    handle_message(db, 1, "сегодня готовлю плов", now=NOW)
    assert queue(db)[-1] == "Плов"
    assert issue(db) != "Плов"
    assert queue(db)[-1] == "Плов"


@pytest.mark.parametrize("reply, moved", [("Да", True), ("Нет", False)])
def test_typo_is_confirmed(reply, moved):
    db = make_db()
    handle_message(db, 1, "Сейчас готовлю", now=NOW)
    assert db.get_state(1) == COOKING
    assert "Борщ" in handle_message(db, 1, "борш", now=NOW)
    assert db.get_state(1) == CONFIRM_COOKING
    answer = handle_message(db, 1, reply, now=NOW)
    assert ("Перенёс" in answer) is moved
    assert db.get_state(1) == READY
