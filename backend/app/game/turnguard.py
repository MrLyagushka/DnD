"""Ограничения одного хода: модель не должна бить дважды или применять урон поверх атаки."""

import json
import re

from app.db.models import Character, Combat

_MARTIAL = {"warrior", "barbarian", "paladin", "ranger"}
_ONCE_PER_ARGS = {"apply_damage", "heal", "spend_coins"}
_COMPLAINT = re.compile(r"баг|глюк|ошиб|исправ|отмен|откат|верни|несправедлив|неправильн|не так|промах|почему", re.I)


def attacks_per_turn(character: Character) -> int:
    if character.archetype == "monk":
        return 2
    return 2 if character.archetype in _MARTIAL and character.level >= 5 else 1


class TurnGuard:
    def __init__(self, user_text: str) -> None:
        self.asked_fix = bool(_COMPLAINT.search(user_text))
        self.strikes: dict[str, int] = {}
        self.attacks: dict[str, int] = {}
        self.attacked: set[str] = set()  # герои, по которым враг уже бросал в этом ходу
        self.done: set[str] = set()

    @staticmethod
    def _once_key(name: str, args: dict) -> str | None:
        if name in ("roll_loot", "gm_override"):
            return name
        if name in _ONCE_PER_ARGS:
            return name + json.dumps(args, sort_keys=True, ensure_ascii=False)
        return None

    def check(self, name: str, args: dict, actor: Character, combat: Combat | None) -> str | None:
        """Текст отказа или None."""
        if name == "gm_override" and not self.asked_fix:
            return "игрок не жаловался на ошибку и не просил исправить — не меняй ход событий"
        if self._once_key(name, args) in self.done:
            return "это уже сделано в этом ходу, повторно не применяй"
        if name == "apply_damage" and actor.name in self.attacked:
            return "результат вражеской атаки уже применён кодом (промах — урона нет); apply_damage не нужен"
        if name == "enemy_attack" and combat is not None:
            enemy = str(args.get("enemy", "")).casefold()
            limit = next(
                (len(e.get("strikes") or [1]) for e in combat.state["enemies"] if e["name"].casefold() == enemy), 1
            )
            if self.strikes.get(enemy, 0) >= limit:
                return "этот враг уже сделал свои атаки в этом ходу"
        if name == "player_attack" and self.attacks.get(actor.name, 0) >= attacks_per_turn(actor):
            return "герой уже атаковал в этом ходу: дай ответить врагам и остановись"
        return None

    def record(self, name: str, args: dict, result: dict, actor: Character) -> None:
        if "error" in result:
            return
        if key := self._once_key(name, args):
            self.done.add(key)
        if name == "enemy_attack":
            enemy = str(args.get("enemy", "")).casefold()
            self.strikes[enemy] = self.strikes.get(enemy, 0) + 1
            self.attacked.add(result.get("actor_character", actor.name))
        if name == "player_attack":
            self.attacks[actor.name] = self.attacks.get(actor.name, 0) + 1
