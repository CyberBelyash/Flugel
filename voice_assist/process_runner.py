# process_runner.py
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

from core.logger import FlugelLogger, get_logger

logger = logging.getLogger(__name__)

@dataclass
class TaskResult:
    task_id: str
    status: str  # "ok" | "error"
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

def _worker_entry(task_id: str, module_name: str, qualname: str,
                  args: tuple, kwargs: dict, result_queue: mp.Queue, log_queue: mp.Queue):
    FlugelLogger.configure_worker(log_queue)
    log = get_logger(f"worker.{task_id}")
    started = time.time()

    try:
        log.info(f"Старт задачи: {qualname}")
        fn = _resolve_callable(module_name, qualname)
        value = fn(*args, **kwargs)

        log.info(f"Задача {task_id} успешно завершена за {time.time() - started:.2f}с")
        result_queue.put(TaskResult(task_id=task_id, status="ok", value=value,
                                    started_at=started, finished_at=time.time()))
    except Exception as e:
        log.error(f"Задача {task_id} упала: {e}")
        result_queue.put(TaskResult(task_id=task_id, status="error", error=f"{type(e).__name__}: {e}",
                                    traceback=tb_module.format_exc(), started_at=started, finished_at=time.time()))


class ProcessHandle:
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

    def generate_task_id(self) -> str:
        return uuid.uuid4().hex[:8]

    def get_result(self, task_id: str, timeout: float | None = None) -> Any:
        return self._get_handle(task_id).result(timeout=timeout)

    def forget(self, task_id: str) -> None:
        with self._lock:
            if self._handles.pop(task_id, None) is not None:
                self._active_count -= 1

    def _get_handle(self, task_id: str) -> ProcessHandle:
        with self._lock:
            handle = self._handles.get(task_id)
        if not handle:
            raise KeyError(f"Task with id '{task_id}' not found in manager.")
        return handle


builtins.DEFAULT_MANAGER = TaskManager()

DEFAULT_MANAGER = builtins.DEFAULT_MANAGER


def isolated_process(fn: Callable) -> Callable:
    module_name = fn.__module__
    qualname = fn.__qualname__

    @wraps(fn)
    def wrapper(*args, **kwargs) -> tuple[TaskManager, str]:
        ctx = mp.get_context("spawn")
        queue = ctx.Queue()

        log_queue = FlugelLogger.get_queue()
        if log_queue is None:
            log_queue = ctx.Queue()

        task_id = DEFAULT_MANAGER.generate_task_id()

        proc = ctx.Process(
            target=_worker_entry,
            args=(task_id, module_name, qualname, args, kwargs, queue, log_queue),
            name=f"worker-{qualname}-{task_id}",
            daemon=True,
        )

        handle = ProcessHandle(task_id, proc, queue)
        with DEFAULT_MANAGER._lock:
            DEFAULT_MANAGER._handles[task_id] = handle
            DEFAULT_MANAGER._active_count += 1

        proc.start()
        return DEFAULT_MANAGER, task_id

    wrapper.direct = fn
    wrapper.__wrapped__ = fn
    return wrapper