import pytest

from app.llm.guards import find_item, spell_requested
from app.llm.sanitize import StreamSanitizer, strip_mechanics

NAMES = {"remove_item", "cast_spell", "heal"}


@pytest.mark.parametrize(
    "leak",
    [
        '<tool_call>{"name": "remove_item", "arguments": {"item": "Зелье лечения"}}</tool_call>',
        "<tool_call>\n<function=remove_item>\n<parameter=item>\nЗелье лечения\n</parameter>\n</function>\n</tool_call>",
        'remove_item(item="Зелье лечения")',
        '*remove_item* {"item": "Зелье лечения"}',
    ],
)
def test_textual_call_is_executed_not_shown(leak: str) -> None:
    san = StreamSanitizer(NAMES)
    text = f"Склянка пуста. {leak}"
    shown = "".join(san.feed(text[i : i + 3]) for i in range(0, len(text), 3)) + san.flush()
    assert shown.strip() == "Склянка пуста."
    assert san.calls == [("remove_item", {"item": "Зелье лечения"})]


@pytest.mark.parametrize(
    "junk",
    ["<think>план</think>", "[механика: бой [1]]", "\nМеханика: HP -3", '{"hp": 3, "max_hp": 9}'],
)
def test_service_fields_removed(junk: str) -> None:
    assert strip_mechanics(f"Дверь скрипит. {junk}") == "Дверь скрипит."


def test_find_item() -> None:
    inventory = ["Зелье лечения", "Колчан стрел", "Кинжалы"]
    assert find_item("зелье", inventory) == "Зелье лечения"
    assert find_item("зелья лечения", inventory) == "Зелье лечения"
    assert find_item("кинжал", inventory) == "Кинжалы"
    assert find_item("стрела", inventory) is None
    assert find_item("Меч", inventory) is None


def test_spell_requested() -> None:
    assert spell_requested("Огненный снаряд", "бью огненным снарядом")
    assert spell_requested("Огненный снаряд", "да, давай", "Применить огненный снаряд?")
    assert not spell_requested("Огненный снаряд", "атакую гоблина посохом")
