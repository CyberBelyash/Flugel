import json
import os
import time
from pathlib import Path
from .logger import get_logger

class WhitelistStore:
    def __init__(self, path, cache=None):
        self.path = Path(path)
        self.cache = cache
        self.log = get_logger("whitelist")
        self._rules = {}
        self._mtime = 0
        self.reload(force=True)

    def reload(self, force=False):
        if not self.path.exists(): return
        mtime = os.path.getmtime(self.path)
        if not force and mtime == self._mtime: return
        
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
                apps = data.get("applications", [])
                self._rules = {app["name"]: app for app in apps if "name" in app}
                self._mtime = mtime
                self.log.info(f"Белый список обновлен. Приложений: {len(self._rules)}")
                if self.cache: self.cache.set("wl_version", time.time(), ttl=0) # Инвалидация
        except Exception as e:
            self.log.error(f"Ошибка чтения white-list: {e}")

    def check(self, name=None, path=None):
        self.reload() # Проверяем, не изменился ли файл
        
        if self.cache:
            cache_key = f"wl:{name}:{path}"
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached

        result = (False, None)
        name_lower = name.lower() if name else ""
        path_norm = os.path.normpath(path).lower() if path else ""

        for rule_name, rule in self._rules.items():
            if not rule.get("enabled", True):
                continue
                
            exes = [e.lower() for e in rule.get("executables", [])]
            paths = [os.path.normpath(p).lower() for p in rule.get("paths", [])]

            if (name_lower and name_lower in exes) or (path_norm and path_norm in paths):
                result = (True, rule_name)
                break

        if self.cache:
            self.cache.set(cache_key, result)
            
        return result