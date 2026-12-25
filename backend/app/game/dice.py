"""Dice rolls and ability checks: all arithmetic lives in code, not the LLM."""

import random
import re
from dataclasses import dataclass

from app.game.rules import DC_SHIFT

_NOTATION = re.compile(r"^(\d*)d(\d+)([+-]\d+)?$", re.IGNORECASE)


class DiceError(ValueError):
    """Raised for invalid dice notation or check parameters."""


@dataclass(frozen=True)
class DiceRoll:
    """Result of a dice-notation roll like 2d6+3."""

    notation: str
    rolls: list[int]
    modifier: int
    total: int


@dataclass(frozen=True)
class CheckResult:
    """Result of a d20 ability check against a DC."""

    ability: str
    rolls: list[int]
    kept: int
    modifier: int
    total: int
    dc: int
    success: bool
    critical: bool
    fumble: bool


def roll_dice(notation: str, rng: random.Random | None = None) -> DiceRoll:
    """Roll dice in NdM(+K) notation (e.g. d20, 1d8+2, 2d6-1).

    Args:
        notation: Dice expression; count defaults to 1.
        rng: Optional Random instance for deterministic tests.

    Returns:
        Individual rolls, the flat modifier and the total.

    Raises:
        DiceError: If the notation is invalid or out of demo limits.
    """
    match = _NOTATION.match(notation.strip())
    if not match:
        raise DiceError(f"неверная нотация кубиков: {notation!r}")
    count = int(match.group(1) or 1)
    sides = int(match.group(2))
    modifier = int(match.group(3) or 0)
    if not 1 <= count <= 100:
        raise DiceError("количество кубиков: от 1 до 100")
    if not 2 <= sides <= 1000:
        raise DiceError("граней у кубика: от 2 до 1000")
    if abs(modifier) > 1000:
        raise DiceError("модификатор слишком большой")
    rng = rng or random.Random()
    rolls = [rng.randint(1, sides) for _ in range(count)]
    return DiceRoll(notation=notation.strip(), rolls=rolls, modifier=modifier, total=sum(rolls) + modifier)


def roll_check(
    ability: str,
    modifier: int,
    dc: int,
    difficulty: str = "normal",
    advantage: bool = False,
    disadvantage: bool = False,
    rng: random.Random | None = None,
    crit_min: int = 20,
) -> CheckResult:
    """Roll a d20 ability check; difficulty shifts the DC.

    Natural 20 always succeeds, natural 1 always fails. Advantage and
    disadvantage cancel each other out (as in 5e).

    Args:
        ability: Ability key (for display in the result card).
        modifier: Ability modifier added to the d20.
        dc: Base difficulty class before the difficulty shift.
        difficulty: easy / normal / hard.
        advantage: Roll two d20, keep the higher.
        disadvantage: Roll two d20, keep the lower.
        rng: Optional Random instance for deterministic tests.
        crit_min: Lowest natural roll counting as a critical (Champion fighter: 19/18).

    Returns:
        Full check result for the UI card.

    Raises:
        DiceError: If difficulty or dc is invalid.
    """
    if difficulty not in DC_SHIFT:
        raise DiceError(f"неизвестная сложность: {difficulty}")
    if not 1 <= dc <= 30:
        raise DiceError("DC: от 1 до 30")
    rng = rng or random.Random()
    two = advantage != disadvantage
    rolls = [rng.randint(1, 20) for _ in range(2 if two else 1)]
    kept = rolls[0]
    if two:
        kept = max(rolls) if advantage else min(rolls)
    shifted_dc = dc + DC_SHIFT[difficulty]
    total = kept + modifier
    critical = kept >= crit_min
    fumble = kept == 1
    success = critical or (not fumble and total >= shifted_dc)
    return CheckResult(
        ability=ability,
        rolls=rolls,
        kept=kept,
        modifier=modifier,
        total=total,
        dc=shifted_dc,
        success=success,
        critical=critical,
        fumble=fumble,
    )
