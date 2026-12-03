"""
Инфраструктура для запуска функций в отдельных процессах с использованием TaskManager.
"""
import builtins
import importlib
import logging
import multiprocessing as mp
import threading
import time
import traceback as tb_module
import uuid
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, Callable


logger = logging.getLogger(__name__)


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


@dataclass
class TaskOutcome:
    """Результат выполнения задачи для batch-операций."""
    task_id: str
    success: bool
    value: Any = None
    error: Exception | None = None


# ---------------------------------------------------------------------------
# Вспомогательные функции для дочернего процесса
# ---------------------------------------------------------------------------

def _resolve_callable(module_name: str, qualname: str) -> Callable:
    module = importlib.import_module(module_name)
    obj = module
    for part in qualname.split("."):
        obj = getattr(obj, part)
    return getattr(obj, "__wrapped__", obj)


def _worker_entry(task_id: str, module_name: str, qualname: str,
                  args: tuple, kwargs: dict, result_queue: mp.Queue):
    """Точка входа дочернего процесса."""
    started = time.time()
    try:
        fn = _resolve_callable(module_name, qualname)
        value = fn(*args, **kwargs)
        result_queue.put(TaskResult(
            task_id=task_id,
            status="ok",
            value=value,
            started_at=started,
            finished_at=time.time(),
        ))
    except Exception as e:
        result_queue.put(TaskResult(
            task_id=task_id,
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
# TaskManager
# ---------------------------------------------------------------------------

class TaskManager:
    """
    Менеджер для регистрации задач, выдачи task_id и доступа к результатам.
    Поддерживает использование как контекстный менеджер для автоматической
    очистки ресурсов.
    """

    def __init__(self, max_workers: int | None = None):
        self._handles: dict[str, ProcessHandle] = {}
        self._lock = threading.Lock()
        self._max_workers = max_workers
        self._active_count = 0
        self._logger = logging.getLogger(f"{__name__}.TaskManager")

    # -- контекстный менеджер ----------------------------------------------

    def __enter__(self) -> "TaskManager":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        self.shutdown()
        return False

    # -- генерация ID ------------------------------------------------------

    def generate_task_id(self) -> str:
        """Генерирует уникальный task_id."""
        return uuid.uuid4().hex[:8]

    # -- регистрация задач -------------------------------------------------

    def submit(self, proc: mp.Process, queue: mp.Queue) -> str:
        """
        Регистрирует задачу в менеджере.
        ВАЖНО: процесс НЕ запускается — это должен сделать вызывающий код
        после получения task_id. Это позволяет избежать race condition
        между регистрацией и запуском.

        Возвращает task_id.
        """
        with self._lock:
            if self._max_workers is not None and self._active_count >= self._max_workers:
                raise RuntimeError(
                    f"Max workers limit reached ({self._max_workers})"
                )
            task_id = self.generate_task_id()
            handle = ProcessHandle(task_id, proc, queue)
            self._handles[task_id] = handle
            self._active_count += 1

        self._logger.info("Task %s registered", task_id)
        return task_id

    # -- получение результатов ---------------------------------------------

    def get_result(self, task_id: str, timeout: float | None = None) -> Any:
        """Блокирующий метод получения результата по task_id."""
        handle = self._get_handle(task_id)
        return handle.result(timeout=timeout)

    def get_results(
        self,
        task_ids: list[str],
        timeout: float | None = None,
    ) -> dict[str, TaskOutcome]:
        """
        Параллельное получение результатов по списку task_id.
        Ошибки в одной задаче НЕ блокируют получение остальных.
        Каждая задача оборачивается в TaskOutcome.
        """
        results: dict[str, TaskOutcome] = {}
        results_lock = threading.Lock()

        def fetch(tid: str) -> None:
            try:
                value = self.get_result(tid, timeout=timeout)
                outcome = TaskOutcome(task_id=tid, success=True, value=value)
            except Exception as e:
                outcome = TaskOutcome(task_id=tid, success=False, error=e)
            with results_lock:
                results[tid] = outcome

        threads = [threading.Thread(target=fetch, args=(tid,)) for tid in task_ids]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        return results

    # -- статус ------------------------------------------------------------

    def is_task_done(self, task_id: str) -> bool:
        """Проверяет, завершилась ли конкретная задача."""
        return self._get_handle(task_id).done()

    def is_done(self, task_ids: list[str]) -> bool:
        """Проверяет, завершились ли ВСЕ задачи из списка."""
        return all(self.is_task_done(tid) for tid in task_ids)

    # -- отмена и очистка --------------------------------------------------

    def cancel(self, task_id: str) -> bool:
        """Отменяет (принудительно завершает) задачу."""
        handle = self._get_handle(task_id)
        cancelled = handle.cancel()
        if cancelled:
            self._logger.info("Task %s cancelled", task_id)
        return cancelled

    def forget(self, task_id: str) -> None:
        """Удаляет задачу из менеджера (освобождает память)."""
        with self._lock:
            if self._handles.pop(task_id, None) is not None:
                self._active_count -= 1
        self._logger.debug("Task %s forgotten", task_id)

    def cleanup(self) -> int:
        """Удаляет все завершённые задачи. Возвращает количество удалённых."""
        with self._lock:
            completed = [
                tid for tid, h in self._handles.items() if h.done()
            ]
            for tid in completed:
                del self._handles[tid]
                self._active_count -= 1
        if completed:
            self._logger.info("Cleaned up %d completed tasks", len(completed))
        return len(completed)

    def shutdown(self, timeout: float | None = 5.0) -> None:
        """Отменяет все активные задачи и очищает менеджер."""
        with self._lock:
            task_ids = list(self._handles.keys())

        for tid in task_ids:
            try:
                self.cancel(tid)
            except KeyError:
                pass

        for tid in task_ids:
            try:
                self.forget(tid)
            except KeyError:
                pass

        self._logger.info("TaskManager shut down")

    # -- информация --------------------------------------------------------

    @property
    def active_count(self) -> int:
        """Количество зарегистрированных задач."""
        with self._lock:
            return self._active_count

    @property
    def task_ids(self) -> list[str]:
        """Список всех зарегистрированных task_id."""
        with self._lock:
            return list(self._handles.keys())

    # -- внутренние методы -------------------------------------------------

    def _get_handle(self, task_id: str) -> ProcessHandle:
        with self._lock:
            handle = self._handles.get(task_id)
        if not handle:
            raise KeyError(f"Task with id '{task_id}' not found in manager.")
        return handle


# ---------------------------------------------------------------------------
# Глобальный экземпляр менеджера
# ---------------------------------------------------------------------------

builtins.DEFAULT_MANAGER = TaskManager()


# ---------------------------------------------------------------------------
# Декоратор
# ---------------------------------------------------------------------------

def isolated_process(fn: Callable) -> Callable:
    """
    Декоратор. При вызове fn(*args, **kwargs):
      - запускает fn в отдельном процессе (spawn)
      - регистрирует задачу в DEFAULT_MANAGER
      - возвращает кортеж (manager, task_id)
    """
    module_name = fn.__module__
    qualname = fn.__qualname__

    @wraps(fn)
    def wrapper(*args, **kwargs) -> tuple[TaskManager, str]:
        ctx = mp.get_context("spawn")
        queue = ctx.Queue()

        # 1. Сначала менеджер генерирует task_id и резервирует слот.
        #    Это нужно сделать ДО создания процесса, чтобы task_id был известен.
        #    Но сам процесс мы создаём с правильным task_id сразу.
        #    Используем временный процесс для получения task_id через submit...
        #    Нет, лучше: генерируем ID через менеджер, создаём процесс,
        #    регистрируем handle, и только потом запускаем.

        # Генерируем ID через менеджер (публичный метод)
        task_id = DEFAULT_MANAGER.generate_task_id()

        proc = ctx.Process(
            target=_worker_entry,
            args=(task_id, module_name, qualname, args, kwargs, queue),
            name=f"worker-{qualname}-{task_id}",
            daemon=True,
        )

        # 2. Создаём handle и регистрируем в менеджере ДО запуска процесса.
        #    Это устраняет race condition: задача уже известна менеджеру,
        #    даже если процесс ещё не стартовал.
        handle = ProcessHandle(task_id, proc, queue)
        with DEFAULT_MANAGER._lock:
            if (DEFAULT_MANAGER._max_workers is not None
                    and DEFAULT_MANAGER._active_count >= DEFAULT_MANAGER._max_workers):
                raise RuntimeError(
                    f"Max workers limit reached ({DEFAULT_MANAGER._max_workers})"
                )
            DEFAULT_MANAGER._handles[task_id] = handle
            DEFAULT_MANAGER._active_count += 1

        logger.info("Task %s registered for %s", task_id, qualname)

        # 3. Только теперь запускаем процесс.
        proc.start()
        logger.info("Task %s started", task_id)

        return DEFAULT_MANAGER, task_id

    wrapper.direct = fn
    wrapper.__wrapped__ = fn
    return wrapper