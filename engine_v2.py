# engine_v2.py — итеративный движок «Переворота» (Coup)
import random
from collections import Counter

ROLES = ["Губернатор", "Убийца", "Княжна", "Городовой", "Следователь"]

BLOCKERS = {
    "foreign_aid": ["Губернатор"],
    "assassinate": ["Княжна"],
    "steal": ["Городовой", "Следователь"],
}

ACTION_ROLE = {
    "tax": "Губернатор",
    "assassinate": "Убийца",
    "steal": "Городовой",
    "exchange": "Следователь",
}

ACTION_NAMES = {
    "income": "Доход",
    "foreign_aid": "Помощь извне",
    "coup": "Переворот",
    "tax": "Налог",
    "assassinate": "Убийство",
    "steal": "Кража",
    "exchange": "Обмен",
}


class Player:
    def __init__(self, pid, name, is_human=True):
        self.id = pid
        self.name = name
        self.is_human = is_human
        self.coins = 2
        self.influence = []
        self.revealed = []

    @property
    def alive(self):
        return len(self.influence) > 0

    def has_role(self, role):
        return role in self.influence


class Game:
    def __init__(self, players, rng=None, skip_setup=False):
        self.players = players
        self.rng = rng or random.Random()
        self.deck = []
        self.log = []
        self.current = 0
        if not skip_setup:
            self._setup_deck()

    def _setup_deck(self):
        self.deck = ROLES * 3
        self.rng.shuffle(self.deck)
        for p in self.players:
            p.influence = [self.deck.pop(), self.deck.pop()]

    def add_log(self, text):
        self.log.append(text)

    def alive_players(self):
        return [p for p in self.players if p.alive]

    def next_alive_index(self, start):
        n = len(self.players)
        for i in range(1, n + 1):
            idx = (start + i) % n
            if self.players[idx].alive:
                return idx
        return start


