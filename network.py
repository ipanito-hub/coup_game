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
        self.clients = []
        self.client_names = []
        self.running = True
        self.on_action = None
        self.on_answer = None
        self.on_hello = None
        self.thread = threading.Thread(target=self._accept_loop, daemon=True)
        self.thread.start()

    @staticmethod
    def get_local_ip():
        # 1. Попытка через подключение к внешнему роутеру (даже без интернета)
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

        # 2. Попытка через публичный DNS (если есть интернет)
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

        # 3. Fallback через имя хоста
        try:
            ip = socket.gethostbyname(socket.gethostname())
            if not ip.startswith("127."):
                return ip
        except Exception:
            pass

        return "127.0.0.1"

    def _accept_loop(self):
        while self.running:
            try:
                conn, addr = self.sock.accept()
                self.clients.append(conn)
                threading.Thread(target=self._client_loop, args=(conn,), daemon=True).start()
            except OSError:
                break

    def _client_loop(self, conn):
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
                    message = json.loads(line)
                    t = message.get("type")
                    if t == "hello":
                        self.client_names.append(message.get("name", "Клиент"))
                        if self.on_hello:
                            self.on_hello(message.get("name"))
                    elif t == "action" and self.on_action:
                        self.on_action(message["action"], message.get("target"))
                    elif t == "answer" and self.on_answer:
                        self.on_answer(message["answer"])
            except (OSError, json.JSONDecodeError):
                break
        try:
            conn.close()
        except OSError:
            pass
        if conn in self.clients:
            self.clients.remove(conn)
        if self.on_disconnect:
            self.on_disconnect()

    def broadcast(self, message):
        payload = (json.dumps(message, ensure_ascii=False) + '\n').encode('utf-8')
        for conn in self.clients[:]:
            try:
                conn.sendall(payload)
            except OSError:
                if conn in self.clients:
                    self.clients.remove(conn)

    def stop(self):
        self.running = False
        for conn in self.clients:
            try:
                conn.close()
            except OSError:
                pass
        self.clients.clear()
        try:
            self.sock.close()
        except OSError:
            pass


class NetworkClient:
    def __init__(self, host_ip='127.0.0.1', port=DEFAULT_PORT, on_state=None, on_event=None, on_disconnect=None):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((host_ip, port))
        self.running = True
        self.on_state = on_state
        self.on_event = on_event
        self.on_disconnect = on_disconnect
        self.thread = threading.Thread(target=self._recv_loop, daemon=True)
        self.thread.start()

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
                    if message.get("type") == "state" and self.on_state:
                        self.on_state(message["data"])
                    elif self.on_event:
                        self.on_event(message)
            except (OSError, json.JSONDecodeError):
                break
        
        was_running = self.running
        self.stop()
        if was_running and self.on_disconnect:
            self.on_disconnect()
        self.stop()

    def send(self, message):
        try:
            payload = (json.dumps(message, ensure_ascii=False) + '\n').encode('utf-8')
            self.sock.sendall(payload)
        except OSError:
            pass

    def stop(self):
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass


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
