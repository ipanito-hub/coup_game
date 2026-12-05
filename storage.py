# storage.py — профили, автосохранение, статистика. Без Kivy.
import json
import os
from pathlib import Path
import sys

def get_save_dir() -> Path:
    # На Android домашней директории нет — пишем во внутреннее хранилище приложения
    if "ANDROID_ARGUMENT" in sys.modules or "android" in sys.platform.lower():
        from kivy.app import App
        app = App.get_running_app()
        if app and app.user_data_dir:
            path = Path(app.user_data_dir)
        else:
            path = Path(".")
    else:
        path = Path.home() / ".coup_game"
    
    path.mkdir(parents=True, exist_ok=True)
    return path

SAVE_DIR = get_save_dir()

class Storage:
    def __init__(self, base_dir=None):
        self.base = Path(base_dir) if base_dir else DEFAULT_DIR
        self.base.mkdir(parents=True, exist_ok=True)
        self.profiles_path = self.base / "profiles.json"
        self.save_path = self.base / "savegame.json"
        self.profiles = self._load_profiles()

    # ---------- профили ----------
    def _load_profiles(self):
        if not self.profiles_path.exists():
            return {}
        try:
            with open(self.profiles_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}

    def _save_profiles(self):
        tmp = self.profiles_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.profiles, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.profiles_path)   # атомарная замена

    def list_profiles(self):
        return sorted(self.profiles.keys())

    def create_profile(self, name):
        if name in self.profiles:
            return False
        self.profiles[name] = {
            "games": 0,
            "wins": 0,
            "losses": 0,
            "by_mode": {"hotseat": 0, "bots": 0, "online": 0},
        }
        self._save_profiles()
        return True

    def delete_profile(self, name):
        if name in self.profiles:
            del self.profiles[name]
            self._save_profiles()
            return True
        return False

    # ---------- статистика ----------
    def record_result(self, name, won, mode):
        """mode: 'hotseat' | 'bots' | 'online'"""
        if name not in self.profiles:
            self.create_profile(name)
        p = self.profiles[name]
        p["games"] += 1
        if won:
            p["wins"] += 1
        else:
            p["losses"] += 1
        if mode in p["by_mode"]:
            p["by_mode"][mode] += 1
        self._save_profiles()

    def get_stats(self, name):
        return self.profiles.get(name)

    # ---------- сохранение партии ----------
    def save_game(self, state):
        print(f"[Storage] Попытка сохранения в {self.save_path}")
        tmp = self.save_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.save_path)
        print("[Storage] Сохранено успешно!")

    def load_game(self):
        if not self.save_path.exists():
            return None
        try:
            with open(self.save_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None

    def has_save(self):
        return self.save_path.exists()

    def clear_save(self):
        if self.save_path.exists():
            self.save_path.unlink()
