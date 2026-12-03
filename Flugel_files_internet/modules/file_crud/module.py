import os
import shutil
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("FileCRUD")


# --- Схемы ---

class OperationResult(BaseModel):
    success: bool
    operation: str
    data: Any = None
    error: Optional[str] = None
    # для деструктивных операций: требует ли подтверждения
    requires_confirmation: bool = False
    confirmation_token: Optional[str] = None


class SandboxConfig(BaseModel):
    allowed_roots: List[Path]
    max_read_bytes: int = 1_000_000          # 1 MB на чтение
    max_write_bytes: int = 1_000_000         # 1 MB на запись
    allowed_extensions_read: Optional[List[str]] = None   # None = все
    allowed_extensions_write: Optional[List[str]] = None


# --- Исключения ---

class SandboxViolation(Exception):
    pass

class OperationError(Exception):
    pass


# --- Модуль ---

class FileCRUD:
    def __init__(self, config: SandboxConfig):
        self.config = config
        # нормализуем корни
        self.roots = [Path(r).resolve() for r in config.allowed_roots]
        # pending-подтверждения для деструктивных операций
        # token -> (operation, params)
        self._pending: Dict[str, Dict[str, Any]] = {}

    # --- Безопасность ---

    def _resolve_safe(self, raw_path: str) -> Path:
        """Разрешает путь и проверяет, что он внутри sandbox."""
        if not raw_path or not isinstance(raw_path, str):
            raise SandboxViolation("Пустой или некорректный путь")

        # запрет явных попыток выйти
        if ".." in Path(raw_path).parts:
            raise SandboxViolation("Путь содержит '..' — запрещено")

        # если путь относительный — считаем его относительным первого корня
        p = Path(raw_path).expanduser()
        if not p.is_absolute():
            p = self.roots[0] / p

        resolved = p.resolve(strict=False)

        # проверка вхождения в один из корней
        for root in self.roots:
            try:
                resolved.relative_to(root)
                return resolved
            except ValueError:
                continue
        raise SandboxViolation(f"Путь вне sandbox: {resolved}")

    def _check_extension(self, path: Path, write: bool = False):
        allowed = self.config.allowed_extensions_write if write else self.config.allowed_extensions_read
        if allowed is None:
            return
        ext = path.suffix.lower()
        if ext not in [e.lower() for e in allowed]:
            raise OperationError(f"Расширение {ext} не разрешено для этой операции")

    # --- Диспетчер ---

    def execute(self, params: Dict[str, Any]) -> OperationResult:
        op = params.get("operation")
        try:
            if op == "list":
                return self._op_list(params)
            elif op == "read":
                return self._op_read(params)
            elif op == "search":
                return self._op_search(params)
            elif op == "info":
                return self._op_info(params)
            elif op == "write":
                return self._op_write(params)
            elif op == "append":
                return self._op_append(params)
            elif op == "mkdir":
                return self._op_mkdir(params)
            elif op == "delete":
                return self._op_delete(params)
            elif op == "move":
                return self._op_move(params)
            elif op == "confirm":
                return self._op_confirm(params)
            else:
                return OperationResult(success=False, operation=str(op), error=f"Неизвестная операция: {op}")
        except SandboxViolation as e:
            logger.warning(f"Sandbox violation: {e}")
            return OperationResult(success=False, operation=str(op), error=f"Доступ запрещён: {e}")
        except OperationError as e:
            return OperationResult(success=False, operation=str(op), error=str(e))
        except Exception as e:
            logger.exception("Unexpected error in FileCRUD")
            return OperationResult(success=False, operation=str(op), error=f"Внутренняя ошибка: {e}")

    # --- Операции чтения ---

    def _op_list(self, params: Dict[str, Any]) -> OperationResult:
        raw = params.get("path", ".")
        path = self._resolve_safe(raw)
        if not path.exists():
            raise OperationError(f"Директория не существует: {path}")
        if not path.is_dir():
            raise OperationError(f"Это не директория: {path}")

        entries = []
        for entry in sorted(path.iterdir()):
            try:
                stat = entry.stat()
                entries.append({
                    "name": entry.name,
                    "type": "dir" if entry.is_dir() else "file",
                    "size": stat.st_size if entry.is_file() else None,
                    "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                })
            except OSError:
                continue

        return OperationResult(success=True, operation="list", data={"path": str(path), "entries": entries})

    def _op_read(self, params: Dict[str, Any]) -> OperationResult:
        raw = params.get("path")
        if not raw:
            raise OperationError("Не указан path")
        path = self._resolve_safe(raw)
        if not path.is_file():
            raise OperationError(f"Файл не найден: {path}")
        self._check_extension(path, write=False)

        size = path.stat().st_size
        if size > self.config.max_read_bytes:
            raise OperationError(f"Файл слишком большой ({size} байт), лимит {self.config.max_read_bytes}")

        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise OperationError("Файл не является текстовым (UTF-8)")

        return OperationResult(success=True, operation="read", data={"path": str(path), "content": text, "size": size})

    def _op_search(self, params: Dict[str, Any]) -> OperationResult:
        raw = params.get("path", ".")
        base = self._resolve_safe(raw)
        if not base.is_dir():
            raise OperationError(f"Не директория: {base}")

        pattern = params.get("pattern")  # glob, например "*.txt"
        contains = params.get("contains")  # подстрока в содержимом
        recursive = params.get("recursive", True)

        results = []
        iterator = base.rglob(pattern) if (recursive and pattern) else \
                   (base.rglob("*") if recursive else (base.glob(pattern) if pattern else base.iterdir()))

        for p in iterator:
            if not p.is_file():
                continue
            # дополнительная проверка sandbox
            try:
                self._resolve_safe(str(p))
            except SandboxViolation:
                continue
            if contains:
                try:
                    if p.stat().st_size > self.config.max_read_bytes:
                        continue
                    text = p.read_text(encoding="utf-8", errors="ignore")
                    if contains.lower() not in text.lower():
                        continue
                except OSError:
                    continue
            results.append(str(p))
            if len(results) >= 200:  # защита от взрыва
                break

        return OperationResult(success=True, operation="search", data={"base": str(base), "matches": results})

    def _op_info(self, params: Dict[str, Any]) -> OperationResult:
        raw = params.get("path")
        if not raw:
            raise OperationError("Не указан path")
        path = self._resolve_safe(raw)
        if not path.exists():
            raise OperationError(f"Не существует: {path}")
        st = path.stat()
        return OperationResult(success=True, operation="info", data={
            "path": str(path),
            "type": "dir" if path.is_dir() else "file",
            "size": st.st_size,
            "created": datetime.fromtimestamp(st.st_ctime).isoformat(),
            "modified": datetime.fromtimestamp(st.st_mtime).isoformat(),
        })

    # --- Операции записи (требуют подтверждения для деструктивных) ---

    def _op_write(self, params: Dict[str, Any]) -> OperationResult:
        raw = params.get("path")
        content = params.get("content", "")
        if not raw:
            raise OperationError("Не указан path")
        path = self._resolve_safe(raw)
        self._check_extension(path, write=True)

        data = content.encode("utf-8")
        if len(data) > self.config.max_write_bytes:
            raise OperationError(f"Слишком много данных: {len(data)} байт")

        if path.exists() and not params.get("overwrite", False):
            raise OperationError(f"Файл существует, нужно overwrite=true: {path}")

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return OperationResult(success=True, operation="write", data={"path": str(path), "bytes": len(data)})

    def _op_append(self, params: Dict[str, Any]) -> OperationResult:
        raw = params.get("path")
        content = params.get("content", "")
        if not raw:
            raise OperationError("Не указан path")
        path = self._resolve_safe(raw)
        self._check_extension(path, write=True)

        data = content.encode("utf-8")
        if path.exists() and path.stat().st_size + len(data) > self.config.max_write_bytes:
            raise OperationError("Превышен лимит размера файла")

        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(content)
        return OperationResult(success=True, operation="append", data={"path": str(path), "bytes": len(data)})

    def _op_mkdir(self, params: Dict[str, Any]) -> OperationResult:
        raw = params.get("path")
        if not raw:
            raise OperationError("Не указан path")
        path = self._resolve_safe(raw)
        path.mkdir(parents=True, exist_ok=True)
        return OperationResult(success=True, operation="mkdir", data={"path": str(path)})

    def _op_delete(self, params: Dict[str, Any]) -> OperationResult:
        raw = params.get("path")
        if not raw:
            raise OperationError("Не указан path")
        path = self._resolve_safe(raw)
        if not path.exists():
            raise OperationError(f"Не существует: {path}")

        # деструктивно — требуем подтверждение
        if not params.get("_confirmed", False):
            token = os.urandom(8).hex()
            self._pending[token] = {"operation": "delete", "path": str(path)}
            return OperationResult(
                success=False,
                operation="delete",
                requires_confirmation=True,
                confirmation_token=token,
                data={"path": str(path), "message": "Требуется подтверждение удаления"}
            )

        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        return OperationResult(success=True, operation="delete", data={"path": str(path)})

    def _op_move(self, params: Dict[str, Any]) -> OperationResult:
        src_raw = params.get("path")
        dst_raw = params.get("destination")
        if not src_raw or not dst_raw:
            raise OperationError("Нужны path и destination")
        src = self._resolve_safe(src_raw)
        dst = self._resolve_safe(dst_raw)
        if not src.exists():
            raise OperationError(f"Источник не существует: {src}")
        if dst.exists() and not params.get("overwrite", False):
            raise OperationError(f"Назначение существует, нужен overwrite=true: {dst}")

        if not params.get("_confirmed", False):
            token = os.urandom(8).hex()
            self._pending[token] = {"operation": "move", "path": str(src), "destination": str(dst)}
            return OperationResult(
                success=False,
                operation="move",
                requires_confirmation=True,
                confirmation_token=token,
                data={"path": str(src), "destination": str(dst), "message": "Требуется подтверждение перемещения"}
            )

        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return OperationResult(success=True, operation="move", data={"path": str(src), "destination": str(dst)})

    def _op_confirm(self, params: Dict[str, Any]) -> OperationResult:
        token = params.get("confirmation_token")
        if not token or token not in self._pending:
            raise OperationError("Неверный или истёкший токен подтверждения")
        pending = self._pending.pop(token)
        pending["_confirmed"] = True
        return self.execute(pending)