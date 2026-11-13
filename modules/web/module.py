import logging
import asyncio
from typing import Optional, Dict, Any, List
from urllib.parse import urlparse
from modules.web.providers import SearchProvider, DDGSProvider, BraveProvider, SearchResult
import httpx
import trafilatura
from pydantic import BaseModel
import hashlib
from modules.redis_cache.module import RedisCache
from modules.web.providers import JiroProvider

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("WebModule")


# --- Схемы ---

class WebFetchResult(BaseModel):
    url: str
    title: Optional[str] = None
    content: Optional[str] = None
    error: Optional[str] = None
    content_length: int = 0


class WebModuleConfig(BaseModel):
    search_provider: str = "ddgs"          # "ddgs" | "brave"
    brave_api_key: Optional[str] = None
    max_results: int = 5
    fetch_timeout: float = 10.0
    max_content_chars: int = 8000          # лимит для LLM
    user_agent: str = "Mozilla/5.0 (compatible; JarvisAssistant/1.0)"





# --- Модуль ---


class WebModule:
    def __init__(self, config: WebModuleConfig, cache: Optional[RedisCache] = None):
        self.config = config
        self.cache = cache  # <-- Вот эта строчка должна быть здесь
        self.provider = self._build_provider()

    def _build_provider(self) -> SearchProvider:
        if self.config.search_provider == "brave":
            if not self.config.brave_api_key:
                raise ValueError("brave_api_key обязателен для провайдера 'brave'")
            return BraveProvider(self.config.brave_api_key)
        elif self.config.search_provider == "jiro":
            return JiroProvider()  # по умолчанию http://localhost:8000
        return DDGSProvider()

    # --- Публичный API ---

    async def search(self, query: str) -> List[SearchResult]:
        """Поиск в интернете. Возвращает список результатов."""
        if not query.strip():
            return []
        try:
            results = await self.provider.search(query, self.config.max_results)
            logger.info(f"Search '{query}': {len(results)} results")
            return results
        except Exception as e:
            logger.error(f"Search failed: {e}")
            return []

    async def fetch(self, url: str) -> WebFetchResult:
        """Загружает страницу и извлекает основной текст."""
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return WebFetchResult(url=url, error="Разрешены только http/https")

        try:
            async with httpx.AsyncClient(
                timeout=self.config.fetch_timeout,
                follow_redirects=True,
                headers={"User-Agent": self.config.user_agent},
            ) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                html = resp.text
        except Exception as e:
            logger.warning(f"Fetch failed {url}: {e}")
            return WebFetchResult(url=url, error=str(e))

        # извлекаем в отдельном потоке (trafilatura CPU-bound)
        extracted = await asyncio.to_thread(self._extract, html, url)

        if extracted is None or not extracted.strip():
            return WebFetchResult(url=url, error="Не удалось извлечь контент", content_length=0)

        if len(extracted) > self.config.max_content_chars:
            extracted = extracted[: self.config.max_content_chars] + "\n\n[...обрезано]"

        return WebFetchResult(
            url=url,
            content=extracted,
            content_length=len(extracted),
        )

    def _extract(self, html: str, url: str) -> Optional[str]:
        """Синхронное извлечение через Trafilatura."""
        try:
            # markdown удобнее для LLM, чем plain text
            text = trafilatura.extract(
                html,
                url=url,
                output_format="markdown",
                include_comments=False,
                include_tables=True,
                favor_precision=True,   # меньше мусора
            )
            return text
        except Exception as e:
            logger.warning(f"Trafilatura extraction failed: {e}")
            return None


    async def search_and_fetch(self, query: str) -> Dict[str, Any]:
            """
            Комбинированная операция: поиск + загрузка топ-N страниц.
            """
            # 1. Генерируем стабильный ключ для кэша
            query_hash = hashlib.md5(query.encode("utf-8")).hexdigest()
            cache_key = f"search:{query_hash}"

            # 2. Проверяем кэш (если он подключен)
            if self.cache:
                cached_result = await self.cache.get("web", cache_key)
                if cached_result:
                    logger.info(f"Cache HIT for query: {query}")
                    return cached_result

            # 3. Если в кэше нет — делаем реальный поиск
            logger.info(f"Cache MISS for query: {query}. Fetching from web...")
            results = await self.search(query)
            if not results:
                return {"query": query, "results": [], "fetched": []}

            # параллельно тянем топ-3, чтобы не ждать sequentially
            top = results[:3]
            fetch_tasks = [self.fetch(r.url) for r in top]
            fetched = await asyncio.gather(*fetch_tasks, return_exceptions=True)

            fetched_clean = []
            for r, f in zip(top, fetched):
                if isinstance(f, Exception) or f.error:
                    # fallback: сниппет, если страница не открылась
                    fetched_clean.append({
                        "url": r.url,
                        "title": r.title,
                        "content": r.snippet,
                        "source": "snippet",
                    })
                else:
                    fetched_clean.append({
                        "url": f.url,
                        "title": r.title,
                        "content": f.content,
                        "source": "page",
                    })

            final_result = {
                "query": query,
                "results": [r.model_dump() for r in results],
                "fetched": fetched_clean,
            }

            # 4. Сохраняем результат в кэш на 1 час (3600 секунд)
            if self.cache:
                await self.cache.set("web", cache_key, final_result, ttl=3600)

            return final_result