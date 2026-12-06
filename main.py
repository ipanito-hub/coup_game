import os
import sys
import json

from kivy.app import App
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.anchorlayout import AnchorLayout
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
from kivy.core.window import Window
from kivy.core.audio import SoundLoader

from engine_v2 import (
    Game, CoupEngine, Player, ACTION_NAMES, BLOCKERS,
    game_to_dict, game_from_dict,
)
from bot import Bot
from storage import Storage
from network import NetworkHost, NetworkClient, NetworkGame

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_PENDING = object()

# Адаптация экрана под мобильную клавиатуру
Window.keyboard_anim_args = {'d': 0.2, 't': 'in_out_quart'}
Window.softinput_mode = "below_target"


def play_sound(sound_type="click"):
    filename = os.path.join(BASE_DIR, "click.wav" if sound_type == "click" else "error.wav")
    if os.path.exists(filename):
        try:
            sound = SoundLoader.load(filename)
            if sound:
                sound.play()
        except Exception:
            pass


def plural_ru(n, one, few, many):
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return few
    return many


def make_input(text="", hint=""):
    return TextInput(
        text=text,
        hint_text=hint,
        multiline=False,
        size_hint=(1, None),
        height=dp(46),
        font_size="16sp",
        foreground_color=(1, 1, 1, 1),
        background_normal="",
        background_active="",
        background_color=(0.2, 0.22, 0.26, 1),
        cursor_color=(1, 0.8, 0.2, 1),
        hint_text_color=(0.55, 0.55, 0.6, 1),
        padding=[dp(12), dp(11), dp(12), dp(11)]
    )


class CardWidget(ButtonBehavior, Label):
    def __init__(self, text, is_clickable=False, on_click=None, **kwargs):
        super().__init__(text="", **kwargs)
        self.card_name = text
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
            "Городовой": (0.2, 0.4, 0.8, 1),
            "Следователь": (0.2, 0.6, 0.4, 1),
        }
        labels = {
            "Губернатор": "[ ГОС ]", "Убийца": "[ УБИ ]", "Княжна": "[ КНЯ ]",
            "Городовой": "[ ГОР ]", "Следователь": "[ СЛЕ ]",
        }

        self.bg_color = colors.get(text, (0.3, 0.3, 0.3, 1))
        self.text = f"[b]{text}[/b]\n\n{labels.get(text, '[ КАРТА ]')}"
        self.markup = True

        with self.canvas.before:
            Color(*self.bg_color)
            self.rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(10)])

            self.border_color_inst = Color(0.1, 0.1, 0.1, 1)
            self.border = RoundedRectangle(
                pos=(self.pos[0] + dp(2), self.pos[1] + dp(2)),
                size=(self.size[0] - dp(4), self.size[1] - dp(4)),
                radius=[dp(8)]
            )

            Color(*self.bg_color)
            self.inner = RoundedRectangle(
                pos=(self.pos[0] + dp(4), self.pos[1] + dp(4)),
                size=(self.size[0] - dp(8), self.size[1] - dp(8)),
                radius=[dp(6)]
            )
        self.bind(pos=self._update_rect, size=self._update_rect)
        self.is_selected = False

    def _update_rect(self, *args):
        self.rect.pos = self.pos
        self.rect.size = self.size
        self.border.pos = (self.pos[0] + dp(2), self.pos[1] + dp(2))
        self.border.size = (self.size[0] - dp(4), self.size[1] - dp(4))
        self.inner.pos = (self.pos[0] + dp(4), self.pos[1] + dp(4))
        self.inner.size = (self.size[0] - dp(8), self.size[1] - dp(8))

    def set_selected(self, selected):
        self.is_selected = selected
        if selected:
            self.border_color_inst.rgba = (1, 0.8, 0.2, 1)
        else:
            self.border_color_inst.rgba = (0.1, 0.1, 0.1, 1)

    def on_press(self):
        if self.is_clickable and self.on_click:
            self.on_click(self.card_name, self)


class MenuScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.storage = Storage()
        layout = BoxLayout(orientation="vertical", padding=dp(25), spacing=dp(10))
        layout.add_widget(Label(text="ПЕРЕВОРОТ", font_size="36sp", size_hint=(1, 0.2)))

        profile_box = BoxLayout(orientation="horizontal", spacing=dp(12), size_hint=(1, None), height=dp(46))
        
        lbl_profile = Label(
            text="Игрок:",
            size_hint=(0.28, 1),
            font_size="17sp",
            bold=True,
            halign="right",
            valign="middle"
        )
        lbl_profile.bind(size=lambda w, s: setattr(w, "text_size", s))
        profile_box.add_widget(lbl_profile)

        self.name_input = make_input(text=self.storage.get_player_name())
        self.name_input.bind(text=lambda inst, val: self.storage.set_player_name(val) if val.strip() else None)
        profile_box.add_widget(self.name_input)
        layout.add_widget(profile_box)

        for text, cb in [
            ("Новая игра", self._go_setup),
            ("Продолжить", self._continue),
            ("Сетевая игра", self._go_network),
            ("Статистика", lambda b: setattr(self.manager, "current", "stats")),
            ("Правила", lambda b: setattr(self.manager, "current", "rules")),
            ("Выход", lambda b: App.get_running_app().stop())
        ]:
            btn = Button(text=text, size_hint=(1, 0.11), font_size="16sp")
            btn.bind(on_press=cb)
            layout.add_widget(btn)

        self.add_widget(layout)

    def on_pre_enter(self, *args):
        self.name_input.text = self.storage.get_player_name()

    def _save_name(self):
        val = self.name_input.text.strip()
        if val:
            self.storage.set_player_name(val)

    def _go_setup(self, *_):
        self._save_name()
        self.manager.current = "setup"

    def _continue(self, *_):
        self._save_name()
        data = self.storage.load_game()
        if data:
            self.manager.get_screen("game").resume(data)
            self.manager.current = "game"

    def _go_network(self, *_):
        self._save_name()
        self.manager.current = "network_menu"


class NetworkMenuScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        layout = BoxLayout(orientation="vertical", padding=40, spacing=20)
        layout.add_widget(Label(text="Сетевая игра", font_size=32))
        for text, cb in [
            ("Создать лобби (Хост)", lambda b: setattr(self.manager, "current", "host")),
            ("Подключиться (Клиент)", lambda b: setattr(self.manager, "current", "client")),
            ("Назад", lambda b: setattr(self.manager, "current", "menu"))
        ]:
            btn = Button(text=text, size_hint=(1, 0.25))
            btn.bind(on_press=cb)
            layout.add_widget(btn)
        self.add_widget(layout)


class HostScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.storage = Storage()
        self.host = None
        layout = BoxLayout(orientation="vertical", padding=dp(15), spacing=dp(8))
        layout.add_widget(Label(text="Лобби хоста", font_size="26sp", bold=True, size_hint=(1, 0.08)))

        top_box = BoxLayout(orientation="horizontal", spacing=dp(10), size_hint=(1, None), height=dp(46))
        lbl_name = Label(text="Ваше имя:", size_hint=(0.35, 1), font_size="16sp", halign="right", valign="middle")
        lbl_name.bind(size=lambda w, s: setattr(w, "text_size", s))
        top_box.add_widget(lbl_name)
        self.name_input = make_input(text=self.storage.get_player_name())
        top_box.add_widget(self.name_input)
        layout.add_widget(top_box)

        # Крупная, яркая строка IP
        self.ip_label = Label(
            text="IP: ...",
            font_size="20sp",
            bold=True,
            color=(1, 0.85, 0.3, 1),
            size_hint=(1, None),
            height=dp(36)
        )
        layout.add_widget(self.ip_label)

        layout.add_widget(Label(text="Игроки в лобби (2–6):", font_size="17sp", size_hint=(1, 0.06)))
        self.players_box = BoxLayout(orientation="vertical", spacing=dp(5), size_hint_y=None)
        self.players_box.bind(minimum_height=self.players_box.setter("height"))
        scroll = ScrollView(size_hint=(1, 0.4))
        scroll.add_widget(self.players_box)
        layout.add_widget(scroll)

        bot_ctrl = BoxLayout(orientation="horizontal", spacing=dp(10), size_hint=(1, None), height=dp(46))
        btn_add_bot = Button(text="+ Бот", font_size="16sp")
        btn_add_bot.bind(on_press=self._add_bot)
        btn_rem_bot = Button(text="− Бот", font_size="16sp")
        btn_rem_bot.bind(on_press=self._rem_bot)
        bot_ctrl.add_widget(btn_add_bot)
        bot_ctrl.add_widget(btn_rem_bot)
        layout.add_widget(bot_ctrl)

        self.start_btn = Button(
            text="Начать игру",
            size_hint=(1, None),
            height=dp(50),
            font_size="17sp",
            bold=True,
            background_normal='',
            background_color=(0.2, 0.6, 0.2, 1)
        )
        self.start_btn.bind(on_press=self._start_game)
        layout.add_widget(self.start_btn)

        cancel_btn = Button(text="Отмена", size_hint=(1, None), height=dp(44), font_size="15sp")
        cancel_btn.bind(on_press=self._cancel)
        layout.add_widget(cancel_btn)

        self.add_widget(layout)

    def on_pre_enter(self, *_):
        self.name_input.text = self.storage.get_player_name()
        self.host = NetworkHost(port=37555)
        self.host.on_lobby_change = lambda: Clock.schedule_once(lambda dt: self._update_lobby_ui(), 0)
        self.ip_label.text = f"Ваш IP: {NetworkHost.get_local_ip()} | Порт: 37555"
        self._update_lobby_ui()

    def _update_lobby_ui(self):
        if not self.host:
            return
        self.players_box.clear_widgets()
        h_name = self.name_input.text.strip() or "Хост"
        self.players_box.add_widget(Label(text=f"[Хост] {h_name}", size_hint_y=None, height=dp(28)))

        for client in self.host.clients:
            self.players_box.add_widget(Label(text=f"[Игрок] {client['name']}", size_hint_y=None, height=dp(28)))

        for i in range(self.host.bots_count):
            self.players_box.add_widget(Label(text=f"[Бот] Бот {i+1}", size_hint_y=None, height=dp(28)))

        total = 1 + len(self.host.clients) + self.host.bots_count
        self.start_btn.disabled = not (2 <= total <= 6)
        self.host.broadcast_lobby(h_name)

    def _add_bot(self, *_):
        if self.host and (1 + len(self.host.clients) + self.host.bots_count) < 6:
            self.host.bots_count += 1
            self._update_lobby_ui()

    def _rem_bot(self, *_):
        if self.host and self.host.bots_count > 0:
            self.host.bots_count -= 1
            self._update_lobby_ui()

    def _start_game(self, *_):
        if not self.host:
            return
        h_name = self.name_input.text.strip() or "Хост"
        self.storage.set_player_name(h_name)

        players = [Player(0, h_name, True)]
        cur_id = 1

        for c in self.host.clients:
            c["id"] = cur_id
            players.append(Player(cur_id, c["name"], True))
            cur_id += 1

        for b in range(self.host.bots_count):
            players.append(Player(cur_id, f"Бот {b+1}", False))
            cur_id += 1

        gs = self.manager.get_screen("game")
        gs.is_network = True
        gs.is_host = True
        gs.my_player_id = 0
        gs.host = self.host
        gs.network_game = NetworkGame(self.host, is_host=True)

        self.host.on_action = gs.handle_network_action
        self.host.on_answer = gs.handle_network_answer
        self.host.on_disconnect = lambda: Clock.schedule_once(
            lambda dt: gs.handle_network_disconnect("Один из игроков покинул партию"), 0
        )

        gs.start(players)
        gs.network_game.game = gs.game

        for c in self.host.clients:
            payload = {
                "type": "start_game",
                "your_id": c["id"],
                "data": game_to_dict(gs.game)
            }
            try:
                c["conn"].sendall((json.dumps(payload, ensure_ascii=False) + '\n').encode('utf-8'))
            except OSError:
                pass

        self.manager.current = "game"
        Clock.schedule_once(lambda dt: gs.network_game.broadcast_state(), 0.5)

    def _cancel(self, *_):
        if self.host:
            self.host.stop()
            self.host = None
        self.manager.current = "network_menu"


class ClientScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.storage = Storage()
        self.client = None
        layout = BoxLayout(orientation="vertical", padding=20, spacing=10)
        layout.add_widget(Label(text="Подключение к игре", font_size=28, size_hint=(1, 0.08)))

        top_box = BoxLayout(orientation="horizontal", spacing=10, size_hint=(1, 0.08))
        top_box.add_widget(Label(text="Ваше имя:", size_hint=(0.35, 1)))
        self.name_input = make_input(text=self.storage.get_player_name())
        top_box.add_widget(self.name_input)
        layout.add_widget(top_box)

        ip_box = BoxLayout(orientation="horizontal", spacing=10, size_hint=(1, 0.08))
        ip_box.add_widget(Label(text="IP хоста:", size_hint=(0.35, 1)))
        self.ip_input = make_input(text=self.storage.get_last_ip(), hint="192.168.1.X")
        ip_box.add_widget(self.ip_input)
        layout.add_widget(ip_box)

        self.conn_btn = Button(text="Подключиться", size_hint=(1, 0.1))
        self.conn_btn.bind(on_press=self._connect)
        layout.add_widget(self.conn_btn)

        self.status = Label(text="", size_hint=(1, 0.08))
        layout.add_widget(self.status)

        layout.add_widget(Label(text="Состав лобби:", font_size=18, size_hint=(1, 0.06)))
        self.lobby_box = BoxLayout(orientation="vertical", spacing=5, size_hint_y=None)
        self.lobby_box.bind(minimum_height=self.lobby_box.setter("height"))
        scroll = ScrollView(size_hint=(1, 0.4))
        scroll.add_widget(self.lobby_box)
        layout.add_widget(scroll)

        back = Button(text="Назад", size_hint=(1, 0.08))
        back.bind(on_press=self._cancel)
        layout.add_widget(back)
        self.add_widget(layout)

    def on_pre_enter(self, *args):
        self.name_input.text = self.storage.get_player_name()
        last_ip = self.storage.get_last_ip()
        if last_ip:
            self.ip_input.text = last_ip

    def _connect(self, *_):
        ip = self.ip_input.text.strip() or "127.0.0.1"
        c_name = self.name_input.text.strip() or "Клиент"

        self.storage.set_player_name(c_name)
        self.storage.set_last_ip(ip)

        self.status.text = "Подключение..."
        self.conn_btn.disabled = True

        def on_error(err):
            Clock.schedule_once(lambda dt: self._handle_conn_fail(err), 0)

        def on_disconnect():
            Clock.schedule_once(
                lambda dt: self.manager.get_screen("game").handle_network_disconnect("Связь с хостом потеряна"), 0
            )

        self.client = NetworkClient(
            host_ip=ip, port=37555,
            on_state=self._on_state,
            on_event=self._on_event,
            on_disconnect=on_disconnect,
            on_connect_error=on_error,
            on_lobby=lambda players: Clock.schedule_once(lambda dt: self._update_lobby(players), 0)
        )

        def send_hello(dt):
            if self.client and self.client.running:
                self.client.send({"type": "hello", "name": c_name})
                self.status.text = "Подключено! Ожидание старта хостом..."
            elif self.client and not self.client.running:
                pass
            else:
                Clock.schedule_once(send_hello, 0.2)

        Clock.schedule_once(send_hello, 0.2)

    def _handle_conn_fail(self, err):
        self.status.text = "Ошибка подключения.\nПроверьте IP и сеть."
        self.conn_btn.disabled = False

    def _update_lobby(self, players):
        self.lobby_box.clear_widgets()
        for p in players:
            role_tag = "[Хост]" if p.get("is_host") else ("[Бот]" if p.get("is_bot") else "[Игрок]")
            self.lobby_box.add_widget(Label(text=f"{role_tag} {p.get('name')}", size_hint_y=None, height=dp(28)))

    def _on_state(self, data):
        Clock.schedule_once(lambda dt: self.manager.get_screen("game").load_network_state(data), 0)

    def _on_event(self, msg):
        Clock.schedule_once(lambda dt: self.manager.get_screen("game").handle_network_event(msg), 0)

    def _cancel(self, *_):
        if self.client:
            self.client.stop()
            self.client = None
        self.conn_btn.disabled = False
        self.status.text = ""
        self.lobby_box.clear_widgets()
        self.manager.current = "network_menu"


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
            pct = f"{int(w / g * 100)}%" if g else "—"
            self.list_box.add_widget(Label(text=f"{name}: {g} игр, {w} побед ({pct})", size_hint_y=None, height=dp(30)))


class RulesScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        layout = BoxLayout(orientation="vertical", padding=15, spacing=10)
        layout.add_widget(Label(text="Правила игры", font_size=28, size_hint=(1, 0.08)))
        text = (
            "[b][color=ffcc00]Цель[/color][/b]\nОстаться последним с влиянием.\n\n"
            "[b][color=ffcc00]Действия в ход[/color][/b]\n"
            "[color=66ccff]Доход:[/color] +1 монета\n"
            "[color=66ccff]Помощь:[/color] +2 монеты [i](блок: Губернатор)[/i]\n"
            "[color=66ccff]Налог:[/color] +3 монеты [i](Губернатор)[/i]\n"
            "[color=66ccff]Кража:[/color] +2 монеты [i](Городовой, блок: Городовой/Следователь)[/i]\n"
            "[color=66ccff]Убийство:[/color] -3 монеты, -1 влияние [i](Убийца, блок: Княжна)[/i]\n"
            "[color=66ccff]Обмен:[/color] взять 2 карты из колоды, вернуть лишние [i](Следователь)[/i]\n"
            "[color=66ccff]Переворот:[/color] -7 монет, -1 влияние [i](нельзя блокировать)[/i]\n\n"
            "[b][color=ffcc00]Порядок оспаривания и блокировок[/color][/b]\n"
            "1. Заявление действия: соперники могут оспорить наличие карты роли.\n"
            "2. Блокировка: если никто не оспорил, цель (или любой при Помощи) может заявить блок.\n"
            "3. Оспаривание блока: игрок может оспорить заявленную карту блокировки."
        )
        content = BoxLayout(orientation="vertical", size_hint_y=None, padding=[10, 0])
        content.bind(minimum_height=content.setter("height"))
        lbl = Label(text=text, markup=True, size_hint_y=None, halign="left", valign="top", font_size=dp(15))
        lbl.bind(width=lambda *x: setattr(lbl, "text_size", (lbl.width, None)))
        lbl.bind(texture_size=lambda widget, size: setattr(widget, "height", size[1]))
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
        self.storage = Storage()
        self.count = 3
        self.rows = []
        root = BoxLayout(orientation="vertical", padding=15, spacing=10)
        root.add_widget(Label(text="Настройка игроков (Hot-seat)", font_size=28))

        top = BoxLayout(size_hint=(1, 0.1), spacing=10)
        top.add_widget(Label(text="Игроков:"))
        self.count_label = Label(text=str(self.count))
        top.add_widget(self.count_label)
        minus = Button(text="−", size_hint=(0.15, 1))
        minus.bind(on_press=lambda b: self._change_count(-1))
        plus = Button(text="+", size_hint=(0.15, 1))
        plus.bind(on_press=lambda b: self._change_count(1))
        top.add_widget(minus)
        top.add_widget(plus)
        root.add_widget(top)

        self.rows_box = BoxLayout(orientation="vertical", spacing=5, size_hint_y=None)
        self.rows_box.bind(minimum_height=self.rows_box.setter("height"))
        self.scroll = ScrollView(size_hint=(1, 0.7))
        self.scroll.add_widget(self.rows_box)
        root.add_widget(self.scroll)

        bottom = BoxLayout(size_hint=(1, 0.1), spacing=10)
        back = Button(text="Назад")
        back.bind(on_press=lambda b: setattr(self.manager, "current", "menu"))
        start = Button(text="Начать игру")
        start.bind(on_press=self.start_game)
        bottom.add_widget(back)
        bottom.add_widget(start)
        root.add_widget(bottom)
        self.add_widget(root)

    def on_pre_enter(self, *args):
        names = [n.text for n, _ in self.rows]
        saved_name = self.storage.get_player_name()
        if names:
            names[0] = saved_name
        self._rebuild_rows(existing_names=names)

    def _change_count(self, delta):
        names = [n.text for n, _ in self.rows]
        self.count = max(2, min(6, self.count + delta))
        self.count_label.text = str(self.count)
        self._rebuild_rows(existing_names=names)

    def _rebuild_rows(self, existing_names=None):
        self.rows_box.clear_widgets()
        self.rows = []
        saved_name = self.storage.get_player_name()

        for i in range(self.count):
            row = BoxLayout(size_hint_y=None, height=dp(60), spacing=5)
            if existing_names and i < len(existing_names) and existing_names[i]:
                default = existing_names[i]
            else:
                default = saved_name if i == 0 else f"Игрок {i + 1}"

            name = make_input(text=default)
            name.size_hint_x = 0.6
            name.bind(focus=self._on_input_focus)

            state = {"human": True}
            btn = Button(text="Человек", size_hint_x=0.4)
            btn.bind(on_press=lambda b, st=state, tb=btn: self._toggle_type(st, tb))
            row.add_widget(name)
            row.add_widget(btn)
            self.rows_box.add_widget(row)
            self.rows.append((name, state))

    def _on_input_focus(self, instance, is_focused):
        if is_focused and hasattr(self, "scroll"):
            Clock.schedule_once(lambda dt: self.scroll.scroll_to(instance, padding=dp(20)), 0.15)

    def _toggle_type(self, state, btn):
        state["human"] = not state["human"]
        btn.text = "Человек" if state["human"] else "Бот"

    def start_game(self, *_):
        if self.rows:
            p1_name = self.rows[0][0].text.strip()
            if p1_name:
                self.storage.set_player_name(p1_name)

        players = [Player(i, n.text.strip() or f"Игрок {i + 1}", s["human"]) for i, (n, s) in enumerate(self.rows)]
        gs = self.manager.get_screen("game")
        gs.is_network = False
        gs.my_player_id = None
        gs.start(players)
        self.manager.current = "game"


class GameScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.storage = Storage()
        self.is_network = False
        self.is_host = True
        self.my_player_id = None
        self.host = None
        self.client = None
        self.network_game = None

        self._log_seen = 0
        self._active_viewer = None
        self.bots = {}
        self.game = None
        self.engine = None
        self._current_popup = None

        self._exchange_pool = []
        self._exchange_selected = []
        self._exchange_cards = []
        self._exchange_count = 2

        with self.canvas.before:
            Color(0.12, 0.12, 0.15, 1)
            self.bg_rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._update_bg, size=self._update_bg)

        root = BoxLayout(orientation="vertical", padding=(dp(10), dp(36), dp(10), dp(28)), spacing=dp(6))

        self.status_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(3))
        self.status_box.bind(minimum_height=self.status_box.setter("height"))
        self.status_scroll = ScrollView(size_hint_y=None, height=0, do_scroll_x=False, bar_width=dp(3))
        self.status_scroll.add_widget(self.status_box)
        root.add_widget(self.status_scroll)

        self.log_box = BoxLayout(
            orientation="vertical", size_hint_y=None, padding=(dp(8), dp(4)), spacing=dp(3)
        )
        self.log_box.bind(minimum_height=self.log_box.setter("height"))
        self.log_scroll = ScrollView(do_scroll_x=False, scroll_y=0, bar_width=dp(4))
        self.log_scroll.add_widget(self.log_box)
        root.add_widget(self.log_scroll)

        self.actions_bar = BoxLayout(size_hint_y=None, height=0, spacing=dp(6))
        root.add_widget(self.actions_bar)

        self.hand = BoxLayout(size_hint_y=None, height=0)
        root.add_widget(self.hand)

        def resize_status(*_):
            available = root.height - self.actions_bar.height - self.hand.height
            self.status_scroll.height = min(
                self.status_box.minimum_height,
                root.height * 0.32,
                max(0, available - dp(100)),
            )

        def resize_actions(*_):
            widgets = self.actions_bar.children
            if not widgets:
                self.actions_bar.height = 0
            elif isinstance(widgets[0], GridLayout):
                self.actions_bar.height = widgets[0].minimum_height
            else:
                self.actions_bar.height = dp(48)

        def collapse_empty_hand(*_):
            if not self.hand.children:
                self.hand.height = 0

        root.bind(height=resize_status)
        self.status_box.bind(minimum_height=resize_status)
        self.actions_bar.bind(children=resize_actions, height=resize_status)
        self.hand.bind(children=collapse_empty_hand, height=resize_status)

        self.add_widget(root)

    def on_leave(self, *args):
        if self._current_popup:
            self._current_popup.dismiss()
            self._current_popup = None
        if self.is_network:
            if self.is_host and self.host:
                self.host.stop()
                self.host = None
            elif self.client:
                self.client.stop()
                self.client = None
            self.is_network = False

    def _update_bg(self, *args):
        self.bg_rect.pos = self.pos
        self.bg_rect.size = self.size

    def start(self, players):
        if not self.is_network:
            self.storage.clear_save()
        self.game = Game(players)
        self.engine = CoupEngine(self.game)
        self.bots = {p.id: Bot() for p in players if not p.is_human}
        self._log_seen = 0
        self.actions_bar.clear_widgets()
        self.log_box.clear_widgets()
        self.hand.clear_widgets()

        if self.is_network:
            self._active_viewer = self.my_player_id

        self.engine.start_turn()
        Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def resume(self, data):
        self.is_network = False
        self.my_player_id = None
        self.game = game_from_dict(data)
        self.engine = CoupEngine(self.game)
        self.bots = {p.id: Bot() for p in self.game.players if not p.is_human}
        self.actions_bar.clear_widgets()
        self.log_box.clear_widgets()
        self.hand.clear_widgets()
        self._log_seen = 0
        self._flush_log()
        self._refresh_status()
        self.engine.start_turn()
        Clock.schedule_once(lambda dt: self._tick(), 0.3)

    def load_network_state(self, data):
        self.game = game_from_dict(data)
        self._refresh_status()
        self._flush_log()
        if self.is_network:
            self._update_my_hand()

    def handle_network_action(self, action, target):
        if not self.is_network or not self.is_host:
            return
        t_obj = next((p for p in self.game.players if p.name == target), None) if target else None
        self.engine.submit((action, t_obj))
        self.network_game.broadcast_state()
        Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def handle_network_answer(self, answer):
        if not self.is_network or not self.is_host:
            return
        self.engine.submit(answer)
        self.network_game.broadcast_state()
        Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def handle_network_event(self, msg):
        t = msg.get("type")
        actor = msg.get("actor", "Соперник")
        target = msg.get("target", "")
        action = msg.get("action")

        if t == "start_game":
            self.is_network = True
            self.is_host = False
            self.my_player_id = msg.get("your_id")
            self.load_network_state(msg.get("data"))
            self.manager.current = "game"
            return

        my_p = self._get_my_player()
        if t == "your_turn" and my_p:
            self._show_actions(my_p)
        elif t == "choose_lose" and my_p:
            self._show_interactive_cards(my_p)
        elif t == "player_eliminated" and my_p:
            self._popup_eliminated(my_p, msg.get("card", ""))
        elif t == "challenge_action":
            text = self._get_challenge_text(action, actor, target)
            self._popup_yes_no("Этап 1: Оспаривание", text, lambda y: self._send_answer(y))
        elif t == "challenge_block":
            act_ru = self._ru_action(action)
            self._popup_yes_no(
                "Этап 3: Оспаривание блока",
                f"{actor} заявляет «{act_ru}» для блокировки.\nОспорить его заявление?",
                lambda y: self._send_answer(y)
            )
        elif t == "block":
            text = self._get_block_text(action, actor, target)
            self._popup_block(action, "Этап 2: Блокировка", text, player=my_p)
        elif t == "exchange" and my_p:
            self._show_exchange_cards(my_p, msg.get("pool", []), msg.get("count", 2))

    def _get_my_player(self):
        if not self.game:
            return None
        target_id = self.my_player_id if self.is_network else self._active_viewer
        if target_id is None:
            return None
        return next((p for p in self.game.players if p.id == target_id), None)

    def _update_my_hand(self):
        my_p = self._get_my_player()
        if my_p:
            cards = [CardWidget(text=c) for c in my_p.influence]
            self._layout_cards(cards)
            for card in cards:
                card.opacity = 1

    def _send_action(self, action, target=None):
        if self.client:
            self.client.send({"type": "action", "action": action, "target": target.name if target else None})

    def _send_answer(self, answer):
        if self.client:
            self.client.send({"type": "answer", "answer": answer})

    def _refresh_status(self):
        self.status_box.clear_widgets()
        if not self.game:
            return

        active_row = None
        for p in self.game.players:
            active = p.alive and p.id == self.game.current
            row = BoxLayout(size_hint_y=None, height=dp(28), padding=(dp(6), 0), spacing=dp(4))

            if active:
                with row.canvas.before:
                    Color(0.24, 0.21, 0.13, 1)
                    background = RoundedRectangle(pos=row.pos, size=row.size, radius=[dp(6)])

                def update_bg(widget, value, rect=background):
                    rect.pos = widget.pos
                    rect.size = widget.size

                row.bind(pos=update_bg, size=update_bg)
                active_row = row

            is_me = (self.is_network and p.id == self.my_player_id)
            name_prefix = "> " if active else ""
            name_suffix = " (Вы)" if is_me else ""
            name = Label(
                text=f"{name_prefix}{p.name}{name_suffix}",
                font_size="13sp",
                bold=active or is_me,
                color=(1, 0.85, 0.45, 1) if active else (0.9, 0.9, 0.94, 1),
                halign="left",
                valign="middle",
                shorten=True,
                shorten_from="right",
            )
            name.bind(size=lambda widget, size: setattr(widget, "text_size", size))
            row.add_widget(name)

            if p.alive:
                count = len(p.influence)
                card_word = plural_ru(count, "карта", "карты", "карт")
                row.add_widget(Label(text=f"{p.coins} м.", size_hint_x=None, width=dp(46), font_size="13sp"))
                row.add_widget(Label(text=f"{count} {card_word}", size_hint_x=None, width=dp(56), font_size="13sp"))
            else:
                row.add_widget(
                    Label(text="Выбыл", size_hint_x=None, width=dp(64), font_size="13sp", color=(0.65, 0.65, 0.7, 1))
                )

            self.status_box.add_widget(row)

        if active_row is not None:
            def reveal_active(dt):
                if active_row.parent is self.status_box:
                    self.status_scroll.scroll_to(active_row, padding=dp(2), animate=False)
            Clock.schedule_once(reveal_active, 0)

    def _flush_log(self):
        if not self.game:
            return

        if self._log_seen > len(self.game.log):
            self.log_box.clear_widgets()
            self._log_seen = 0

        lines = self.game.log[self._log_seen:]
        if not lines:
            return

        follow = self.log_scroll.scroll_y <= 0.02 or self.log_box.height <= self.log_scroll.height

        def wrap_entry(widget, width):
            widget.text_size = (max(dp(1), width), None)

        def resize_entry(widget, size):
            widget.height = max(dp(22), size[1] + dp(4))

        for line in lines:
            entry = Label(
                text=line,
                size_hint_y=None,
                height=dp(22),
                font_size="13sp",
                halign="left",
                valign="middle",
                color=(0.9, 0.9, 0.94, 1),
            )
            entry.bind(width=wrap_entry, texture_size=resize_entry)
            wrap_entry(entry, entry.width)
            self.log_box.add_widget(entry)

        self._log_seen = len(self.game.log)
        if follow:
            self.log_scroll.scroll_y = 0

    def _tick(self):
        self._flush_log()
        self._refresh_status()
        if self.is_network:
            self._update_my_hand()

        req = self.engine.next_request()
        if req is None:
            return

        kind, data = req
        if kind == "game_over":
            self._show_game_over(data)
            return

        if kind == "your_turn" and data.is_human and not self.is_network:
            self._autosave()

        answer = self._answer(kind, data)
        if answer is _PENDING:
            return

        self.engine.submit(answer)
        if self.is_network and self.is_host:
            self.network_game.broadcast_state()

        Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def _autosave(self):
        if not self.game:
            return
        try:
            self.storage.save_game(game_to_dict(self.game))
        except Exception:
            pass

    def _ru_action(self, action):
        mapping = {
            "tax": "Налог", "exchange": "Обмен", "assassinate": "Убийство",
            "steal": "Кража", "foreign_aid": "Помощь извне", "coup": "Переворот",
            "income": "Доход"
        }
        return mapping.get(action, action)

    def _get_challenge_text(self, action, actor, target):
        act_ru = self._ru_action(action)
        return f"{actor} объявляет «{act_ru}»" + (f" против {target}." if target else ".") + "\nОспорить наличие карты роли?"

    def _get_block_text(self, action, actor, target):
        act_ru = self._ru_action(action)
        return f"{actor} применяет «{act_ru}»" + (f" к {target}." if target else ".") + "\nОбъявить блокировку роли?"

    def _answer(self, kind, data):
        if kind == "your_turn":
            p = data
            if p.is_human:
                if not self.is_network:
                    self._show_pass_screen(p, lambda: self._show_actions(p))
                elif self.is_host:
                    if p.id == 0:
                        self._show_actions(p)
                    else:
                        self.host.broadcast({"type": "your_turn"})
                else:
                    self._show_actions(p)
                return _PENDING
            res = []
            self.bots[p.id].choose_action(p, self.game, lambda r: res.append(r))
            return res[0] if res else ("income", None)

        if kind == "choose_lose":
            p = data
            if p.is_human:
                if not self.is_network:
                    self._show_pass_screen(p, lambda: self._show_interactive_cards(p))
                elif self.is_host and p.id != 0:
                    self.host.broadcast({"type": "choose_lose"})
                else:
                    self._show_interactive_cards(p)
                return _PENDING
            res = []
            self.bots[p.id].choose_lose(p.influence, lambda c: res.append(c))
            return res[0] if res else p.influence[0]

        if kind == "player_eliminated":
            p, lost_card = data
            if p.is_human:
                if not self.is_network:
                    self._show_pass_screen(p, lambda: self._popup_eliminated(p, lost_card))
                elif self.is_host:
                    if p.id == 0:
                        self._popup_eliminated(p, lost_card)
                    else:
                        self.host.broadcast({"type": "player_eliminated", "card": lost_card})
                else:
                    self._popup_eliminated(p, lost_card)
                return _PENDING
            return True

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
                        self.host.broadcast({"type": kind, "action": val, "actor": actor, "target": target})
                else:
                    self._dispatch_popup(kind, p, val, actor, target)
                return _PENDING

            res = []
            if kind == "challenge_action":
                self.bots[p.id].decide_challenge(val, lambda x: res.append(x), self.game)
            elif kind == "challenge_block":
                self.bots[p.id].decide_block_challenge(val, lambda x: res.append(x), self.game)
            else:
                self.bots[p.id].decide_block(val, p.influence, lambda r: res.append(r), self.game)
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
            res = []
            self.bots[actor.id].choose_exchange(pool, lambda k: res.append(k), count=count)
            return res[0] if res else pool[:count]

    def _dispatch_popup(self, kind, p, val, actor, target):
        if kind == "challenge_action":
            text = self._get_challenge_text(val, actor, target)
            self._popup_yes_no("Этап 1: Оспаривание", text, lambda y: self._submit_answer(y))
        elif kind == "challenge_block":
            act_ru = self._ru_action(val)
            self._popup_yes_no(
                "Этап 3: Оспаривание блока",
                f"{actor} заявляет «{act_ru}» для блокировки.\nОспорить его заявление?",
                lambda y: self._submit_answer(y)
            )
        else:
            text = self._get_block_text(val, actor, target)
            self._popup_block(val, "Этап 2: Блокировка", text, player=p)

    def _submit_answer(self, answer):
        if self.is_network and not self.is_host:
            self._send_answer(answer)
            return
        self.engine.submit(answer)
        if self.is_network and self.is_host:
            self.network_game.broadcast_state()
        Clock.schedule_once(lambda dt: self._tick(), 0.2)

    def _show_pass_screen(self, player, on_ready):
        self._active_viewer = None
        self.hand.clear_widgets()
        self.actions_bar.clear_widgets()
        self._refresh_status()

        content = BoxLayout(orientation="vertical", spacing=dp(15), padding=dp(15))
        lbl = Label(
            text=f"Передайте устройство:\n[b]{player.name}[/b]",
            font_size="18sp",
            markup=True,
            halign="center",
            valign="middle",
            size_hint=(1, 0.6)
        )
        lbl.bind(size=lambda w, s: setattr(w, "text_size", (w.width - dp(10), None)))
        content.add_widget(lbl)

        popup = Popup(
            title="Передача хода",
            title_size="16sp",
            content=content,
            size_hint=(0.85, 0.4),
            auto_dismiss=False
        )
        self._current_popup = popup

        btn = Button(text="Готов", font_size="16sp", size_hint=(1, 0.4))
        btn.bind(on_press=lambda b: self._pass_ready(popup, player, on_ready))
        content.add_widget(btn)
        popup.open()

    def _pass_ready(self, popup, player, on_ready):
        popup.dismiss()
        self._current_popup = None
        self._active_viewer = player.id
        self.hand.clear_widgets()
        self._refresh_status()
        self._update_my_hand()
        on_ready()

    def _popup_yes_no(self, stage_title, question_text, cb):
        content = BoxLayout(orientation="vertical", spacing=dp(10), padding=dp(10))
        lbl = Label(
            text=question_text,
            font_size="15sp",
            halign="center",
            valign="middle",
            size_hint=(1, 0.55)
        )
        lbl.bind(size=lambda w, s: setattr(w, "text_size", (w.width - dp(10), None)))
        content.add_widget(lbl)

        btn_box = BoxLayout(orientation="horizontal", spacing=dp(10), size_hint=(1, 0.45))
        popup = Popup(
            title=stage_title,
            title_size="15sp",
            content=content,
            size_hint=(0.85, 0.35),
            auto_dismiss=False
        )
        self._current_popup = popup

        for text, val in [("Да", True), ("Нет", False)]:
            b = Button(text=text, font_size="16sp")
            b.bind(on_press=lambda x, v=val: (popup.dismiss(), setattr(self, "_current_popup", None), cb(v)))
            btn_box.add_widget(b)

        content.add_widget(btn_box)
        popup.open()

    def _popup_eliminated(self, player, lost_card):
        content = BoxLayout(orientation="vertical", spacing=dp(12), padding=dp(15))
        lbl = Label(
            text=f"Вы потеряли влияние!\n\nРаскрыта последняя карта:\n[b]{lost_card}[/b]\n\nВы выбываете из игры.",
            font_size="16sp",
            markup=True,
            halign="center",
            valign="middle",
            size_hint=(1, 0.65)
        )
        lbl.bind(size=lambda w, s: setattr(w, "text_size", (w.width - dp(10), None)))
        content.add_widget(lbl)

        popup = Popup(
            title="Поражение",
            title_size="16sp",
            content=content,
            size_hint=(0.85, 0.42),
            auto_dismiss=False
        )
        self._current_popup = popup

        btn = Button(text="Принять", font_size="16sp", size_hint=(1, 0.35))
        btn.bind(on_press=lambda x: (popup.dismiss(), setattr(self, "_current_popup", None), self._submit_answer(True)))
        content.add_widget(btn)
        popup.open()

    def _popup_block(self, action, title=None, text=None, player=None):
        if not title:
            title = f"Блокировать «{ACTION_NAMES.get(action, action)}»?"
        content = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(10))

        if text:
            lbl = Label(
                text=text,
                font_size="15sp",
                halign="center",
                valign="middle",
                size_hint=(1, 0.35)
            )
            lbl.bind(size=lambda w, s: setattr(w, "text_size", (w.width - dp(10), None)))
            content.add_widget(lbl)

        btn_box = BoxLayout(orientation="vertical", spacing=dp(5), size_hint=(1, 0.65 if text else 1))
        popup = Popup(title=title, content=content, size_hint=(0.85, 0.52 if text else 0.42), auto_dismiss=False)
        self._current_popup = popup

        for r in BLOCKERS.get(action, []):
            b = Button(text=f"Заявить {r}", font_size="15sp")
            b.bind(on_press=lambda x, role=r: (popup.dismiss(), setattr(self, "_current_popup", None), self._submit_answer(role)))
            btn_box.add_widget(b)

        b_pass = Button(text="Пропустить", font_size="15sp")
        b_pass.bind(on_press=lambda x: (popup.dismiss(), setattr(self, "_current_popup", None), self._submit_answer(None)))
        btn_box.add_widget(b_pass)

        content.add_widget(btn_box)
        popup.open()

    def _show_game_over(self, winner):
        self.actions_bar.clear_widgets()
        self.hand.clear_widgets()
        if not self.is_network:
            self.storage.clear_save()

        my_id = self.my_player_id if self.is_network else (0 if self.game and self.game.players[0].is_human and not any(p.is_human for p in self.game.players[1:]) else None)
        is_winner = (winner is not None and my_id is not None and winner.id == my_id)
        is_single_or_net = my_id is not None

        content = BoxLayout(orientation="vertical", spacing=dp(15), padding=dp(18))

        if is_single_or_net:
            if is_winner:
                title = "ПОБЕДА"
                text = (
                    "[size=26sp][b][color=ffcc00]ТРИУМФ![/color][/b][/size]\n\n"
                    "[size=18sp]Вы устранили всех соперников\nи захватили абсолютную власть![/size]"
                )
            else:
                title = "ПОРАЖЕНИЕ"
                w_name = winner.name if winner else "Соперник"
                text = (
                    "[size=24sp][b][color=cc4444]ИГРА ОКОНЧЕНА[/color][/b][/size]\n\n"
                    f"[size=18sp]Власть захватил:\n[b]{w_name}[/b][/size]"
                )
        else:
            title = "КОНЕЦ ИГРЫ"
            w_name = winner.name if winner else "Ничья"
            text = f"[size=22sp]Победитель партии:\n[b][color=ffcc00]{w_name}[/color][/b][/size]"

        lbl = Label(
            text=text,
            markup=True,
            halign="center",
            valign="middle",
            size_hint=(1, 0.65)
        )
        lbl.bind(size=lambda w, s: setattr(w, "text_size", (w.width - dp(10), None)))
        content.add_widget(lbl)

        btn = Button(
            text="В главное меню",
            font_size="18sp",
            bold=True,
            size_hint=(1, 0.35),
            background_normal='',
            background_color=(0.2, 0.55, 0.25, 1) if is_winner else (0.3, 0.32, 0.38, 1)
        )

        popup = Popup(
            title=title,
            title_size="20sp",
            content=content,
            size_hint=(0.9, 0.52),
            auto_dismiss=False
        )
        self._current_popup = popup

        def go_to_menu(instance):
            popup.dismiss()
            self._current_popup = None
            self.manager.current = "menu"

        btn.bind(on_release=go_to_menu)
        content.add_widget(btn)
        popup.open()

    def handle_network_disconnect(self, reason="Связь потеряна"):
        if not self.is_network:
            return

        # Если матч уже завершен (победитель определен), выход клиента не считается крашем
        if self.engine and self.engine.is_finished:
            return

        if self._current_popup:
            self._current_popup.dismiss()
            self._current_popup = None

        self.on_leave()
        self.actions_bar.clear_widgets()
        self.hand.clear_widgets()

        content = BoxLayout(orientation="vertical", spacing=dp(10), padding=dp(15))
        content.add_widget(Label(text=f"{reason}.\nПартия прервана.", font_size="16sp", halign="center"))
        popup = Popup(title="Отключение", content=content, size_hint=(0.85, 0.35), auto_dismiss=False)
        self._current_popup = popup
        btn = Button(text="В меню", size_hint=(1, 0.4))
        btn.bind(on_press=lambda b: (popup.dismiss(), setattr(self, "_current_popup", None), setattr(self.manager, "current", "menu")))
        content.add_widget(btn)
        popup.open()

    def _layout_cards(self, cards, exchange=False):
        self.hand.clear_widgets()
        if not cards:
            return

        frame = AnchorLayout(anchor_x="center", anchor_y="center")
        grid = GridLayout(
            cols=2, size_hint=(None, None), spacing=dp(6),
            col_force_default=True, row_force_default=True,
        )
        for card in cards:
            grid.add_widget(card)

        frame.add_widget(grid)
        self.hand.add_widget(frame)

        def resize(*_):
            gap = dp(6)
            wide = frame.width >= 4 * dp(90) + 3 * gap
            cols = min(len(cards), 4 if exchange and wide else 2)
            rows = (len(cards) + cols - 1) // cols
            card_width = min(dp(90), max(dp(1), (frame.width - gap * (cols - 1)) / cols))
            card_height = dp(88) if rows > 1 else dp(108)

            grid.cols = cols
            grid.col_default_width = card_width
            grid.row_default_height = card_height
            grid.size = (
                cols * card_width + (cols - 1) * gap,
                rows * card_height + (rows - 1) * gap,
            )
            self.hand.height = grid.height

            for card in cards:
                card.size = (card_width, card_height)
                card.text_size = (max(dp(1), card_width - dp(8)), None)
                card.font_size = "12sp"

        frame.bind(width=resize)
        resize()

    def _show_actions(self, p):
        self.actions_bar.clear_widgets()

        colors = {
            "income": (0.25, 0.25, 0.29, 1),
            "foreign_aid": (0.45, 0.34, 0.14, 1),
            "tax": (0.45, 0.34, 0.14, 1),
            "steal": (0.19, 0.34, 0.58, 1),
            "assassinate": (0.54, 0.20, 0.24, 1),
            "exchange": (0.16, 0.42, 0.29, 1),
            "coup": (0.49, 0.14, 0.18, 1),
        }
        actions = [
            ("Доход", "income"),
            ("Помощь", "foreign_aid"),
            ("Налог", "tax"),
            ("Кража", "steal"),
            ("Убийство · 3", "assassinate"),
            ("Обмен", "exchange"),
            ("Переворот · 7", "coup"),
        ]

        grid = GridLayout(
            cols=3, spacing=dp(6),
            row_force_default=True, row_default_height=dp(48),
        )

        for label, act in actions:
            b = Button(
                text=label,
                background_normal='',
                background_down='',
                background_disabled_normal='',
                background_color=colors[act],
                font_size="13sp",
                bold=True,
                halign="center",
                valign="middle",
            )
            b.bind(size=lambda widget, size: setattr(
                widget, "text_size", (max(dp(1), size[0] - dp(6)), size[1])
            ))

            if p.coins >= 10 and act != "coup":
                b.disabled = True
            elif act == "coup" and p.coins < 7:
                b.disabled = True
            elif act == "assassinate" and p.coins < 3:
                b.disabled = True

            if b.disabled:
                b.background_color = (0.15, 0.15, 0.17, 1)
                b.disabled_color = (0.63, 0.63, 0.67, 1)

            b.bind(on_release=lambda button, a=act: self._on_action(a, button))
            grid.add_widget(b)

        self.actions_bar.add_widget(grid)
        grid.bind(minimum_height=lambda widget, height: setattr(
            self.actions_bar, "height", height
        ) if widget.parent is self.actions_bar else None)

        self._update_my_hand()

    def _show_interactive_cards(self, p):
        self.actions_bar.clear_widgets()
        self.actions_bar.add_widget(Label(
            text="Выберите карту для сброса", font_size="16sp", bold=True, color=(1, 0.8, 0.2, 1)
        ))
        cards = [CardWidget(text=c, is_clickable=True, on_click=self._on_card_click) for c in p.influence]
        self._layout_cards(cards)

    def _show_exchange_cards(self, actor, pool, count=2):
        self._exchange_pool = pool
        self._exchange_selected = []
        self._exchange_count = count
        self._exchange_cards = [
            CardWidget(text=c, is_clickable=True, on_click=self._on_exchange_card_click)
            for c in pool
        ]
        self._update_exchange_actions()
        self._layout_cards(self._exchange_cards, exchange=True)

    def _update_exchange_actions(self):
        self.actions_bar.clear_widgets()
        self.actions_bar.add_widget(Label(
            text=f"Выбрано: {len(self._exchange_selected)} из {self._exchange_count}",
            font_size="14sp", color=(1, 0.8, 0.2, 1)
        ))

        def confirm_and_animate(instance):
            answer = [card.card_name for card in self._exchange_selected]
            self.actions_bar.clear_widgets()

            for card in self._exchange_cards:
                card.is_clickable = False
                if card.is_selected:
                    Animation(opacity=0, duration=0.3).start(card)
                else:
                    Animation(opacity=0, y=card.y - dp(48), duration=0.35, t='in_quad').start(card)

            def submit(dt):
                self.hand.clear_widgets()
                self._submit_answer(answer)

            Clock.schedule_once(submit, 0.4)

        btn = Button(
            text="Подтвердить", font_size="14sp",
            background_normal='', background_color=(0.2, 0.45, 0.25, 1)
        )
        btn.disabled = len(self._exchange_selected) != self._exchange_count
        btn.bind(on_release=confirm_and_animate)
        self.actions_bar.add_widget(btn)

    def _on_exchange_card_click(self, card_name, card_widget=None):
        if card_widget is None:
            return

        if card_widget in self._exchange_selected:
            self._exchange_selected.remove(card_widget)
            card_widget.set_selected(False)
        else:
            if len(self._exchange_selected) >= self._exchange_count:
                return
            self._exchange_selected.append(card_widget)
            card_widget.set_selected(True)

        play_sound("click")
        self._update_exchange_actions()

    def _on_card_click(self, card_name, card_widget=None):
        self.actions_bar.clear_widgets()
        self.hand.clear_widgets()
        self._submit_answer(card_name)

    def _on_action(self, action, button):
        play_sound("click")
        grid = button.parent
        grid.disabled = True
        Animation(opacity=0.65, duration=0.05).start(button)

        def dispatch(dt):
            if grid.parent is not self.actions_bar:
                return

            if action in ("steal", "assassinate", "coup"):
                p = self.game.players[self.game.current]
                if action == "steal":
                    targets = [op for op in self.game.players if op.alive and op.id != p.id and op.coins > 0]
                else:
                    targets = [op for op in self.game.players if op.alive and op.id != p.id]

                if not targets:
                    button.opacity = 1
                    grid.disabled = False
                    return

                content = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(8))
                popup = Popup(
                    title="Выберите цель",
                    content=content,
                    size_hint=(0.9, None),
                    height=min(dp(400), dp(100) + dp(48) * (len(targets) + 1)),
                    auto_dismiss=False,
                )
                self._current_popup = popup

                def choose_target(instance, target):
                    popup.dismiss()
                    self._current_popup = None
                    self._choose_target(action, target)

                def cancel(instance):
                    popup.dismiss()
                    self._current_popup = None
                    button.opacity = 1
                    grid.disabled = False

                for t in targets:
                    b = Button(text=f"{t.name} · {t.coins} мон.", font_size="15sp")
                    b.bind(on_release=lambda instance, target=t: choose_target(instance, target))
                    content.add_widget(b)

                back = Button(text="Отмена", font_size="15sp")
                back.bind(on_release=cancel)
                content.add_widget(back)
                popup.open()
                return

            self.actions_bar.clear_widgets()
            if self.is_network and not self.is_host:
                self._send_action(action)
            else:
                self.engine.submit((action, None))
                if self.is_network and self.is_host:
                    self.network_game.broadcast_state()
                Clock.schedule_once(lambda dt: self._tick(), 0.2)

        Clock.schedule_once(dispatch, 0.08)

    def _choose_target(self, action, target):
        self.actions_bar.clear_widgets()
        if self.is_network and not self.is_host:
            self._send_action(action, target)
        else:
            self.engine.submit((action, target))
            if self.is_network and self.is_host:
                self.network_game.broadcast_state()
            Clock.schedule_once(lambda dt: self._tick(), 0.2)


class CoupApp(App):
    def build(self):
        Window.bind(on_keyboard=self._on_key_down)
        sm = ScreenManager()
        for s, n in [
            (MenuScreen, "menu"),
            (NetworkMenuScreen, "network_menu"),
            (HostScreen, "host"),
            (ClientScreen, "client"),
            (StatsScreen, "stats"),
            (RulesScreen, "rules"),
            (SetupScreen, "setup"),
            (GameScreen, "game"),
        ]:
            sm.add_widget(s(name=n))
        return sm

    def _on_key_down(self, window, key, scancode, codepoint, modifier):
        if key == 27:  # Android Back Button / Escape
            sm = self.root
            if sm.current in ("setup", "stats", "rules", "network_menu"):
                sm.current = "menu"
                return True
            elif sm.current in ("host", "client"):
                screen = sm.get_screen(sm.current)
                if hasattr(screen, "_cancel"):
                    screen._cancel()
                sm.current = "network_menu"
                return True
            elif sm.current == "game":
                sm.current = "menu"
                return True
        return False


if __name__ == "__main__":
    CoupApp().run()
