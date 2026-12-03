import builtins
import importlib
import logging
import multiprocessing as mp
import threading
import time
import traceback as tb_module
import uuid
from dataclasses import dataclass
from functools import wraps
from typing import Any, Callable

from core.logger import get_logger


logger = logging.getLogger(__name__)


@dataclass
class TaskResult:
    task_id: str
    status: str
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
    task_id: str
    success: bool
    value: Any = None
    error: Exception | None = None


def _resolve_callable(module_name: str, qualname: str) -> Callable:
    module = importlib.import_module(module_name)
    obj = module
    for part in qualname.split("."):
        obj = getattr(obj, part)
    return getattr(obj, "__wrapped__", obj)


def _worker_entry(
    task_id: str,
    module_name: str,
    qualname: str,
    args: tuple,
    kwargs: dict,
    result_queue: mp.Queue,
) -> None:
    log = get_logger(f"worker.{task_id}")
    started = time.time()
    try:
        log.info("Старт задачи: %s", qualname)
        fn = _resolve_callable(module_name, qualname)
        value = fn(*args, **kwargs)
        log.info(
            "Задача %s успешно завершена за %.2fс",
            task_id,
            time.time() - started,
        )
        result_queue.put(TaskResult(
            task_id=task_id,
            status="ok",
            value=value,
            started_at=started,
            finished_at=time.time(),
        ))
    except Exception as exc:
        log.exception("Задача %s упала", task_id)
        result_queue.put(TaskResult(
            task_id=task_id,
            status="error",
            error=f"{type(exc).__name__}: {exc}",
            traceback=tb_module.format_exc(),
            started_at=started,
            finished_at=time.time(),
        ))


class ProcessHandle:
    def __init__(self, task_id: str, proc: mp.Process, result_queue: mp.Queue):
        self.task_id = task_id
        self._proc = proc
        self._queue = result_queue
        self._result: TaskResult | None = None

    def result(self, timeout: float | None = None) -> Any:
        if self._result is None:
            try:
                self._result = self._queue.get(timeout=timeout)
            except mp.queues.Empty as exc:
                self._proc.terminate()
                self._proc.join(timeout=1)
                raise TimeoutError(f"task {self.task_id} timed out") from exc
            self._proc.join(timeout=1)

        if self._result.status == "error":
            raise RuntimeError(f"{self._result.error}\n{self._result.traceback}")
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


class TaskManager:
    def __init__(self, max_workers: int | None = None):
        self._handles: dict[str, ProcessHandle] = {}
        self._lock = threading.Lock()
        self._max_workers = max_workers
        self._active_count = 0
        self._logger = logging.getLogger(f"{__name__}.TaskManager")

    def __enter__(self) -> "TaskManager":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        self.shutdown()
        return False

    def generate_task_id(self) -> str:
        return uuid.uuid4().hex[:8]

    def get_result(self, task_id: str, timeout: float | None = None) -> Any:
        return self._get_handle(task_id).result(timeout=timeout)

    def get_results(
        self,
        task_ids: list[str],
        timeout: float | None = None,
    ) -> dict[str, TaskOutcome]:
        results: dict[str, TaskOutcome] = {}
        results_lock = threading.Lock()

        def fetch(task_id: str) -> None:
            try:
                outcome = TaskOutcome(
                    task_id=task_id,
                    success=True,
                    value=self.get_result(task_id, timeout=timeout),
                )
            except Exception as exc:
                outcome = TaskOutcome(task_id=task_id, success=False, error=exc)
            with results_lock:
                results[task_id] = outcome

        threads = [threading.Thread(target=fetch, args=(task_id,)) for task_id in task_ids]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return results

    def is_task_done(self, task_id: str) -> bool:
        return self._get_handle(task_id).done()

    def is_done(self, task_ids: list[str]) -> bool:
        return all(self.is_task_done(task_id) for task_id in task_ids)

    def cancel(self, task_id: str) -> bool:
        cancelled = self._get_handle(task_id).cancel()
        if cancelled:
            self._logger.info("Task %s cancelled", task_id)
        return cancelled

    def forget(self, task_id: str) -> None:
        with self._lock:
            if self._handles.pop(task_id, None) is not None:
                self._active_count -= 1

    def cleanup(self) -> int:
        with self._lock:
            completed = [
                task_id for task_id, handle in self._handles.items()
                if handle.done()
            ]
            for task_id in completed:
                del self._handles[task_id]
                self._active_count -= 1
        if completed:
            self._logger.info("Cleaned up %d completed tasks", len(completed))
        return len(completed)

    def shutdown(self, timeout: float | None = 5.0) -> None:
        with self._lock:
            task_ids = list(self._handles)
        for task_id in task_ids:
            try:
                self.cancel(task_id)
            except KeyError:
                pass
        for task_id in task_ids:
            self.forget(task_id)
        self._logger.info("TaskManager shut down")

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._active_count

    @property
    def task_ids(self) -> list[str]:
        with self._lock:
            return list(self._handles)

    def _get_handle(self, task_id: str) -> ProcessHandle:
        with self._lock:
            handle = self._handles.get(task_id)
        if handle is None:
            raise KeyError(f"Task with id '{task_id}' not found in manager.")
        return handle


builtins.DEFAULT_MANAGER = TaskManager()


def isolated_process(fn: Callable) -> Callable:
    module_name = fn.__module__
    qualname = fn.__qualname__

    @wraps(fn)
    def wrapper(*args, **kwargs) -> tuple[TaskManager, str]:
        ctx = mp.get_context("spawn")
        result_queue = ctx.Queue()
        task_id = DEFAULT_MANAGER.generate_task_id()
        process = ctx.Process(
            target=_worker_entry,
            args=(task_id, module_name, qualname, args, kwargs, result_queue),
            name=f"worker-{qualname}-{task_id}",
            daemon=True,
        )

        handle = ProcessHandle(task_id, process, result_queue)
        with DEFAULT_MANAGER._lock:
            if (
                DEFAULT_MANAGER._max_workers is not None
                and DEFAULT_MANAGER._active_count >= DEFAULT_MANAGER._max_workers
            ):
                raise RuntimeError(
                    f"Max workers limit reached ({DEFAULT_MANAGER._max_workers})"
                )
            DEFAULT_MANAGER._handles[task_id] = handle
            DEFAULT_MANAGER._active_count += 1

        logger.info("Task %s registered for %s", task_id, qualname)
        try:
            process.start()
        except Exception:
            DEFAULT_MANAGER.forget(task_id)
            result_queue.close()
            raise
        logger.info("Task %s started", task_id)
        return DEFAULT_MANAGER, task_id

    wrapper.direct = fn
    wrapper.__wrapped__ = fn
    return wrapper