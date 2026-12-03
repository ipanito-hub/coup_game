# bot.py — ИИ для «Переворота» (Coup)
# Скрытая сложность + динамическое «настроение» + рандомизация.

import random
from engine import ACTION_ROLE, BLOCKERS, ACTION_NAMES


class Bot:
    """Один бот. Уровень скрыт, настроение дрейфует."""

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        # Скрытый уровень: игрок его не видит
        self.level = self.rng.choice(["easy", "medium", "hard"])
        # Настроение: 0.0 (осторожный) … 1.0 (агрессивный)
        self.mood = self.rng.uniform(0.3, 0.7)

    # ---------- базовые вероятности ----------
    def _base_challenge(self):
        return {"easy": 0.10, "medium": 0.25, "hard": 0.45}[self.level]

    def _base_block_bluff(self):
        return {"easy": 0.05, "medium": 0.10, "hard": 0.20}[self.level]

    def _base_block_challenge(self):
        return {"easy": 0.08, "medium": 0.20, "hard": 0.40}[self.level]

    # ---------- дрейф настроения ----------
    def drift_mood(self, delta):
        """Слегка сдвинуть настроение (например, после потери влияния)."""
        self.mood = max(0.0, min(1.0, self.mood + delta))

    # ---------- реакция на оспаривание действия ----------
    def decide_challenge(self, action, callback, game=None):
        role = ACTION_ROLE.get(action)
        if not role:
            callback(False)
            return
        # Чем больше копий роли уже вскрыто — тем вероятнее блеф
        revealed = 0
        if game:
            revealed = sum(1 for p in game.players for c in p.revealed if c == role)
        chance = self._base_challenge() + 0.12 * revealed + 0.15 * (self.mood - 0.5)
        chance = max(0.02, min(0.9, chance))
        yes = self.rng.random() < chance
        if yes:
            self.drift_mood(+0.1)   # оспорил — стал чуть агрессивнее
        callback(yes)

    # ---------- реакция на блокировку ----------
    def decide_block(self, action, my_hand, callback, game=None):
        roles = BLOCKERS.get(action, [])
        if not roles:
            callback(None)
            return
        # Если реально есть роль — блокируем почти всегда
        for r in roles:
            if r in my_hand:
                callback(r)
                return
        # Иначе блефуем с шансом, зависящим от уровня и настроения
        chance = self._base_block_bluff() + 0.10 * (self.mood - 0.5)
        chance = max(0.0, min(0.4, chance))
        if self.rng.random() < chance:
            callback(self.rng.choice(roles))
        else:
            callback(None)

    # ---------- реакция на оспаривание блокировки ----------
    def decide_block_challenge(self, claimed_role, callback, game=None):
        revealed = 0
        if game:
            revealed = sum(1 for p in game.players for c in p.revealed if c == claimed_role)
        chance = self._base_block_challenge() + 0.10 * revealed + 0.10 * (self.mood - 0.5)
        chance = max(0.02, min(0.85, chance))
        callback(self.rng.random() < chance)

    # ---------- выбор карты для вскрытия ----------
    def choose_lose(self, my_hand, callback):
        # Приоритет: вскрыть менее ценную роль
        priority = ["Следователь", "Полицейский", "Княжна", "Губернатор", "Убийца"]
        for r in priority:
            if r in my_hand:
                callback(r)
                return
        callback(self.rng.choice(my_hand))

    # ---------- обмен (Следователь) ----------
    def choose_exchange(self, pool, callback):
        # Оставляем две самые «сильные» роли
        priority = ["Убийца", "Губернатор", "Княжна", "Полицейский", "Следователь"]
        keep = []
        for r in priority:
            if r in pool and len(keep) < 2:
                keep.append(r)
        if len(keep) < 2:
            for c in pool:
                if c not in keep:
                    keep.append(c)
                if len(keep) == 2:
                    break
        callback(keep[:2])

    # ---------- выбор действия ----------
    def choose_action(self, me, game, callback):
        """Возвращает (action, target_or_None)."""
        opponents = [p for p in game.players if p.alive and p.id != me.id]
        if not opponents:
            callback(("income", None))
            return

        # Обязательный переворот при 10+ монетах
        if me.coins >= 10:
            target = self._pick_target(opponents, me)
            callback(("coup", target))
            return

        # Набор возможных действий
        options = ["income", "foreign_aid"]
        if me.coins >= 3:
            options.append("assassinate")
        if me.coins >= 7:
            options.append("coup")
        if "Губернатор" in me.influence:
            options += ["tax", "tax"]
        if "Полицейский" in me.influence:
            options += ["steal", "steal"]
        elif self.rng.random() < 0.2:
            options.append("steal")
        if "Следователь" in me.influence:
            options.append("exchange")

        # Настроение влияет на агрессивность выбора
        aggressive = [o for o in options if o in ("assassinate", "steal", "coup")]
        peaceful = [o for o in options if o in ("income", "foreign_aid", "tax", "exchange")]
        if self.mood > 0.6 and aggressive:
            action = self.rng.choice(aggressive)
        elif self.mood < 0.4 and peaceful:
            action = self.rng.choice(peaceful)
        else:
            action = self.rng.choice(options)

        target = None
        if action in ("assassinate", "steal", "coup"):
            target = self._pick_target(opponents, me)
        callback((action, target))

    # ---------- выбор цели ----------
    def _pick_target(self, opponents, me):
        # «Сложный» бот чаще бьёт лидера по монетам, остальные — случайно
        if self.level == "hard" and self.rng.random() < 0.6:
            return max(opponents, key=lambda p: p.coins)
        if self.level == "medium" and self.rng.random() < 0.3:
            return max(opponents, key=lambda p: p.coins)
        return self.rng.choice(opponents)