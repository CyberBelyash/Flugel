# core/whitelist.py
import json
import os
import threading
import time
from pathlib import Path

from core.logger import get_logger

class WhitelistStore:
    def __init__(self, path, cache=None):
        self.path = Path(path)
        self.cache = cache
        self.log = get_logger("whitelist")
        self._rules: dict = {}
        self._mtime: float = 0.0
        self._reload_lock = threading.Lock()
        self.reload(force=True)


    def reload(self, force: bool = False) -> None:
        if not self.path.exists():
            return
        with self._reload_lock:
            mtime = os.path.getmtime(self.path)
            if not force and mtime == self._mtime:
                return
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                apps = data.get("applications", [])
                new_rules = {
                    app["name"]: app for app in apps if "name" in app
                }
                self._rules = new_rules
                self._mtime = mtime
                self.log.info(
                    "whitelist reloaded: %d apps", len(new_rules)
                )
                if self.cache:
                    # invalidate по префиксу, а не фейковый ключ
                    if hasattr(self.cache, "invalidate"):
                        self.cache.invalidate("wl:")
                    else:
                        # fallback для старого TTLCache
                        self.cache.set("wl_version", time.time(), ttl=0)
            except Exception as e:
                self.log.error("whitelist load failed: %s", e)


    def check(self, name: str | None = None,
              path: str | None = None) -> tuple[bool, str | None]:
        self.reload()

        if self.cache:
            cache_key = f"wl:{name}:{path}"
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached

        result: tuple[bool, str | None] = (False, None)
        name_lower = name.lower() if name else ""
        path_norm = os.path.normpath(path).lower() if path else ""

        for rule_name, rule in self._rules.items():
            if not rule.get("enabled", True):
                continue
            exes = [e.lower() for e in rule.get("executables", [])]
            paths = [os.path.normpath(p).lower()
                     for p in rule.get("paths", [])]

            if (name_lower and name_lower in exes) or \
               (path_norm and path_norm in paths):
                result = (True, rule_name)
                break

        if self.cache:
            ttl = None if result[0] else 300
            self.cache.set(cache_key, result, ttl=ttl)

        return result


    def get_entry(self, app_id: str) -> dict | None:
        self.reload()

        rule = self._rules.get(app_id)
        if rule and rule.get("enabled", True):
            return self._normalize_entry(app_id, rule)

        app_lower = app_id.lower()
        for rule_name, rule in self._rules.items():
            if not rule.get("enabled", True):
                continue
            exes = [e.lower() for e in rule.get("executables", [])]
            if app_lower in exes:
                return self._normalize_entry(rule_name, rule)

        return None

    @staticmethod
    def _normalize_entry(rule_name: str, rule: dict) -> dict:
        path = rule.get("path")
        if not path:
            paths = rule.get("paths", [])
            path = paths[0] if paths else None

        return {
            "name": rule_name,
            "path": path,
            "args": list(rule.get("args", [])),
            "requires_confirm": bool(rule.get("requires_confirm", False)),
        }