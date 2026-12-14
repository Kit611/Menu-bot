import io

import pytest
from openpyxl import Workbook

from bot.db import WAITING_INTERVAL, WAITING_LIST, Database
from bot.dialog import handle_message
from bot.parser import ListError, parse_file, parse_text


@pytest.fixture
def db():
    return Database(":memory:")


def test_parse_text_cleans_markers_empty_lines_and_duplicates():
    text = "1. Борщ\n\n- Плов\n• борщ\n  Мёд   с орехами \nмед с орехами"
    assert parse_text(text) == ["Борщ", "Плов", "Мёд с орехами"]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1251", "utf-16"])
def test_parse_txt_encodings(encoding):
    assert parse_file("Борщ\r\nПлов".encode(encoding), "TXT") == ["Борщ", "Плов"]


def test_parse_xlsx_takes_first_column():
    book = Workbook()
    for row in (["Борщ", "лишнее"], [None], ["Плов"]):
        book.active.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    assert parse_file(buffer.getvalue(), "xlsx") == ["Борщ", "Плов"]


def test_broken_xlsx():
    with pytest.raises(ListError):
        parse_file(b"not a table", "xlsx")


def test_dialog_saves_list(db):
    handle_message(db, 1, "привет")
    assert db.get_state(1) == WAITING_LIST
    assert db.get_dishes(1) == []

    answer = handle_message(db, 1, "Борщ\nПлов")

    assert "Блюд в списке: 2" in answer
    assert db.get_dishes(1) == ["Борщ", "Плов"]
    assert db.get_state(1) == WAITING_INTERVAL


def test_dialog_accepts_file_and_separates_users(db):
    handle_message(db, 1, "Начать")
    handle_message(db, 2, "Начать")
    handle_message(db, 1, "", ("Суп\nКаша".encode(), "txt"))
    assert db.get_dishes(1) == ["Суп", "Каша"]
    assert db.get_dishes(2) == []


def test_single_line_is_not_a_list(db):
    handle_message(db, 1, "Начать")
    handle_message(db, 1, "что ты умеешь?")
    assert db.get_state(1) == WAITING_LIST


def test_restart_replaces_list(db):
    handle_message(db, 1, "Начать")
    handle_message(db, 1, "Борщ\nПлов")
    handle_message(db, 1, "заново")
    handle_message(db, 1, "Суп\nКаша")
    assert db.get_dishes(1) == ["Суп", "Каша"]
