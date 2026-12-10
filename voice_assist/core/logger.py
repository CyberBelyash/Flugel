# core/logger.py
import logging
import logging.handlers
import multiprocessing as mp
import os
import sys
from typing import Any


class FlugelLogger:
    _configured = False
    _log_queue: Any = None
    _queue_listener = None

    def __init__(self, name: str):
        self.logger = logging.getLogger(name)

    @classmethod
    def configure(cls):
        if cls._configured:
            return
        root = logging.getLogger("flugel")
        root.setLevel(logging.DEBUG)
        root.propagate = False

        os.makedirs("logs", exist_ok=True)
        fmt = logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(processName)-10s | %(name)s | %(message)s"
        )

        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(fmt)

        file_handler = logging.handlers.RotatingFileHandler(
            "logs/flugel.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)

        # Очередь для сбора логов из дочерних процессов (spawn)
        cls._log_queue = mp.Queue(-1)
        queue_handler = logging.handlers.QueueHandler(cls._log_queue)
        root.addHandler(queue_handler)

        cls._queue_listener = logging.handlers.QueueListener(
            cls._log_queue, console, file_handler, respect_handler_level=True
        )
        cls._queue_listener.start()
        cls._configured = True

    @classmethod
    def configure_worker(cls, log_queue):
        root = logging.getLogger("flugel")
        root.setLevel(logging.DEBUG)
        root.propagate = False
        root.handlers.clear()
        root.addHandler(logging.handlers.QueueHandler(log_queue))

    @classmethod
    def get_queue(cls):
        return cls._log_queue

    @classmethod
    def close(cls):
        if cls._queue_listener:
            try:
                cls._queue_listener.stop()
            except Exception:
                pass
            cls._queue_listener = None
        cls._configured = False

    # методы info/error/... остаются как есть
    def info(self, msg, *a, **k):    self.logger.info(msg, *a, **k)
    def error(self, msg, *a, **k):   self.logger.error(msg, *a, **k)
    def warning(self, msg, *a, **k): self.logger.warning(msg, *a, **k)
    def debug(self, msg, *a, **k):   self.logger.debug(msg, *a, **k)
    def exception(self, msg, *a, **k): self.logger.exception(msg, *a, **k)


def get_logger(name: str) -> FlugelLogger:
    return FlugelLogger(f"flugel.{name}")