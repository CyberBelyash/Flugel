import json
import os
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
        try:
            mtime = self.path.stat().st_mtime_ns
        except OSError as e:
            self._rules = {}
            self._mtime = 0
            self.log.error(f"Не удалось прочитать white-list: {e}")
            return

        if not force and mtime == self._mtime:
            return

        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not isinstance(data.get("applications"), list):
                raise ValueError("Некорректный формат apps.json")

            self._rules = {
                app["name"]: app
                for app in data["applications"]
                if isinstance(app, dict) and isinstance(app.get("name"), str)
            }
            self.log.info(f"Белый список обновлен. Приложений: {len(self._rules)}")
        except Exception as e:
            self._rules = {}
            self.log.error(f"Ошибка чтения white-list: {e}")
        finally:
            self._mtime = mtime

    def check(self, name=None, path=None, application=None):
        self.reload()

        name_lower = name.strip().casefold() if isinstance(name, str) else ""
        path_norm = (
            os.path.normpath(path).casefold()
            if isinstance(path, str) and path
            else ""
        )
        application_lower = (
            application.strip().casefold()
            if isinstance(application, str)
            else ""
        )

        if self.cache:
            cache_key = f"wl:{self._mtime}:{application_lower}:{name_lower}:{path_norm}"
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached

        result = (False, None)
        for rule_name, rule in self._rules.items():
            if application_lower and rule_name.casefold() != application_lower:
                continue
            if rule.get("enabled", True) is not True:
                continue

            exes = [
                executable.casefold()
                for executable in rule.get("executables", [])
                if isinstance(executable, str)
            ]
            paths = [
                os.path.normpath(allowed_path).casefold()
                for allowed_path in rule.get("paths", [])
                if isinstance(allowed_path, str)
            ]

            if (name_lower and name_lower in exes) or (path_norm and path_norm in paths):
                result = (True, rule_name)
                break

        if not result[0] and name_lower and path_norm:
            try:
                candidate = Path(path).resolve(strict=True)
                if (
                    candidate.is_file()
                    and candidate.suffix.casefold() == ".exe"
                    and candidate.name.casefold() == name_lower
                ):
                    for path_entry in os.environ.get("PATH", "").split(os.pathsep):
                        path_entry = path_entry.strip().strip('"')
                        if not path_entry:
                            continue
                        try:
                            path_directory = Path(path_entry).expanduser().resolve(strict=True)
                        except OSError:
                            continue
                        if path_directory.is_dir() and candidate.parent == path_directory:
                            result = (True, application or candidate.stem)
                            break
            except (OSError, RuntimeError):
                pass

        if self.cache:
            self.cache.set(cache_key, result)
            
        return result