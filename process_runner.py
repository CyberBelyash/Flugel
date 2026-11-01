"""
Инфраструктура для запуска функций в отдельных процессах.

Декоратор @isolated_process превращает обычную функцию в такую,
что при вызове она выполняется в дочернем процессе,
а в родителе возвращается ProcessHandle (аналог Future).

Важно: функции, которые декорируются, должны жить в отдельном модуле
(не в __main__), потому что spawn pickle-ит их по имени модуля.
"""

import importlib
import multiprocessing as mp
import time
import traceback as tb_module
import uuid
from dataclasses import dataclass
from functools import wraps
from typing import Any, Callable


# ---------------------------------------------------------------------------
# Результат, который воркер шлёт обратно в родителя
# ---------------------------------------------------------------------------

@dataclass
class TaskResult:
    task_id: str
    status: str                 # "ok" | "error"
    value: Any = None
    error: str | None = None
    traceback: str | None = None
    started_at: float = 0.0
    finished_at: float = 0.0

    @property
    def duration(self) -> float:
        return self.finished_at - self.started_at


# ---------------------------------------------------------------------------
# Вспомогательные функции для дочернего процесса
# ---------------------------------------------------------------------------

def _resolve_callable(module_name: str, qualname: str) -> Callable:
    """
    Импортирует модуль и достаёт функцию по имени.
    Если это wrapper от декоратора — разворачивает до оригинала,
    чтобы не запустить процесс из процесса.
    """
    module = importlib.import_module(module_name)
    obj = module
    for part in qualname.split("."):
        obj = getattr(obj, part)
    return getattr(obj, "__wrapped__", obj)


def _worker_entry(module_name: str, qualname: str,
                  args: tuple, kwargs: dict, result_queue: mp.Queue):
    """Точка входа дочернего процесса."""
    started = time.time()
    try:
        fn = _resolve_callable(module_name, qualname)
        value = fn(*args, **kwargs)
        result_queue.put(TaskResult(
            task_id=uuid.uuid4().hex[:8],
            status="ok",
            value=value,
            started_at=started,
            finished_at=time.time(),
        ))
    except Exception as e:
        result_queue.put(TaskResult(
            task_id=uuid.uuid4().hex[:8],
            status="error",
            error=f"{type(e).__name__}: {e}",
            traceback=tb_module.format_exc(),
            started_at=started,
            finished_at=time.time(),
        ))


# ---------------------------------------------------------------------------
# Handle — то, что родитель получает вместо результата
# ---------------------------------------------------------------------------

class ProcessHandle:
    """Аналог Future: можно дождаться результата, отменить, узнать время."""

    def __init__(self, task_id: str, proc: mp.Process, queue: mp.Queue):
        self.task_id = task_id
        self._proc = proc
        self._queue = queue
        self._result: TaskResult | None = None

    def result(self, timeout: float | None = None) -> Any:
        if self._result is None:
            try:
                self._result = self._queue.get(timeout=timeout)
            except mp.queues.Empty:
                self._proc.terminate()
                self._proc.join(timeout=1)
                raise TimeoutError(f"task {self.task_id} timed out")
            self._proc.join(timeout=1)

        if self._result.status == "error":
            raise RuntimeError(
                f"{self._result.error}\n{self._result.traceback}"
            )
        return self._result.value

    def done(self) -> bool:
        return self._result is not None or not self._proc.is_alive()

    def cancel(self) -> bool:
        if self._proc.is_alive():
            self._proc.terminate()
            self._proc.join(timeout=1)
            return True
        return False

    @property
    def duration(self) -> float | None:
        return self._result.duration if self._result else None


# ---------------------------------------------------------------------------
# Декоратор
# ---------------------------------------------------------------------------

def isolated_process(fn: Callable) -> Callable:
    """
    Декоратор. При вызове fn(*args, **kwargs):
      - запускает fn в отдельном процессе (spawn)
      - возвращает ProcessHandle

    Ограничения:
      - fn должна жить в импортируемом модуле (не в __main__)
      - args/kwargs должны быть pickle-able
    """
    module_name = fn.__module__
    qualname = fn.__qualname__

    @wraps(fn)
    def wrapper(*args, **kwargs) -> ProcessHandle:
        ctx = mp.get_context("spawn")
        queue = ctx.Queue()
        task_id = uuid.uuid4().hex[:8]

        proc = ctx.Process(
            target=_worker_entry,
            args=(module_name, qualname, args, kwargs, queue),
            name=f"worker-{qualname}-{task_id}",
            daemon=True,
        )
        proc.start()
        return ProcessHandle(task_id, proc, queue)

    wrapper.direct = fn              # доступ к оригиналу без процесса
    wrapper.__wrapped__ = fn
    return wrapper