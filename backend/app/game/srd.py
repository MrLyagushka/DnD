"""Бестиарий и лут: статблоки и предметы из SRD 5.1, таблицы выпадения — свои (data/*.json).

Данные о монстрах и магических предметах взяты из System Reference Document 5.1
(Wizards of the Coast LLC, лицензия CC-BY-4.0).
"""

import difflib
import json
import random
import re
from pathlib import Path

from app.game.dice import roll_dice

_DATA = Path(__file__).parent / "data"
MONSTERS: dict[str, dict] = json.loads((_DATA / "monsters.json").read_text(encoding="utf-8"))["monsters"]
LOOT: dict = json.loads((_DATA / "loot.json").read_text(encoding="utf-8"))

LOOT_KINDS = ("pocket", "lair", "hoard")
_COPPER = {"gp": 100, "sp": 10, "cp": 1}
_PURSE_RE = re.compile(r"^Монеты: (?:(\d+) зм)?(?:, )?(?:(\d+) см)?(?:, )?(?:(\d+) мм)?$")


def _norm(text: str) -> str:
    return " ".join(str(text).casefold().replace("ё", "е").split())


_ALIASES = {_norm(alias): key for key, m in MONSTERS.items() for alias in (key, m["name"], m["name_en"])}


def find_monster(query: str) -> str | None:
    """Ключ монстра по русскому/английскому названию; None, если точного нет."""
    return _ALIASES.get(_norm(query))


def suggest_monsters(query: str) -> list[str]:
    wanted = _norm(query)
    close = [a for a in _ALIASES if wanted and wanted in a]
    close += difflib.get_close_matches(wanted, list(_ALIASES), n=5, cutoff=0.6)
    return list(dict.fromkeys(MONSTERS[_ALIASES[a]]["name"] for a in close))[:5]


def safe_cr(level: int, party_size: int = 1) -> float:
    """Грубый ориентир CR, посильного героям (соло-игроку нужны слабые враги)."""
    return max(0.25, level * party_size / 4)


def statblock(key: str) -> dict:
    return {"monster": key, **MONSTERS[key]}


def _tier(value: float) -> int:
    return 1 if value <= 4 else 2 if value <= 10 else 3


def roll_loot(kind: str, cr: float, level: int, rng: random.Random | None = None) -> dict:
    """Бросить добычу. Ярус не выше яруса героя: завышенным CR лут не накрутить."""
    if kind not in LOOT_KINDS:
        raise ValueError(f"kind: один из {', '.join(LOOT_KINDS)}")
    rng = rng or random.Random()
    table = LOOT["tiers"][str(min(_tier(cr), _tier(level)))][kind]
    coins = {coin: roll_dice(notation, rng).total for coin, notation in table["coins"].items()}
    items = [
        dict(rng.choice(LOOT["items"][rarity])) for chance, rarity in table["drops"] if rng.randint(1, 100) <= chance
    ]
    return {"coins": coins, "items": items}


def format_coins(coins: dict) -> str:
    names = {"gp": "зм", "sp": "см", "cp": "мм"}
    return ", ".join(f"{coins[c]} {names[c]}" for c in names if coins.get(c))


def _purse(inventory: list[str]) -> tuple[int | None, dict]:
    for i, item in enumerate(inventory):
        match = _PURSE_RE.match(item)
        if match and any(match.groups()):
            return i, dict(zip(_COPPER, (int(g or 0) for g in match.groups()), strict=True))
    return None, dict.fromkeys(_COPPER, 0)


def _with_purse(inventory: list[str], index: int | None, coins: dict) -> list[str]:
    result = list(inventory)
    text = format_coins(coins)
    if index is None:
        return [*result, f"Монеты: {text}"] if text else result
    if text:
        result[index] = f"Монеты: {text}"
    else:
        result.pop(index)
    return result


def add_coins(inventory: list[str], coins: dict) -> list[str]:
    index, have = _purse(inventory)
    return _with_purse(inventory, index, {c: have[c] + coins.get(c, 0) for c in _COPPER})


def spend_coins(inventory: list[str], coins: dict) -> list[str]:
    """Списать монеты со сдачей; ValueError, если денег не хватает."""
    index, have = _purse(inventory)
    price = sum(coins.get(c, 0) * v for c, v in _COPPER.items())
    total = sum(have[c] * v for c, v in _COPPER.items())
    if price <= 0:
        raise ValueError("укажи сумму больше нуля")
    if price > total:
        raise ValueError(f"не хватает монет: есть {format_coins(have) or 'ничего'}")
    rest = total - price
    return _with_purse(inventory, index, {"gp": rest // 100, "sp": rest % 100 // 10, "cp": rest % 10})
