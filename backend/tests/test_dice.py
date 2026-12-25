"""Tests for dice notation rolls and d20 ability checks."""

import random

import pytest

from app.game.dice import DiceError, roll_check, roll_dice


def seq_rng(values: list[int]) -> random.Random:
    """Random stub returning a fixed sequence of randint results."""
    rng = random.Random()
    iterator = iter(values)
    rng.randint = lambda a, b: next(iterator)  # type: ignore[method-assign]
    return rng


def test_notation_with_modifier() -> None:
    roll = roll_dice("2d6+3", seq_rng([4, 2]))
    assert roll.rolls == [4, 2]
    assert roll.modifier == 3
    assert roll.total == 9


def test_default_count_and_negative_modifier() -> None:
    roll = roll_dice("d20-1", seq_rng([10]))
    assert roll.rolls == [10]
    assert roll.total == 9


def test_seeded_roll_is_deterministic() -> None:
    first = roll_dice("3d8", random.Random(7))
    second = roll_dice("3d8", random.Random(7))
    assert first == second
    assert all(1 <= r <= 8 for r in first.rolls)


@pytest.mark.parametrize("notation", ["привет", "0d6", "1d1", "2d6+9999", "101d6", "d"])
def test_invalid_notation(notation: str) -> None:
    with pytest.raises(DiceError):
        roll_dice(notation)


def test_check_success_and_dc_shift() -> None:
    result = roll_check("strength", 3, 10, difficulty="hard", rng=seq_rng([12]))
    assert result.dc == 12
    assert result.total == 15
    assert result.success
    easy = roll_check("strength", 3, 10, difficulty="easy", rng=seq_rng([5]))
    assert easy.dc == 8
    assert easy.success


def test_advantage_keeps_higher() -> None:
    result = roll_check("dexterity", 0, 15, advantage=True, rng=seq_rng([3, 18]))
    assert result.rolls == [3, 18]
    assert result.kept == 18
    assert result.success


def test_disadvantage_keeps_lower() -> None:
    result = roll_check("dexterity", 0, 10, disadvantage=True, rng=seq_rng([18, 3]))
    assert result.kept == 3
    assert not result.success


def test_advantage_and_disadvantage_cancel() -> None:
    result = roll_check("wisdom", 0, 10, advantage=True, disadvantage=True, rng=seq_rng([9]))
    assert len(result.rolls) == 1
    assert result.kept == 9


def test_natural_20_always_succeeds() -> None:
    result = roll_check("strength", -5, 30, difficulty="hard", rng=seq_rng([20]))
    assert result.critical
    assert result.success
    assert result.total < result.dc


def test_natural_1_always_fails() -> None:
    result = roll_check("strength", 10, 5, rng=seq_rng([1]))
    assert result.fumble
    assert not result.success
    assert result.total >= result.dc


def test_invalid_check_params() -> None:
    with pytest.raises(DiceError):
        roll_check("strength", 0, 10, difficulty="impossible")
    with pytest.raises(DiceError):
        roll_check("strength", 0, 0)