class CoupEngine:
    def __init__(self, game):
        self.g = game
        self._queue = []
        self.is_finished = False

    def next_request(self):
        if not self._queue:
            return None
        kind, data, _cb = self._queue[0]
        return (kind, data)

    def submit(self, answer):
        if not self._queue:
            return
        kind, data, cb = self._queue.pop(0)
        if cb:
            cb(answer)

    def _ask(self, kind, data, callback):
        self._queue.append((kind, data, callback))

    def alive(self):
        return self.g.alive_players()

    def opponents(self, pid):
        return [p for p in self.g.players if p.alive and p.id != pid]

    def draw_card(self):
        return self.g.deck.pop() if self.g.deck else None

    def return_card(self, card):
        self.g.deck.append(card)
        self.g.rng.shuffle(self.g.deck)

    def lose_influence(self, player, callback=None):
        if not player.influence:
            if callback:
                callback()
            return

        # 1. Если осталась 1 карта — автоматический сброс
        if len(player.influence) == 1:
            lost_card = player.influence.pop(0)
            player.revealed.append(lost_card)
            self.g.add_log(f"  [ВЫБЫВАНИЕ] {player.name} теряет последнюю карту ({lost_card}) и выбывает!")

            def proceed_after_elimination(_answer=None):
                alive = self.alive()
                if len(alive) <= 1:
                    self.is_finished = True
                    winner = alive[0] if alive else None
                    if winner:
                        self.g.add_log(f"[ПОБЕДА] {winner.name}")
                    self._ask("game_over", winner, None)
                    return
                if callback:
                    callback()

            if player.is_human:
                self._ask("player_eliminated", (player, lost_card), proceed_after_elimination)
            else:
                proceed_after_elimination()
            return

        # 2. Если карт больше одной — выбор карты для сброса
        self._ask("choose_lose", player,
                  lambda chosen_card, p=player: self._reveal(p, chosen_card, callback))

    def confirm_elimination(self):
        """Вызывается из UI по нажатию кнопки 'Принять' после гибели."""
        if self.state == "waiting_elimination_ack" and self.pending_influence_loss:
            player, callback = self.pending_influence_loss
            self.pending_influence_loss = None
            self.state = "action"
            if callback:
                callback()

    def _reveal(self, player, card, callback):
        if card not in player.influence:
            card = player.influence[0]

        player.influence.remove(card)
        player.revealed.append(card)
        self.g.add_log(f"  [КАРТА] {player.name} теряет карту: {card}")

        alive = self.alive()
        if len(alive) <= 1:
            self.is_finished = True
            winner = alive[0] if alive else None
            if winner:
                self.g.add_log(f"[ПОБЕДА] {winner.name}")
            self._ask("game_over", winner, None)
            return

        if callback:
            callback()

    def start_turn(self):
        alive = self.alive()
        if len(alive) <= 1:
            self.is_finished = True
            winner = alive[0] if alive else None
            if winner:
                self.g.add_log(f"[ПОБЕДА] {winner.name}")
            self._ask("game_over", winner, None)
            return
        p = self.g.players[self.g.current]
        if not p.alive:
            self.g.current = self.g.next_alive_index(self.g.current)
            self.start_turn()
            return
        if not p.is_human:
            self.g.add_log(f"[БОТ] Ход {p.name}")
        self._ask("your_turn", p,
                  lambda result, p=p: self.perform_action(p, result[0], result[1]))

    def perform_action(self, player, action, target=None):
        prefix = "[БОТ] " if not player.is_human else ""
        self.g.add_log(
            f"{prefix}{player.name}: {ACTION_NAMES[action]}"
            + (f" -> {target.name}" if target else "")
        )
        self.pending_action = action
        self.pending_player = player
        self.pending_target = target
        self.action_challenger = None
        self.action_blocker = None
        self.block_role_claim = None

        if action == "assassinate":
            if player.coins < 3:
                self._ask("your_turn", player,
                          lambda result, p=player: self.perform_action(p, result[0], result[1]))
                return
            player.coins -= 3
        elif action == "coup":
            if player.coins < 7:
                self._ask("your_turn", player,
                          lambda result, p=player: self.perform_action(p, result[0], result[1]))
                return
            player.coins -= 7

        if action in ("income", "coup", "foreign_aid"):
            self.open_block_window()
        else:
            self.open_action_challenge_window()

    def open_action_challenge_window(self):
        self.challenge_queue = list(self.opponents(self.pending_player.id))
        self._ask_next_challenger()

    def _ask_next_challenger(self):
        while self.challenge_queue:
            p = self.challenge_queue.pop(0)
            if p.alive:
                self._ask("challenge_action", (p, self.pending_action),
                          lambda yes, p=p: self._on_challenge(p, yes))
                return
        self.open_block_window()

    def _on_challenge(self, player, yes):
        if yes:
            self.action_challenger = player
            self.g.add_log(f"  [ОСПАРИВАНИЕ] {player.name} оспаривает действие!")
            self.resolve_action_challenge()
        else:
            self._ask_next_challenger()

    def resolve_action_challenge(self):
        challenger = self.action_challenger
        actor = self.pending_player
        role = ACTION_ROLE[self.pending_action]
        if actor.has_role(role):
            self.g.add_log(f"  [ВЕРНО] {actor.name} действительно имеет {role}!")
            self.return_card(role)
            actor.influence.remove(role)
            new_card = self.draw_card()
            if new_card:
                actor.influence.append(new_card)

            if self.pending_target and challenger.id == self.pending_target.id:
                self.lose_influence(challenger, self.resolve_effect)
            else:
                self.lose_influence(challenger, self.open_block_window)
        else:
            self.g.add_log(f"  [БЛЕФ] {actor.name} блефовал! Действие отменено.")
            self.lose_influence(actor, self.end_turn)

    def open_block_window(self):
        if not BLOCKERS.get(self.pending_action):
            self.resolve_effect()
            return

        if self.pending_action in ("steal", "assassinate"):
            if self.pending_target and self.pending_target.alive:
                self.block_queue = [self.pending_target]
            else:
                self.block_queue = []
        else:
            self.block_queue = list(self.opponents(self.pending_player.id))

        self._ask_next_blocker()

    def _ask_next_blocker(self):
        while self.block_queue:
            p = self.block_queue.pop(0)
            if p.alive:
                self._ask("block", (p, self.pending_action),
                          lambda role, p=p: self._on_block(p, role))
                return
        self.resolve_effect()

    def _on_block(self, player, role):
        if role:
            self.action_blocker = player
            self.block_role_claim = role
            self.g.add_log(f"  [БЛОК] {player.name} блокирует как {role}")
            self.open_block_challenge_window()
        else:
            self._ask_next_blocker()

    def open_block_challenge_window(self):
        self.block_challenge_queue = [
            p for p in self.g.players
            if p.alive and p.id != self.action_blocker.id
        ]
        self._ask_next_block_challenger()

    def _ask_next_block_challenger(self):
        while self.block_challenge_queue:
            p = self.block_challenge_queue.pop(0)
            if p.alive:
                self._ask("challenge_block", (p, self.block_role_claim),
                          lambda yes, p=p: self._on_block_challenge(p, yes))
                return
        self.g.add_log("  [БЛОК] Блокировка принята. Действие отменено.")
        self.end_turn()

    def _on_block_challenge(self, player, yes):
        if yes:
            self.g.add_log(f"  [ОСПАРИВАНИЕ] {player.name} оспаривает блокировку!")
            self.resolve_block_challenge(player)
        else:
            self._ask_next_block_challenger()

    def resolve_block_challenge(self, challenger):
        blocker = self.action_blocker
        role = self.block_role_claim
        if blocker.has_role(role):
            self.g.add_log(f"  [ВЕРНО] {blocker.name} действительно {role}!")
            self.return_card(role)
            blocker.influence.remove(role)
            new_card = self.draw_card()
            if new_card:
                blocker.influence.append(new_card)
            self.lose_influence(challenger, self._block_holds)
        else:
            self.g.add_log(f"  [БЛЕФ] {blocker.name} блефовал блокировкой!")
            self.lose_influence(blocker, self.resolve_effect)

    def _block_holds(self):
        self.g.add_log("  [БЛОК] Блокировка сработала. Действие отменено.")
        self.end_turn()

    def resolve_effect(self):
        if self.is_finished:
            return
        a = self.pending_action
        actor = self.pending_player
        target = self.pending_target

        if a == "income":
            actor.coins += 1
            self.g.add_log(f"  [ДОХОД] {actor.name} получает 1 монету")
        elif a == "foreign_aid":
            actor.coins += 2
            self.g.add_log(f"  [ПОМОЩЬ] {actor.name} получает 2 монеты")
        elif a == "tax":
            actor.coins += 3
            self.g.add_log(f"  [НАЛОГ] {actor.name} получает 3 монеты")
        elif a == "steal":
            amount = min(2, target.coins) if target else 0
            target.coins -= amount
            actor.coins += amount
            self.g.add_log(f"  [КРАЖА] {actor.name} крадёт {amount} монет у {target.name}")
        elif a == "exchange":
            count = len(actor.influence)
            pool = list(actor.influence)
            for _ in range(2):
                card = self.draw_card()
                if card is not None:
                    pool.append(card)

            self._ask("exchange", (actor, pool, count),
                      lambda chosen: self._finish_exchange(actor, pool, count, chosen))
            return
        elif a == "assassinate":
            self.g.add_log(f"  [УБИЙСТВО] {actor.name} устраняет {target.name}")
            self.lose_influence(target, self.end_turn)
            return
        elif a == "coup":
            self.g.add_log(f"  [ПЕРЕВОРОТ] {actor.name} свергает {target.name}")
            self.lose_influence(target, self.end_turn)
            return

        self.end_turn()

    def _finish_exchange(self, actor, pool, count, chosen):
        available = Counter(pool)
        if (
            not isinstance(chosen, (list, tuple))
            or len(chosen) != count
            or any(not isinstance(c, str) for c in chosen)
        ):
            self._ask("exchange", (actor, pool, count),
                      lambda answer: self._finish_exchange(actor, pool, count, answer))
            return

        kept = Counter(chosen)
        if any(qty > available[c] for c, qty in kept.items()):
            self._ask("exchange", (actor, pool, count),
                      lambda answer: self._finish_exchange(actor, pool, count, answer))
            return

        returned = list((available - kept).elements())
        actor.influence = list(chosen)
        self.g.deck.extend(returned)
        self.g.rng.shuffle(self.g.deck)
        self.end_turn()

    def end_turn(self):
        alive = self.alive()
        if len(alive) <= 1:
            self.is_finished = True
            winner = alive[0] if alive else None
            if winner:
                self.g.add_log(f"[ПОБЕДА] {winner.name}")
            self._ask("game_over", winner, None)
            return
        self.g.current = self.g.next_alive_index(self.g.current)
        self.start_turn()


def game_to_dict(game):
    return {
        "players": [
            {
                "id": p.id, "name": p.name, "is_human": p.is_human,
                "coins": p.coins, "influence": p.influence,
                "revealed": p.revealed,
            }
            for p in game.players
        ],
        "deck": game.deck, "log": game.log, "current": game.current,
    }


def game_from_dict(data):
    players = [Player(d["id"], d["name"], d["is_human"]) for d in data["players"]]
    game = Game(players, skip_setup=True)
    for p, d in zip(game.players, data["players"]):
        p.coins = d["coins"]
        p.influence = list(d["influence"])
        p.revealed = list(d["revealed"])
    game.deck = list(data["deck"])
    game.log = list(data["log"])
    game.current = data["current"]
    return game
