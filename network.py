import socket
import threading
import json

class NetworkHost:
    def __init__(self, port=5555):
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(('0.0.0.0', port))
        self.sock.listen(5)
        self.clients = []
        self.client_names = []  # буфер имён
        self.running = True
        self.on_action = None
        self.on_answer = None
        self.on_hello = None
        self.thread = threading.Thread(target=self._accept_loop, daemon=True)
        self.thread.start()

    @staticmethod
    def get_local_ip():
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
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
        while self.running:
            try:
                data = conn.recv(4096)
                if not data: break
                message = json.loads(data.decode('utf-8'))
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
        conn.close()
        if conn in self.clients: self.clients.remove(conn)

    def broadcast(self, message):
        data = json.dumps(message, ensure_ascii=False).encode('utf-8')
        for conn in self.clients[:]:
            try: conn.sendall(data)
            except OSError: self.clients.remove(conn)

    def stop(self):
        self.running = False
        for conn in self.clients: conn.close()
        self.sock.close()


class NetworkClient:
    def __init__(self, host_ip='127.0.0.1', port=5555, on_state=None, on_event=None):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((host_ip, port))
        self.running = True
        self.on_state = on_state
        self.on_event = on_event
        self.thread = threading.Thread(target=self._recv_loop, daemon=True)
        self.thread.start()

    def _recv_loop(self):
        while self.running:
            try:
                data = self.sock.recv(4096)
                if not data: break
                message = json.loads(data.decode('utf-8'))
                if message.get("type") == "state" and self.on_state:
                    self.on_state(message["data"])
                elif self.on_event:
                    self.on_event(message)
            except (OSError, json.JSONDecodeError):
                break
        self.sock.close()

    def send(self, message):
        try: self.sock.sendall(json.dumps(message, ensure_ascii=False).encode('utf-8'))
        except OSError: pass

    def stop(self):
        self.running = False
        self.sock.close()


class NetworkGame:
    def __init__(self, host_or_client, is_host=True):
        self.net = host_or_client
        self.is_host = is_host
        self.game = None

    def broadcast_state(self):
        if not self.is_host or not self.game: return
        from engine_v2 import game_to_dict
        self.net.broadcast({"type": "state", "data": game_to_dict(self.game)})