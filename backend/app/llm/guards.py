"""Проверки кодом: что разрешил игрок и какой предмет имела в виду модель."""

import re

_YES = {"да", "давай", "ага", "угу", "конечно", "кастую", "используй", "применяй", "хорошо"}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zа-я]+", text.casefold().replace("ё", "е"))


def _same(a: str, b: str) -> bool:
    """Грубое сравнение словоформ по общему началу."""
    if a == b:
        return True
    n = max(4, min(len(a), len(b)) - 2)
    return len(a) >= n and len(b) >= n and a[:n] == b[:n]


def spell_requested(spell: str, user_text: str, last_reply: str = "") -> bool:
    """Назвал ли игрок заклинание сам (или согласился на предложение мастера)."""
    names = _words(spell)
    keys = [w for w in names if len(w) >= 5] or names

    def mentions(text: str) -> bool:
        words = _words(text)
        return any(_same(key, w) for key in keys for w in words)

    if mentions(user_text):
        return True
    said = _words(user_text)
    return 0 < len(said) <= 3 and said[0] in _YES and mentions(last_reply)


def find_item(query: str, inventory: list[str]) -> str | None:
    """Предмет инвентаря по названию в свободной форме; None, если нет или неоднозначно."""
    if query in inventory:
        return query
    wanted = _words(query)
    if not wanted:
        return None

    def covered(item: list[str]) -> bool:
        return all(any(_same(w, i) for i in item) for w in wanted)

    items = {name: _words(name) for name in inventory}
    exact = [n for n, w in items.items() if len(w) == len(wanted) and covered(w)]
    if not exact:
        # «зелье» → «Зелье лечения», но «стрела» не выбрасывает «Колчан стрел»
        exact = [n for n, w in items.items() if w and covered(w) and _same(wanted[0], w[0])]
    return exact[0] if len(exact) == 1 else None
