# modules/redis_cache/module.py
import json
import logging
from typing import Any, Optional
import redis.asyncio as redis
from pydantic import BaseModel

logger = logging.getLogger("RedisCache")

class RedisConfig(BaseModel):
    url: str = "redis://localhost:6379/0"
    default_ttl: int = 3600  # 1 час по умолчанию
    enabled: bool = True

class RedisCache:
    def __init__(self, config: RedisConfig):
        self.config = config
        self.client: Optional[redis.Redis] = None

    async def connect(self):
        if not self.config.enabled:
            return
        try:
            self.client = redis.from_url(self.config.url, decode_responses=True)
            await self.client.ping()
            logger.info("Connected to Redis")
        except Exception as e:
            logger.warning(f"Redis unavailable, running without cache: {e}")
            self.client = None

    async def close(self):
        if self.client:
            await self.client.aclose()

    def _key(self, namespace: str, key: str) -> str:
        return f"jarvis:{namespace}:{key}"

    async def get(self, namespace: str, key: str) -> Optional[Any]:
        if not self.client:
            return None
        try:
            val = await self.client.get(self._key(namespace, key))
            return json.loads(val) if val else None
        except Exception as e:
            logger.error(f"Redis get error: {e}")
            return None

    async def set(self, namespace: str, key: str, value: Any, ttl: Optional[int] = None) -> bool:
        if not self.client:
            return False
        try:
            ttl = ttl or self.config.default_ttl
            await self.client.setex(
                self._key(namespace, key),
                ttl,
                json.dumps(value, ensure_ascii=False)
            )
            return True
        except Exception as e:
            logger.error(f"Redis set error: {e}")
            return False

    async def delete(self, namespace: str, key: str) -> bool:
        if not self.client:
            return False
        try:
            await self.client.delete(self._key(namespace, key))
            return True
        except Exception as e:
            return False