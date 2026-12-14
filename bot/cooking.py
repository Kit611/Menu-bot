"""Разбор сообщения «сейчас готовлю …» и поиск блюда в списке."""
import re
from difflib import get_close_matches

from bot.parser import dish_key, parse_text

COOKING_PHRASE = re.compile(
    r"(?:я\s+)?(?:(?:сегодня|сейчас)\s+)?(?:я\s+)?(?:готовлю|приготовлю|буду готовить)"
    r"(?![а-яё])[\s:—-]*(.*)",
    re.IGNORECASE | re.DOTALL,
)
# «кашу» -> «каша», «гречневую» -> «гречневая»
ACCUSATIVE = ((r"ую\b", "ая"), (r"юю\b", "яя"), (r"у\b", "а"), (r"ю\b", "я"))


def parse_cooking(text: str) -> str | None:
    """Названия после «готовлю»; None — это другое сообщение."""
    match = COOKING_PHRASE.fullmatch(text.strip())
    return match[1].strip(" .!") if match else None


def _to_nominative(key: str) -> str:
    words = []
    for word in key.split():
        for pattern, replacement in ACCUSATIVE:
            word, changed = re.subn(pattern, replacement, word)
            if changed:
                break
        words.append(word)
    return " ".join(words)


def match_dishes(text: str, dishes: list[str]) -> tuple[list[str], str | None]:
    """Возвращает (найденные блюда, похожее блюдо для уточнения)."""
    by_key = {dish_key(name): name for name in dishes}

    def find(item: str) -> str | None:
        key = dish_key(item)
        return by_key.get(key) or by_key.get(_to_nominative(key))

    whole = find(text.strip())  # название целиком, даже если в нём есть запятая
    if whole:
        return [whole], None

    items = parse_text(text)
    found = list(dict.fromkeys(name for name in map(find, items) if name))
    if found:
        return found, None

    for item in items:
        key = _to_nominative(dish_key(item))
        similar = get_close_matches(key, by_key, n=1, cutoff=0.7)
        if similar:
            return [], by_key[similar[0]]
    return [], None
