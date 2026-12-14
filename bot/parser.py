"""Разбор списка блюд из текста и файлов."""
import io
import re

from openpyxl import load_workbook

MAX_DISHES = 200
MAX_NAME_LENGTH = 100
SUPPORTED_EXTENSIONS = ("txt", "xlsx")

# "1. ", "2) ", "- ", "• " в начале строки
LIST_MARKER = re.compile(r"^\s*(?:\d+[.)]\s+|[-*•–—]\s*)")


# перенос строки, ";" или "," — но не запятая внутри скобок
TEXT_SEPARATOR = re.compile(r"[\n;]|,(?![^()\n]*\))")


class ListError(ValueError):
    """Текст ошибки показывается пользователю."""


def dish_key(name: str) -> str:
    """Ключ для сравнения названий: без учёта регистра и буквы «ё»."""
    return name.lower().replace("ё", "е")


def clean_lines(lines: list[str]) -> list[str]:
    """Убирает нумерацию, пустые строки и дубли."""
    result, seen = [], set()
    for line in lines:
        name = " ".join(LIST_MARKER.sub("", line).split())
        key = dish_key(name)
        if not name or key in seen:
            continue
        if len(name) > MAX_NAME_LENGTH:
            raise ListError(f"Слишком длинное название: «{name[:30]}…»")
        seen.add(key)
        result.append(name)
    if len(result) > MAX_DISHES:
        raise ListError(f"Слишком много блюд, максимум {MAX_DISHES}.")
    return result


def parse_text(text: str) -> list[str]:
    """Сообщение пользователя: блюда в столбик или через запятую."""
    return clean_lines(TEXT_SEPARATOR.split(text))


def decode_txt(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ("utf-16",)
    else:
        # cp1251 нужен для файлов из старого «Блокнота» Windows
        encodings = ("utf-8-sig", "cp1251")
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ListError("Не получилось прочитать файл. Сохраните его в UTF-8.")


def parse_xlsx(data: bytes) -> list[str]:
    """Берёт первый столбец первого листа."""
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows = book.worksheets[0].iter_rows(max_col=1, values_only=True)
        lines = [str(row[0]) for row in rows if row and row[0] is not None]
        book.close()
    except Exception as error:  # openpyxl кидает разные типы на битых файлах
        raise ListError("Не получилось открыть таблицу. Это точно .xlsx?") from error
    return clean_lines(lines)


def parse_file(data: bytes, ext: str) -> list[str]:
    ext = ext.lower()
    if ext == "txt":
        return clean_lines(decode_txt(data).splitlines())
    if ext == "xlsx":
        return parse_xlsx(data)
    raise ListError("Поддерживаются только файлы .txt и .xlsx.")
