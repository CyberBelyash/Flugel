import logging
import logging.handlers
import os
import queue
import sys
from pathlib import Path

class JarvisLogger:
    _configured = False
    _queue_listener = None

    def __init__(self, name: str):
        self.logger = logging.getLogger(name)
        if not JarvisLogger._configured:
            self._setup_root()
            
    @classmethod
    def _setup_root(cls):
        root = logging.getLogger("jarvis")
        root.setLevel(logging.DEBUG)
        root.propagate = False

        os.makedirs("logs", exist_ok=True)
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(processName)-10s | %(name)s | %(message)s"
        )

        # 1. Консоль
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(formatter)
        
        # 2. Файл с ротацией
        file_handler = logging.handlers.RotatingFileHandler(
            "logs/jarvis.log", maxBytes=5*1024*1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)

        # 3. Очередь для мультипроцессорности (сбор логов из spawn)
        log_queue = queue.Queue(-1)
        queue_handler = logging.handlers.QueueHandler(log_queue)
        queue_handler.setLevel(logging.DEBUG)
        root.addHandler(queue_handler)

        JarvisLogger._queue_listener = logging.handlers.QueueListener(
            log_queue, console, file_handler, respect_handler_level=True
        )
        JarvisLogger._queue_listener.start()
        JarvisLogger._configured = True

    def info(self, msg, *args, **kwargs): self.logger.info(msg, *args, **kwargs)
    def error(self, msg, *args, **kwargs): self.logger.error(msg, *args, **kwargs)
    def warning(self, msg, *args, **kwargs): self.logger.warning(msg, *args, **kwargs)
    def debug(self, msg, *args, **kwargs): self.logger.debug(msg, *args, **kwargs)
    def exception(self, msg, *args, **kwargs): self.logger.exception(msg, *args, **kwargs)

    @classmethod
    def close(cls):
        if cls._queue_listener:
            cls._queue_listener.stop()
            cls._configured = False

def get_logger(name: str) -> JarvisLogger:
    return JarvisLogger(f"jarvis.{name}")