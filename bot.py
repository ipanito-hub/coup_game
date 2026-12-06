# bot.py — Умный оценочный ИИ для «Переворота» (Coup)
import random
from engine_v2 import ACTION_ROLE, BLOCKERS, ACTION_NAMES

RU_TO_EN_ACTION = {v: k for k, v in ACTION_NAMES.items()}


class Bot:
    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.level = self.rng.choice(["easy", "medium", "hard"])
        self.mood = self.rng.uniform(0.3, 0.7)  # Склонность к агрессии и риску

    def _bluff_multiplier(self):
        return {"easy": 0.20, "medium": 0.50, "hard": 0.80}[self.level]

    def _base_challenge(self):
        return {"easy": 0.10, "medium": 0.25, "hard": 0.45}[self.level]

    def _base_block_bluff(self):
        return {"easy": 0.05, "medium": 0.15, "hard": 0.30}[self.level]

    def _base_block_challenge(self):
        return {"easy": 0.08, "medium": 0.20, "hard": 0.40}[self.level]

    def drift_mood(self, delta):
        self.mood = max(0.0, min(1.0, self.mood + delta))

    # ---------- Оспаривание действий ----------
    def decide_challenge(self, action, callback, game=None):
        en_action = RU_TO_EN_ACTION.get(action, action)
        role = ACTION_ROLE.get(en_action)
        if not role:
            callback(False)
            return

        revealed = 0
        if game:
            revealed = sum(1 for p in game.players for c in p.revealed if c == role)

        # Если на столе уже видны все 3 копии роли — 100% блеф!
        if revealed >= 3:
            callback(True)
            return

        # Чем больше копий роли открыто, тем выше шанс оспаривания
        chance = self._base_challenge() + 0.25 * revealed + 0.15 * (self.mood - 0.5)
        chance = max(0.02, min(0.95, chance))
        yes = self.rng.random() < chance
        if yes:
            self.drift_mood(+0.1)
        callback(yes)

    # ---------- Блокировка ----------
    def decide_block(self, action, my_hand, callback, game=None):
        en_action = RU_TO_EN_ACTION.get(action, action)
        roles = BLOCKERS.get(en_action, [])
        if not roles:
            callback(None)
            return

        # Честная блокировка имеющейся картой
        for r in roles:
            if r in my_hand:
                callback(r)
                return

        # Блеф-блокировка (особенно если грозит гибель от убийства)
        chance = self._base_block_bluff() + 0.15 * (self.mood - 0.5)
        if en_action == "assassinate" and len(my_hand) == 1:
            # При угрозе вылета бот блефует Княжной с удвоенным шансом
            chance += 0.35

        chance = max(0.0, min(0.70, chance))
        if self.rng.random() < chance:
            callback(self.rng.choice(roles))
        else:
            callback(None)

    # ---------- Оспаривание блокировки ----------
    def decide_block_challenge(self, claimed_role, callback, game=None):
        revealed = 0
        if game:
            revealed = sum(1 for p in game.players for c in p.revealed if c == claimed_role)

        if revealed >= 3:
            callback(True)
            return

        if revealed >= 1:
            chance = 0.80 + 0.10 * revealed
        else:
            chance = self._base_block_challenge() + 0.10 * (self.mood - 0.5)

        chance = max(0.02, min(0.95, chance))
        callback(self.rng.random() < chance)

    # ---------- Выбор карты для сброса ----------
    def choose_lose(self, my_hand, callback):
        # Приоритет ценности: Княжна и Губернатор ценнее всего в защите/экономике
        priority = ["Следователь", "Городовой", "Убийца", "Губернатор", "Княжна"]
        for r in priority:
            if r in my_hand:
                callback(r)
                return
        callback(self.rng.choice(my_hand))

    # ---------- Обмен ----------
    def choose_exchange(self, pool, callback, count=2):
        # Баланс между защитой и атакой
        priority = ["Княжна", "Губернатор", "Убийца", "Городовой", "Следователь"]
        sorted_pool = sorted(pool, key=lambda c: priority.index(c) if c in priority else 99)
        callback(sorted_pool[:count])

    # ---------- ВЫБОР ДЕЙСТВИЯ (ОЦЕНОЧНАЯ МОДЕЛЬ) ----------
    def choose_action(self, me, game, callback):
        opponents = [p for p in game.players if p.alive and p.id != me.id]
        if not opponents:
            callback(("income", None))
            return

        # Правило: обязательный переворот при 10+ монетах
        if me.coins >= 10:
            target = self._pick_kill_target(opponents)
            callback(("coup", target))
            return

        scores = {}

        # 1. Переворот (Coup)
        if me.coins >= 7:
            scores["coup"] = 8.0 + (2.0 if any(len(op.influence) == 1 for op in opponents) else 0.0)

        # 2. Убийство (Assassinate)
        if me.coins >= 3:
            has_assassin = "Убийца" in me.influence
            rev_assassins = sum(1 for p in game.players for c in p.revealed if c == "Убийца")
            if has_assassin:
                scores["assassinate"] = 7.0
            elif rev_assassins <= 1 and self.rng.random() < self._bluff_multiplier():
                scores["assassinate"] = 4.5  # Оправданный блеф

        # 3. Налог (Tax)
        has_tax = "Губернатор" in me.influence
        rev_tax = sum(1 for p in game.players for c in p.revealed if c == "Губернатор")
        if has_tax:
            scores["tax"] = 6.5
        elif rev_tax <= 1 and self.rng.random() < self._bluff_multiplier():
            scores["tax"] = 5.0  # Блеф на ранней/средней стадии

        # 4. Кража (Steal)
        stealable = [op for op in opponents if op.coins > 0]
        if stealable:
            has_captain = "Городовой" in me.influence
            rev_captains = sum(1 for p in game.players for c in p.revealed if c == "Городовой")
            if has_captain:
                scores["steal"] = 5.5
            elif rev_captains <= 1 and self.rng.random() < (self._bluff_multiplier() * 0.7):
                scores["steal"] = 3.5

        # 5. Обмен (Exchange)
        has_ambassador = "Следователь" in me.influence
        has_duplicates = len(me.influence) == 2 and me.influence[0] == me.influence[1]
        if has_ambassador and has_duplicates:
            scores["exchange"] = 5.0  # Сбросить дубликат
        elif has_ambassador:
            scores["exchange"] = 3.0

        # 6. Помощь извне (Foreign Aid)
        scores["foreign_aid"] = 3.2

        # 7. Доход (Income) - гарантированный сейв
        scores["income"] = 2.0

        # Выбираем действие с максимальным весом с легким фактором случайности
        best_action = max(scores.keys(), key=lambda a: scores[a] + self.rng.uniform(-0.4, 0.4))

        # Выбор цели для целевых действий
        target = None
        if best_action in ("coup", "assassinate"):
            target = self._pick_kill_target(opponents)
        elif best_action == "steal":
            target = self._pick_steal_target(opponents)
            if not target:  # Если не у кого украсть, откатываемся на налог или доход
                best_action = "tax" if "tax" in scores else "income"

        callback((best_action, target))

    # ---------- Выбор цели для атаки/кражи ----------
    def _pick_kill_target(self, opponents):
        # 1. Приоритет: добить игрока с 1 картой
        one_card = [op for op in opponents if len(op.influence) == 1]
        if one_card:
            # Выбираем самого богатого из тех, у кого 1 карта
            return max(one_card, key=lambda p: p.coins)

        # 2. Иначе бьем лидера по монетам (предотвращаем его переворот)
        return max(opponents, key=lambda p: p.coins)

    def _pick_steal_target(self, opponents):
        valid = [op for op in opponents if op.coins > 0]
        if not valid:
            return None

        # Отфильтровываем тех, у кого вскрыта карта защиты (Городовой/Следователь)
        safe_targets = [
            op for op in valid
            if not any(c in op.revealed for c in ("Городовой", "Следователь"))
        ]
        pool = safe_targets if safe_targets else valid
        # Воруем у самого богатого
        return max(pool, key=lambda p: p.coins)
