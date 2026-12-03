from kivy.app import App
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.scrollview import ScrollView
from kivy.uix.popup import Popup
from kivy.clock import Clock
from kivy.graphics import Color, Rectangle, RoundedRectangle
from kivy.metrics import dp
from kivy.animation import Animation
from kivy.uix.behaviors import ButtonBehavior

from engine_v2 import (
    Game, CoupEngine, Player, ACTION_NAMES, BLOCKERS,
    game_to_dict, game_from_dict,
)

import sys
import os

# Попытка импортировать звук (работает на Windows)
try:
    import winsound
    def play_sound(sound_type="click"):
        if sound_type == "click":
            winsound.MessageBeep(winsound.MB_OK) # Стандартный звук Windows
        elif sound_type == "error":
            winsound.MessageBeep(winsound.MB_ICONHAND)
except ImportError:
    def play_sound(sound_type="click"):
        pass  # На Mac/Linux пока без звука

from engine_v2 import (
    Game, CoupEngine, Player, ACTION_NAMES, BLOCKERS,
    game_to_dict, game_from_dict,
)
from bot import Bot
from storage import Storage
from network import NetworkHost, NetworkClient, NetworkGame

_PENDING = object()

def plural_ru(n, one, few, many):
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11: return one
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14): return few
    return many

def make_input(text="", hint=""):
    return TextInput(text=text, hint_text=hint, multiline=False, 
                     size_hint=(1, None), height=dp(48), font_size=dp(18))

class CardWidget(ButtonBehavior, Label):
    def __init__(self, text, is_clickable=False, on_click=None, **kwargs):
        super().__init__(text="", **kwargs)
        self.size_hint = (None, None)
        self.size = (dp(90), dp(130))
        self.halign = "center"
        self.valign = "middle"
        self.font_size = dp(12)
        self.opacity = 0
        
        self.is_clickable = is_clickable
        self.on_click = on_click
        if self.is_clickable:
            self.opacity = 1
            self.font_size = dp(14)
            self.bold = True
        
        colors = {
            "Губернатор": (0.8, 0.6, 0.2, 1),
            "Убийца": (0.6, 0.2, 0.2, 1),
            "Княжна": (0.6, 0.3, 0.7, 1),
            "Полицейский": (0.2, 0.4, 0.8, 1),
            "Следователь": (0.2, 0.6, 0.4, 1),
        }
        labels = {
            "Губернатор": "[ ГОС ]", "Убийца": "[ УБИ ]", "Княжна": "[ КНЯ ]",
            "Полицейский": "[ ПОЛ ]", "Следователь": "[ СЛЕ ]",
        }
        
        self.bg_color = colors.get(text, (0.3, 0.3, 0.3, 1))
        self.text = f"[b]{text}[/b]\n\n{labels.get(text, '[ КАРТА ]')}"
        self.markup = True
        
        with self.canvas.before:
            Color(*self.bg_color)
            self.rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(10)])
            
            self.border_color_inst = Color(0.1, 0.1, 0.1, 1) # Инструкция для рамки
            self.border = RoundedRectangle(pos=(self.pos[0]+dp(2), self.pos[1]+dp(2)), 
                                           size=(self.size[0]-dp(4), self.size[1]-dp(4)), 
                                           radius=[dp(8)])
            
            Color(*self.bg_color)
            self.inner = RoundedRectangle(pos=(self.pos[0]+dp(4), self.pos[1]+dp(4)), 
                                          size=(self.size[0]-dp(8), self.size[1]-dp(8)), 
                                          radius=[dp(6)])
        self.bind(pos=self._update_rect, size=self._update_rect)
        
        self.is_selected = False # Флаг для логики

    def _update_rect(self, *args):
        self.rect.pos = self.pos
        self.rect.size = self.size
        self.border.pos = (self.pos[0]+dp(2), self.pos[1]+dp(2))
        self.border.size = (self.size[0]-dp(4), self.size[1]-dp(4))
        self.inner.pos = (self.pos[0]+dp(4), self.pos[1]+dp(4))
        self.inner.size = (self.size[0]-dp(8), self.size[1]-dp(8))

    def set_selected(self, selected):
        self.is_selected = selected
        if selected:
            self.border_color_inst.rgba = (1, 0.8, 0.2, 1) # Золотая рамка
        else:
            self.border_color_inst.rgba = (0.1, 0.1, 0.1, 1) # Черная рамка

    def on_press(self):
        if self.is_clickable and self.on_click:
            self.on_click(self.text.split('\n')[0].replace('[b]', '').replace('[/b]', ''), self)


class MenuScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.storage = Storage()
        layout = BoxLayout(orientation="vertical", padding=40, spacing=10)
        layout.add_widget(Label(text="ПЕРЕВОРОТ", font_size=48))
        for text, cb in [("Новая игра", self._go_setup), ("Продолжить", self._continue),
                         ("Сетевая игра", lambda b: setattr(self.manager, "current", "network_menu")),
                         ("Статистика", lambda b: setattr(self.manager, "current", "stats")),
                         ("Правила", lambda b: setattr(self.manager, "current", "rules")),
                         ("Выход", lambda b: App.get_running_app().stop())]:
            btn = Button(text=text, size_hint=(1, 0.15))
            btn.bind(on_press=cb)
            layout.add_widget(btn)
        self.add_widget(layout)

    def _go_setup(self, *_): self.manager.current = "setup"
    def _continue(self, *_):
        data = self.storage.load_game()
        if data:
            self.manager.get_screen("game").resume(data)
            self.manager.current = "game"

class NetworkMenuScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        layout = BoxLayout(orientation="vertical", padding=40, spacing=20)
        layout.add_widget(Label(text="Сетевая игра", font_size=32))
        for text, cb in [("Создать игру (Хост)", lambda b: setattr(self.manager, "current", "host")),
                         ("Подключиться (Клиент)", lambda b: setattr(self.manager, "current", "client")),
                         ("Назад", lambda b: setattr(self.manager, "current", "menu"))]:
            btn = Button(text=text, size_hint=(1, 0.25))
            btn.bind(on_press=cb)
            layout.add_widget(btn)
        self.add_widget(layout)

class HostScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.host = None
        self.game_started = False
        layout = BoxLayout(orientation="vertical", padding=40, spacing=15)
        layout.add_widget(Label(text="Хост игры", font_size=32, size_hint=(1, 0.1)))
        layout.add_widget(Label(text="Ваше имя:", size_hint=(1, 0.05)))
        self.name_input = make_input(text="Хост")
        layout.add_widget(self.name_input)
        self.ip_label = Label(text="Получаю IP...", font_size=20, size_hint=(1, 0.2))
        layout.add_widget(self.ip_label)
        self.status = Label(text="Ожидание клиента...", font_size=16, size_hint=(1, 0.1))
        layout.add_widget(self.status)
        btn = Button(text="Отмена", size_hint=(1, 0.15))
        btn.bind(on_press=self._cancel)
        layout.add_widget(btn)
        self.add_widget(layout)

    def on_pre_enter(self, *_):
        self.host = NetworkHost(port=5555)
        self.ip_label.text = f"Ваш IP: {NetworkHost.get_local_ip()}\nПорт: 5555"
        self.game_started = False
        self.host.client_names.clear()
        Clock.schedule_interval(self._check_clients, 1)

    def _check_clients(self, dt):
        if not self.game_started and self.host and len(self.host.clients) >= 1:
            self.game_started = True
            Clock.unschedule(self._check_clients)
            h_name = self.name_input.text.strip() or "Хост"
            c_name = self.host.client_names[0] if self.host.client_names else "Клиент"
            players = [Player(0, h_name, True), Player(1, c_name, True)]
            gs = self.manager.get_screen("game")
            gs.is_network = True
            gs.is_host = True
            gs.host = self.host
            gs.network_game = NetworkGame(self.host, is_host=True)
            self.host.on_action = gs.handle_network_action
            self.host.on_answer = gs.handle_network_answer
            self.host.on_hello = gs.handle_hello
            gs.start(players)
            gs.network_game.game = gs.game
            self.manager.current = "game"
            Clock.schedule_once(lambda dt: gs.network_game.broadcast_state(), 1)
        return True

    def _cancel(self, *_):
        if self.host: self.host.stop(); self.host = None
        Clock.unschedule(self._check_clients)
        self.manager.current = "network_menu"

class ClientScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.client = None
        layout = BoxLayout(orientation="vertical", padding=40, spacing=15)
        layout.add_widget(Label(text="Подключение к игре", font_size=32, size_hint=(1, 0.1)))
        layout.add_widget(Label(text="Ваше имя:", size_hint=(1, 0.05)))
        self.name_input = make_input(text="Клиент")
        layout.add_widget(self.name_input)
        layout.add_widget(Label(text="IP хоста:", size_hint=(1, 0.05)))
        self.ip_input = make_input(hint="127.0.0.1")
        layout.add_widget(self.ip_input)
        btn = Button(text="Подключиться", size_hint=(1, 0.15))
        btn.bind(on_press=self._connect)
        layout.add_widget(btn)
        self.status = Label(text="", size_hint=(1, 0.1))
        layout.add_widget(self.status)
        back = Button(text="Назад", size_hint=(1, 0.15))
        back.bind(on_press=lambda b: setattr(self.manager, "current", "network_menu"))
        layout.add_widget(back)
        self.add_widget(layout)

    def _connect(self, *_):
        ip = self.ip_input.text.strip() or "127.0.0.1"
        c_name = self.name_input.text.strip() or "Клиент"
        try:
            self.client = NetworkClient(ip, 5555, on_state=self._on_state, on_event=self._on_event)
            self.client.send({"type": "hello", "name": c_name})
            gs = self.manager.get_screen("game")
            gs.is_network = True
            gs.is_host = False
            gs.client = self.client
            gs.network_game = NetworkGame(self.client, is_host=False)
            self.manager.current = "game"
        except Exception as e:
            self.status.text = f"Ошибка: {e}"

    def _on_state(self, data):
        Clock.schedule_once(lambda dt: self.manager.get_screen("game").load_network_state(data), 0)
    def _on_event(self, msg):
        Clock.schedule_once(lambda dt: self.manager.get_screen("game").handle_network_event(msg), 0)

class StatsScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.storage = Storage()
        layout = BoxLayout(orientation="vertical", padding=20, spacing=10)
        layout.add_widget(Label(text="Статистика", font_size=28))
        self.list_box = BoxLayout(orientation="vertical", spacing=5, size_hint_y=None)
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        scroll = ScrollView(size_hint=(1, 0.8))
        scroll.add_widget(self.list_box)
        layout.add_widget(scroll)
        back = Button(text="Назад", size_hint=(1, 0.1))
        back.bind(on_press=lambda b: setattr(self.manager, "current", "menu"))
        layout.add_widget(back)
        self.add_widget(layout)

    def on_pre_enter(self, *_):
        self.list_box.clear_widgets()
        for name in sorted(self.storage.list_profiles()):
            s = self.storage.get_stats(name) or {}
            g, w = s.get("games", 0), s.get("wins", 0)
            pct = f"{int(w/g*100)}%" if g else "—"
            self.list_box.add_widget(Label(text=f"{name}: {g} игр, {w} побед ({pct})"))

class RulesScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        layout = BoxLayout(orientation="vertical", padding=15, spacing=10)
        layout.add_widget(Label(text="Правила игры", font_size=28, size_hint=(1, 0.08)))
        text = (
            "[b][color=ffcc00]Цель[/color][/b]\nОстаться последним с влиянием.\n\n"
            "[b][color=ffcc00]Ход[/color][/b]\n"
            "[color=66ccff]Доход:[/color] +1 монета\n"
            "[color=66ccff]Помощь:[/color] +2 монеты [i](блок: Губернатор)[/i]\n"
            "[color=66ccff]Налог:[/color] +3 монеты [i](Губернатор)[/i]\n"
            "[color=66ccff]Кража:[/color] +2 монеты [i](Полицейский, блок: Полицейский/Следователь)[/i]\n"
            "[color=66ccff]Убийство:[/color] -3 монеты, -1 влияние [i](Убийца, блок: Княжна)[/i]\n"
            "[color=66ccff]Обмен:[/color] 2 из 4 [i](Следователь)[/i]\n"
            "[color=66ccff]Переворот:[/color] -7 монет, -1 влияние [i](нельзя блокировать)[/i]\n\n"
            "[b][color=ffcc00]Блеф[/color][/b]\nМожно заявить роль, которой у вас нет. Если соперник оспорит, и у вас нет роли — вы теряете влияние. Если есть — теряет оспоривший."
        )
        content = BoxLayout(orientation="vertical", size_hint_y=None, padding=[10, 0])
        content.bind(minimum_height=content.setter("height"))
        lbl = Label(text=text, markup=True, size_hint_y=None, halign="left", valign="top", font_size=dp(16))
        lbl.bind(width=lambda *x: setattr(lbl, "text_size", (lbl.width, None)))
        lbl.bind(texture_size=lbl.setter("size"))
        content.add_widget(lbl)
        scroll = ScrollView(size_hint=(1, 0.82))
        scroll.add_widget(content)
        layout.add_widget(scroll)
        back = Button(text="Назад", size_hint=(1, 0.1))
        back.bind(on_press=lambda b: setattr(self.manager, "current", "menu"))
        layout.add_widget(back)
        self.add_widget(layout)

class SetupScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.count = 3
        self.rows = []
        root = BoxLayout(orientation="vertical", padding=15, spacing=10)
        root.add_widget(Label(text="Настройка игроков", font_size=28))
        top = BoxLayout(size_hint=(1, 0.1), spacing=10)
        top.add_widget(Label(text="Игроков:"))
        self.count_label = Label(text=str(self.count))
        top.add_widget(self.count_label)
        minus = Button(text="−", size_hint=(0.15, 1)); minus.bind(on_press=lambda b: self._change_count(-1))
        plus = Button(text="+", size_hint=(0.15, 1)); plus.bind(on_press=lambda b: self._change_count(1))
        top.add_widget(minus); top.add_widget(plus)
        root.add_widget(top)
        self.rows_box = BoxLayout(orientation="vertical", spacing=5, size_hint_y=None)
        self.rows_box.bind(minimum_height=self.rows_box.setter("height"))
        scroll = ScrollView(size_hint=(1, 0.7)); scroll.add_widget(self.rows_box)
        root.add_widget(scroll)
        bottom = BoxLayout(size_hint=(1, 0.1), spacing=10)
        back = Button(text="Назад"); back.bind(on_press=lambda b: setattr(self.manager, "current", "menu"))
        start = Button(text="Начать игру"); start.bind(on_press=self.start_game)
        bottom.add_widget(back); bottom.add_widget(start)
        root.add_widget(bottom)
        self.add_widget(root)
        self._rebuild_rows()

    def _change_count(self, delta):
        names = [n.text for n, _ in self.rows]
        self.count = max(2, min(6, self.count + delta))
        self.count_label.text = str(self.count)
        self._rebuild_rows(existing_names=names)

    def _rebuild_rows(self, existing_names=None):
        self.rows_box.clear_widgets()
        self.rows = []
        for i in range(self.count):
            row = BoxLayout(size_hint_y=None, height=dp(60), spacing=5)
            default = existing_names[i] if existing_names and i < len(existing_names) else f"Игрок {i+1}"
            name = make_input(text=default)
            name.size_hint_x = 0.6
            state = {"human": True}
            btn = Button(text="Человек", size_hint_x=0.4)
            btn.bind(on_press=lambda b, st=state, tb=btn: self._toggle_type(st, tb))
            row.add_widget(name); row.add_widget(btn)
            self.rows_box.add_widget(row)
            self.rows.append((name, state))

    def _toggle_type(self, state, btn):
        state["human"] = not state["human"]
        btn.text = "Человек" if state["human"] else "Бот"

    def start_game(self, *_):
        players = [Player(i, n.text.strip() or f"Игрок {i+1}", s["human"]) for i, (n, s) in enumerate(self.rows)]
        self.manager.get_screen("game").start(players)
        self.manager.current = "game"

class GameScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.storage = Storage()
        self.is_network = False
        self.is_host = True
        self.host = None
        self.client = None
        self.network_game = None
        self._log_seen = 0
        self._active_viewer = None
        self.bots = {}
        self.game = None
        self.engine = None
        self._exchange_pool = []
        self._exchange_selected = []

        with self.canvas.before:
            Color(0.12, 0.12, 0.15, 1)
            self.bg_rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._update_bg, size=self._update_bg)

        root = BoxLayout(orientation="vertical", padding=5, spacing=5)
        self.status_box = BoxLayout(orientation="vertical", size_hint=(1, 0.2), spacing=2)
        root.add_widget(self.status_box)
        self.log_box = BoxLayout(orientation="vertical", size_hint_y=None)
        self.log_box.bind(minimum_height=self.log_box.setter("height"))
        scroll = ScrollView(size_hint=(1, 0.3)); scroll.add_widget(self.log_box)
        root.add_widget(scroll)
        self.actions_bar = BoxLayout(size_hint=(1, 0.2)); root.add_widget(self.actions_bar)
        self.hand = BoxLayout(orientation="horizontal", size_hint=(1, 0.25), spacing=10, padding=[20, 0])
        root.add_widget(self.hand)
        self.add_widget(root)

    def _update_bg(self, *args):
        self.bg_rect.pos = self.pos
        self.bg_rect.size = self.size

    def start(self, players):
        self.storage.clear_save()
        self.game = Game(players)
        self.engine = CoupEngine(self.game)
        self.bots = {p.id: Bot() for p in players if not p.is_human}
        self._log_seen = 0
        self.actions_bar.clear_widgets(); self.log_box.clear_widgets(); self.hand.clear_widgets()
        self.engine.start_turn()
        Clock.schedule_once(lambda dt: self._tick(), 0.3)

    def resume(self, data):
        self.game = game_from_dict(data)
        self.engine = CoupEngine(self.game)
        self.bots = {p.id: Bot() for p in self.game.players if not p.is_human}
        
        self.actions_bar.clear_widgets()
        self.log_box.clear_widgets()
        self.hand.clear_widgets()
        
        # Восстанавливаем лог
        self._log_seen = 0  # Сбрасываем счетчик
        self._flush_log()   # Прогружаем старый лог
        self._refresh_status()
        
        # Запускаем ход с текущего игрока
        self.engine.start_turn()
        Clock.schedule_once(lambda dt: self._tick(), 0.3)

    def load_network_state(self, data):
        self.game = game_from_dict(data)
        self._refresh_status(); self._flush_log()

    def handle_hello(self, name):
        if self.game and len(self.game.players) > 1:
            self.game.players[1].name = name
            self.network_game.broadcast_state()
            self._refresh_status()

    def handle_network_action(self, action, target):
        if not self.is_network or not self.is_host: return
        t_obj = next((p for p in self.game.players if p.name == target), None) if target else None
        self.engine.submit((action, t_obj))
        self.network_game.broadcast_state()
        Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def handle_network_answer(self, answer):
        if not self.is_network or not self.is_host: return
        self.engine.submit(answer)
        self.network_game.broadcast_state()
        Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def handle_network_event(self, msg):
        t = msg.get("type")
        actor = msg.get("actor", "Соперник")
        target = msg.get("target", "")
        action = msg.get("action")
        
        if t == "your_turn": 
            self._show_actions(self.game.players[1])
        elif t == "choose_lose": 
            self._show_interactive_cards(self.game.players[1])
        elif t == "challenge_action": 
            text = self._get_challenge_text(action, actor, target)
            self._popup_yes_no(text, lambda y: self._send_answer(y))
        elif t == "challenge_block": 
            act_ru = self._ru_action(action)
            self._popup_yes_no(f"{actor} заявляет {act_ru} для блокировки. Оспорить?", lambda y: self._send_answer(y))
        elif t == "block": 
            text = self._get_block_text(action, actor, target)
            self._popup_block(action, text)
        elif t == "exchange": 
            self._show_exchange_cards(self.game.players[1], msg.get("pool"), msg.get("count", 2))

    def _send_action(self, action, target=None):
        if self.client: self.client.send({"type": "action", "action": action, "target": target.name if target else None})

    def _send_answer(self, answer):
        if self.client: self.client.send({"type": "answer", "answer": answer})

    def _refresh_status(self):
        self.status_box.clear_widgets()
        if not self.game: return
        for p in self.game.players:
            marker = "> " if p.id == self.game.current else "   "
            if not p.alive: text = f"[X] {p.name}: выбыл"
            elif p.id == self._active_viewer: text = f"{marker}{p.name}: {p.coins} | {', '.join(p.influence)}"
            else: text = f"{marker}{p.name}: {p.coins} монет | {len(p.influence)} карт"
            self.status_box.add_widget(Label(text=text, size_hint_y=None, height=26))

    def _tick(self):
        self._flush_log()
        self._refresh_status()
        
        req = self.engine.next_request()
        if req is None:
            return
            
        kind, data = req
        if kind == "game_over":
            self._show_game_over(data)
            return
            
        # Если начинается ход человека — сохраняем состояние!
        if kind == "your_turn" and data.is_human:
            self._autosave()
            
        answer = self._answer(kind, data)
        if answer is _PENDING:
            return
            
        self.engine.submit(answer)
        if self.is_network and self.is_host:
            self.network_game.broadcast_state()
            
        Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def _autosave(self):
        if not self.game: return
        try:
            print("[Storage] Сохраняем...")
            self.storage.save_game(game_to_dict(self.game))
            print("[Storage] Успех!")
        except Exception as e:
            print(f"Ошибка автосохранения: {e}")

    def _ru_action(self, action):
        mapping = {
            "tax": "Налог", "exchange": "Обмен", "assassinate": "Убийство",
            "steal": "Кража", "foreign_aid": "Помощь извне", "coup": "Переворот",
            "income": "Доход"
        }
        return mapping.get(action, action)

    def _get_challenge_text(self, action, actor, target):
        act_ru = self._ru_action(action)
        if act_ru in ["Губернатор", "Княжна", "Полицейский", "Следователь", "Убийца"]:
            return f"{actor} заявляет {act_ru} для блокировки. Оспорить?"
        if act_ru == "Налог": return f"{actor} требует уплаты налога. Оспорить?"
        if act_ru == "Обмен": return f"{actor} желает сменить амплуа. Помешать?"
        if act_ru == "Убийство": return f"{actor} готовит убийство {target}. Оспорить?"
        if act_ru == "Кража": return f"{actor} планирует ограбление {target}. Оспорить?"
        if act_ru == "Помощь извне": return f"{actor} запросил иностранную помощь. Оспорить?"
        return f"{actor} использует «{act_ru}». Оспорить?"

    def _get_block_text(self, action, actor, target):
        act_ru = self._ru_action(action)
        if act_ru == "Помощь извне": return f"{actor} запросил иностранную помощь. Заблокировать?"
        if act_ru == "Кража": return f"{actor} планирует ограбление {target}. Пресечь?"
        if act_ru == "Убийство": return f"{actor} готовит покушение на {target}. Предотвратить?"
        return f"{actor} использует «{act_ru}». Заблокировать?"

    def _answer(self, kind, data):
        if kind == "your_turn":
            p = data
            if p.is_human:
                if not self.is_network: self._show_pass_screen(p, lambda: self._show_actions(p))
                elif self.is_host:
                    if p.id == 0: self._show_actions(p)
                    else: self.host.broadcast({"type": "your_turn"})
                else: self._show_actions(p)
                return _PENDING
            res = []; self.bots[p.id].choose_action(p, self.game, lambda r: res.append(r)); return res[0] if res else ("income", None)
        
        if kind == "choose_lose":
            p = data
            if p.is_human:
                self._show_interactive_cards(p)
                return _PENDING
            res = []; self.bots[p.id].choose_lose(p.influence, lambda c: res.append(c)); return res[0] if res else p.influence[0]
        
        if kind in ("challenge_action", "challenge_block", "block"):
            p, val = data
            if kind == "challenge_block":
                actor = self.engine.action_blocker.name if hasattr(self.engine, 'action_blocker') and self.engine.action_blocker else "Соперник"
                target = ""
            else:
                actor = self.engine.pending_player.name if hasattr(self.engine, 'pending_player') and self.engine.pending_player else "Соперник"
                target = self.engine.pending_target.name if hasattr(self.engine, 'pending_target') and self.engine.pending_target else ""
                
            if p.is_human:
                if not self.is_network: 
                    self._show_pass_screen(p, lambda: self._dispatch_popup(kind, p, val, actor, target))
                elif self.is_host:
                    if p.id == 0: 
                        self._dispatch_popup(kind, p, val, actor, target)
                    else: 
                        self.host.broadcast({"type": kind, "action": val, "role": val, "pool": [], "actor": actor, "target": target})
                else: 
                    self._dispatch_popup(kind, p, val, actor, target)
                return _PENDING
            
            res = []
            if kind == "challenge_action": self.bots[p.id].decide_challenge(val, lambda x: res.append(x), self.game)
            elif kind == "challenge_block": self.bots[p.id].decide_block_challenge(val, lambda x: res.append(x), self.game)
            else: self.bots[p.id].decide_block(val, p.influence, lambda r: res.append(r), self.game)
            return res[0] if res else (False if kind.startswith("challenge") else None)
        
        if kind == "exchange":
            actor, pool, count = data
            if actor.is_human:
                if not self.is_network: 
                    self._show_pass_screen(actor, lambda: self._show_exchange_cards(actor, pool, count))
                elif self.is_host:
                    if actor.id == 0: 
                        self._show_exchange_cards(actor, pool, count)
                    else: 
                        self.host.broadcast({"type": "exchange", "pool": pool, "count": count})
                else: 
                    self._show_exchange_cards(actor, pool, count)
                return _PENDING
            res = []; self.bots[actor.id].choose_exchange(pool, lambda k: res.append(k)); return res[0] if res else pool[:2]

    def _dispatch_popup(self, kind, p, val, actor, target):
        if kind == "challenge_action":
            text = self._get_challenge_text(val, actor, target)
            self._popup_yes_no(text, lambda y: self._submit_answer(y))
        elif kind == "challenge_block": 
            act_ru = self._ru_action(val)
            self._popup_yes_no(f"{actor} заявляет {act_ru} для блокировки. Оспорить?", lambda y: self._submit_answer(y))
        else: 
            text = self._get_block_text(val, actor, target)
            self._popup_block(val, text)

    def _submit_answer(self, answer):
        if self.is_network and not self.is_host: self._send_answer(answer); return
        self.engine.submit(answer)
        if self.is_network and self.is_host: self.network_game.broadcast_state()
        Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def _show_pass_screen(self, player, on_ready):
        self.hand.clear_widgets()
        self.hand.add_widget(Label(text="...", size_hint_x=1))
        content = BoxLayout(orientation="vertical", spacing=15, padding=20)
        content.add_widget(Label(text=f"Передайте устройство:\n{player.name}", font_size=28))
        popup = Popup(title="Передача хода", content=content, size_hint=(0.9, 0.5), auto_dismiss=False)
        btn = Button(text="Готов", size_hint=(1, 0.4)); btn.bind(on_press=lambda b: self._pass_ready(popup, player, on_ready))
        content.add_widget(btn); popup.open()

    def _pass_ready(self, popup, player, on_ready):
        popup.dismiss(); self._active_viewer = player.id
        self.hand.clear_widgets()
        self._refresh_status(); on_ready()

    def _popup_yes_no(self, title, cb):
        content = BoxLayout(orientation="horizontal", spacing=10, padding=10)
        popup = Popup(title=title, content=content, size_hint=(0.85, 0.35), auto_dismiss=False)
        for text, val in [("Да", True), ("Нет", False)]:
            b = Button(text=text); b.bind(on_press=lambda x, v=val: (popup.dismiss(), cb(v))); content.add_widget(b)
        popup.open()

    def _popup_block(self, action, title=None):
        if not title: title = f"Блокировать «{ACTION_NAMES.get(action, action)}»?"
        content = BoxLayout(orientation="vertical", spacing=5, padding=10)
        popup = Popup(title=title, content=content, size_hint=(0.85, 0.5), auto_dismiss=False)
        for r in BLOCKERS.get(action, []):
            b = Button(text=f"Заявить {r}"); b.bind(on_press=lambda x, r=r: (popup.dismiss(), self._submit_answer(r))); content.add_widget(b)
        b = Button(text="Пропустить"); b.bind(on_press=lambda x: (popup.dismiss(), self._submit_answer(None))); content.add_widget(b)
        popup.open()

    def _popup_exchange(self, pool):
        content = BoxLayout(orientation="vertical", spacing=5, padding=10)
        popup = Popup(title="Выберите 2 карты", content=content, size_hint=(0.85, 0.7), auto_dismiss=False)
        sel = []
        def toggle(c, b):
            if c in sel: sel.remove(c); b.background_color = (1,1,1,1)
            elif len(sel) < 2: sel.append(c); b.background_color = (0.5,1,0.5,1)
        for c in pool:
            b = Button(text=c); b.bind(on_press=lambda x, c=c, b=b: toggle(c, b)); content.add_widget(b)
        b = Button(text="Подтвердить"); b.bind(on_press=lambda x: (popup.dismiss(), self._submit_answer(sel[:])) if len(sel)==2 else None); content.add_widget(b)
        popup.open()

    def _show_game_over(self, winner):
        self.actions_bar.clear_widgets(); self.storage.clear_save()
        content = BoxLayout(orientation="vertical", spacing=10, padding=20)
        content.add_widget(Label(text=f"Победитель: {winner.name}" if winner else "Игра окончена", font_size=24))
        popup = Popup(title="Конец", content=content, size_hint=(0.8, 0.4), auto_dismiss=False)
        b = Button(text="В меню"); b.bind(on_press=lambda x: (popup.dismiss(), setattr(self.manager, "current", "menu"))); content.add_widget(b)
        popup.open()

    def _show_actions(self, p):
        self.actions_bar.clear_widgets()
        self.actions_bar.spacing = dp(4) 
        self.actions_bar.padding = [dp(5), dp(5)]
        
        colors = {
            "income": (0.25, 0.25, 0.25, 1),
            "foreign_aid": (0.8, 0.6, 0.2, 1),
            "tax": (0.8, 0.6, 0.2, 1),
            "steal": (0.2, 0.4, 0.8, 1),
            "assassinate": (0.6, 0.2, 0.2, 1),
            "exchange": (0.2, 0.6, 0.4, 1),
            "coup": (0.5, 0.1, 0.1, 1),
        }
        
        actions = [
            ("Доход", "income"), ("Помощь", "foreign_aid"), ("Налог", "tax"), 
            ("Кража", "steal"), ("Убийство", "assassinate"), 
            ("Обмен", "exchange"), ("Переворот", "coup")
        ]

        for label, act in actions:
            wrapper = BoxLayout(padding=[dp(2), dp(5)])
            b = Button(text=label, background_normal='', background_down='',
                       background_color=colors.get(act, (0.5, 0.5, 0.5, 1)),
                       font_size=dp(12), bold=True)
            
            if act == "coup" and p.coins < 7: b.disabled = True
            if act == "assassinate" and p.coins < 3: b.disabled = True
            if b.disabled:
                b.background_color = (0.15, 0.15, 0.15, 1)
                b.color = (0.4, 0.4, 0.4, 1)

            # Явная передача act через a=act
            b.bind(on_press=lambda x, a=act: self._on_action(a))
            wrapper.add_widget(b)
            self.actions_bar.add_widget(wrapper)
        
        self.hand.clear_widgets()
        self.hand.add_widget(Label(size_hint_x=0.2))
        
        for i, c in enumerate(p.influence):
            card = CardWidget(text=c)
            card.opacity = 0
            self.hand.add_widget(card)
            delay = 0.2 + (i * 0.3)
            Clock.schedule_once(lambda dt, crd=card: Animation(opacity=1, duration=1.0, t='in_out_quad').start(crd), delay)
            
        self.hand.add_widget(Label(size_hint_x=0.2))

    def _show_interactive_cards(self, p):
        self.actions_bar.clear_widgets()
        self.actions_bar.add_widget(Label(text="Выберите карту для сброса:", font_size=dp(16), bold=True, color=(1, 0.8, 0.2, 1)))
        
        self.hand.clear_widgets()
        self.hand.add_widget(Label(size_hint_x=0.2))
        for c in p.influence:
            card = CardWidget(text=c, is_clickable=True, on_click=self._on_card_click)
            self.hand.add_widget(card)
        self.hand.add_widget(Label(size_hint_x=0.2))

    def _show_exchange_cards(self, actor, pool, count=2):
        self._exchange_pool = pool
        self._exchange_selected = []
        self._exchange_cards = []
        self._exchange_count = count # Сколько нужно оставить
        
        self.actions_bar.clear_widgets()
        self._update_exchange_actions()
        
        self.hand.clear_widgets()
        self.hand.add_widget(Label(size_hint_x=0.1))
        
        for c in pool:
            card = CardWidget(text=c, is_clickable=True, on_click=self._on_exchange_card_click)
            card.opacity = 0
            self.hand.add_widget(card)
            self._exchange_cards.append(card)
            Clock.schedule_once(lambda dt, crd=card: Animation(opacity=1, duration=0.5).start(crd), 0.1)
            
        self.hand.add_widget(Label(size_hint_x=0.1))

    def _update_exchange_actions(self):
        self.actions_bar.clear_widgets()
        
        left = self._exchange_count - len(self._exchange_selected)
        lbl_text = f"Выбрано: {len(self._exchange_selected)} из {self._exchange_count}"
        self.actions_bar.add_widget(Label(text=lbl_text, font_size=dp(14), color=(1, 0.8, 0.2, 1)))
        
        def confirm_and_animate(instance):
            self.actions_bar.clear_widgets()
            for card in self._exchange_cards:
                c_name = card.text.split('\n')[0].replace('[b]', '').replace('[/b]', '')
                if c_name in self._exchange_selected:
                    Animation(opacity=0, duration=0.3).start(card)
                else:
                    anim = Animation(opacity=0, pos=(card.pos[0], card.pos[1] - dp(100)), duration=0.4, t='in_quad')
                    anim.start(card)
            Clock.schedule_once(lambda dt: self._submit_answer(self._exchange_selected[:]), 0.5)

        btn = Button(text="Подтвердить", background_normal='', background_color=(0.2, 0.6, 0.2, 1), size_hint_x=0.3)
        btn.disabled = len(self._exchange_selected) != self._exchange_count
        btn.bind(on_press=confirm_and_animate)
        self.actions_bar.add_widget(btn)

    def _on_exchange_card_click(self, card_name, card_widget=None):
        if card_widget is None: return
        play_sound("click")
        
        if card_name in self._exchange_selected:
            self._exchange_selected.remove(card_name)
            card_widget.set_selected(False)
        else:
            if len(self._exchange_selected) >= self._exchange_count:
                return
            self._exchange_selected.append(card_name)
            card_widget.set_selected(True)
            
        self._update_exchange_actions()

    def _on_card_click(self, card_name, card_widget=None):
        self.actions_bar.clear_widgets()
        self._submit_answer(card_name)

    def _on_action(self, action):
        play_sound("click")  # Звук
        
        # Ищем нажатую кнопку и запускаем анимацию "сжатия"
        for wrapper in self.actions_bar.children:
            if wrapper.children and hasattr(wrapper.children[0], 'text'):
                btn = wrapper.children[0]
                # Если текст кнопки совпадает с выбранным действием (учитывая русский язык)
                if btn.text == ACTION_NAMES.get(action, action) or btn.text == action:
                    anim = Animation(size=(btn.size[0]*0.9, btn.size[1]*0.9), duration=0.05) + \
                           Animation(size=(btn.size[0], btn.size[1]), duration=0.1)
                    anim.start(btn)
                    break

        p = self.game.players[self.game.current]
        if action in ("steal", "assassinate", "coup"):
            targets = [op for op in self.game.players if op.alive and op.id != p.id]
            if not targets: return
            
            # Небольшая задержка, чтобы анимация началась до открытия окна
            def show_popup(dt):
                content = BoxLayout(orientation="vertical", spacing=5, padding=5)
                popup = Popup(title="Цель", content=content, size_hint=(0.8, 0.6), auto_dismiss=False)
                for t in targets:
                    b = Button(text=f"{t.name} ({t.coins}м, {len(t.influence)}к)")
                    b.bind(on_press=lambda x, t=t: (popup.dismiss(), self._choose_target(action, t)))
                    content.add_widget(b)
                popup.open()
            Clock.schedule_once(show_popup, 0.1)
        else:
            self.actions_bar.clear_widgets()
            if self.is_network and not self.is_host: self._send_action(action)
            else:
                self.engine.submit((action, None))
                if self.is_network and self.is_host: self.network_game.broadcast_state()
                Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def _choose_target(self, action, target):
        self.actions_bar.clear_widgets()
        if self.is_network and not self.is_host: self._send_action(action, target)
        else:
            self.engine.submit((action, target))
            if self.is_network and self.is_host: self.network_game.broadcast_state()
            Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def _flush_log(self):
        if not self.game: return
        for line in self.game.log[self._log_seen:]:
            self.log_box.add_widget(Label(text=line, size_hint_y=None, height=26))
        self._log_seen = len(self.game.log)

class CoupApp(App):
    def build(self):
        sm = ScreenManager()
        for s, n in [(MenuScreen, "menu"), (NetworkMenuScreen, "network_menu"), (HostScreen, "host"), (ClientScreen, "client"), (StatsScreen, "stats"), (RulesScreen, "rules"), (SetupScreen, "setup"), (GameScreen, "game")]:
            sm.add_widget(s(name=n))
        return sm

if __name__ == "__main__":
    CoupApp().run()