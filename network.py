import socket
import threading
import json

DEFAULT_PORT = 37555


class NetworkHost:
    def __init__(self, port=DEFAULT_PORT):
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(('0.0.0.0', port))
        self.sock.listen(5)
        self.clients = []  # Список словарей: [{"conn": conn, "name": name, "id": id}]
        self.bots_count = 0
        self.running = True

        self.on_lobby_change = None
        self.on_action = None
        self.on_answer = None
        self.on_disconnect = None

        self.thread = threading.Thread(target=self._accept_loop, daemon=True)
        self.thread.start()

    @staticmethod
    def get_local_ip():
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            s.connect(("192.168.255.255", 1))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith("127."):
                return ip
        except Exception:
            pass

        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith("127."):
                return ip
        except Exception:
            pass

        return "127.0.0.1"

    def _accept_loop(self):
        while self.running:
            try:
                conn, addr = self.sock.accept()
                client_item = {"conn": conn, "addr": addr, "name": "Игрок", "id": None}
                self.clients.append(client_item)
                threading.Thread(target=self._client_loop, args=(client_item,), daemon=True).start()
            except OSError:
                break

    def _client_loop(self, client_item):
        conn = client_item["conn"]
        buffer = ""
        while self.running:
            try:
                data = conn.recv(4096)
                if not data:
                    break
                buffer += data.decode('utf-8')
                while '\n' in buffer:
                    line, buffer = buffer.split('\n', 1)
                    line = line.strip()
                    if not line:
                        continue
                    msg = json.loads(line)
                    t = msg.get("type")

                    if t == "hello":
                        client_item["name"] = msg.get("name", "Клиент")
                        if self.on_lobby_change:
                            self.on_lobby_change()
                    elif t == "action" and self.on_action:
                        self.on_action(msg["action"], msg.get("target"))
                    elif t == "answer" and self.on_answer:
                        self.on_answer(msg["answer"])
            except (OSError, json.JSONDecodeError):
                break

        try:
            conn.close()
        except OSError:
            pass

        if client_item in self.clients:
            self.clients.remove(client_item)

        if self.on_lobby_change:
            self.on_lobby_change()
        if self.on_disconnect:
            self.on_disconnect()

    def broadcast(self, message):
        payload = (json.dumps(message, ensure_ascii=False) + '\n').encode('utf-8')
        for item in self.clients[:]:
            try:
                item["conn"].sendall(payload)
            except OSError:
                if item in self.clients:
                    self.clients.remove(item)

    def broadcast_lobby(self, host_name):
        players_list = [{"name": host_name, "is_bot": False, "is_host": True}]
        for c in self.clients:
            players_list.append({"name": c["name"], "is_bot": False, "is_host": False})
        for b in range(self.bots_count):
            players_list.append({"name": f"Бот {b+1}", "is_bot": True, "is_host": False})

        self.broadcast({"type": "lobby_update", "players": players_list})

    def stop(self):
        self.running = False
        for item in self.clients:
            try:
                item["conn"].close()
            except OSError:
                pass
        self.clients.clear()
        try:
            self.sock.close()
        except OSError:
            pass


class NetworkClient:
    def __init__(self, host_ip='127.0.0.1', port=DEFAULT_PORT, on_state=None, on_event=None,
                 on_disconnect=None, on_connect_error=None, on_lobby=None):
        self.host_ip = host_ip
        self.port = port
        self.sock = None
        self.running = False
        self.my_player_id = None

        self.on_state = on_state
        self.on_event = on_event
        self.on_disconnect = on_disconnect
        self.on_connect_error = on_connect_error
        self.on_lobby = on_lobby

        threading.Thread(target=self._connect_thread, daemon=True).start()

    def _connect_thread(self):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(4.0)
            self.sock.connect((self.host_ip, self.port))
            self.sock.settimeout(None)
            self.running = True
            threading.Thread(target=self._recv_loop, daemon=True).start()
        except Exception as e:
            if self.sock:
                try:
                    self.sock.close()
                except OSError:
                    pass
            if self.on_connect_error:
                self.on_connect_error(str(e))

    def _recv_loop(self):
        buffer = ""
        while self.running:
            try:
                data = self.sock.recv(4096)
                if not data:
                    break
                buffer += data.decode('utf-8')
                while '\n' in buffer:
                    line, buffer = buffer.split('\n', 1)
                    line = line.strip()
                    if not line:
                        continue
                    message = json.loads(line)
                    t = message.get("type")

                    if t == "lobby_update" and self.on_lobby:
                        self.on_lobby(message.get("players", []))
                    elif t == "start_game":
                        self.my_player_id = message.get("your_id")
                        if self.on_event:
                            self.on_event(message)
                    elif t == "state" and self.on_state:
                        self.on_state(message["data"])
                    elif self.on_event:
                        self.on_event(message)
            except (OSError, json.JSONDecodeError):
                break

        was_running = self.running
        self.stop()
        if was_running and self.on_disconnect:
            self.on_disconnect()

    def send(self, message):
        if not self.running or not self.sock:
            return
        try:
            payload = (json.dumps(message, ensure_ascii=False) + '\n').encode('utf-8')
            self.sock.sendall(payload)
        except OSError:
            self.stop()

    def stop(self):
        self.running = False
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


class NetworkGame:
    def __init__(self, host_or_client, is_host=True):
        self.net = host_or_client
        self.is_host = is_host
        self.game = None

    def broadcast_state(self):
        if not self.is_host or not self.game:
            return
        from engine_v2 import game_to_dict
        state = game_to_dict(self.game)
        self.net.broadcast({"type": "state", "data": state})
