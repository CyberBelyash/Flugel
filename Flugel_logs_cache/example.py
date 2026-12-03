from tempfile import TemporaryDirectory
from pathlib import Path

from core.cache import TTLCache
from core.logger import JarvisLogger, get_logger


def main() -> None:
    with TemporaryDirectory() as temporary_directory:
        cache_path = Path(temporary_directory) / "cache.json"
        cache = TTLCache(name="example", persist_path=cache_path)
        cache.set("greeting", "Привет из кэша", ttl=60)
        cache.save()

        restored_cache = TTLCache(name="example", persist_path=cache_path)
        print(restored_cache.get("greeting"))

        logger = get_logger("example")
        try:
            logger.info("Пример записи в журнал")
        finally:
            JarvisLogger.close()


if __name__ == "__main__":
    main()