import threading
import time
import json
from pathlib import Path

class TTLCache:
    def __init__(self, name="default", max_size=1000, default_ttl=3600, persist_path=None):
        self.name = name
        self.max_size = max_size
        self.default_ttl = default_ttl
        self.persist_path = Path(persist_path) if persist_path else None
        self._data = {} # {key: (value, expires_at)}
        self._lock = threading.RLock()
        self._load()

    def get(self, key, default=None):
        with self._lock:
            entry = self._data.get(key)
            if not entry:
                return default
            value, expires_at = entry
            if expires_at and time.time() > expires_at:
                del self._data[key]
                return default
            return value

    def set(self, key, value, ttl=None):
        with self._lock:
            ttl = ttl if ttl is not None else self.default_ttl
            expires_at = time.time() + ttl if ttl else None
            if len(self._data) >= self.max_size:
                # Простое вытеснение первого попавшегося (для LRU нужен OrderedDict)
                self._data.pop(next(iter(self._data)), None)
            self._data[key] = (value, expires_at)

    def save(self):
        if not self.persist_path: return
        with self._lock:
            # Сохраняем только не истекшие записи
            now = time.time()
            dump = {k: v for k, v in self._data.items() if not v[1] or v[1] > now}
            self.persist_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.persist_path, "w", encoding="utf-8") as f:
                json.dump(dump, f, ensure_ascii=False)

    def _load(self):
        if not self.persist_path or not self.persist_path.exists(): return
        try:
            with open(self.persist_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                now = time.time()
                for k, v in data.items():
                    if not v[1] or v[1] > now:
                        self._data[k] = tuple(v)
        except Exception:
            pass