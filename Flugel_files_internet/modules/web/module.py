import logging
import asyncio
import ipaddress
import socket
from typing import Optional, Dict, Any, List
from urllib.parse import urljoin, urlparse
from modules.web.providers import SearchProvider, DDGSProvider, BraveProvider, SearchResult
import requests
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
        return await asyncio.to_thread(self.fetch_page_text, url)

    def fetch_page_text(self, url: str) -> WebFetchResult:
        """Fetch public HTTP pages with requests and extract plain text."""
        current_url = url
        try:
            with requests.Session() as session:
                session.trust_env = False
                for _ in range(6):
                    self._validate_public_url(current_url)
                    response = session.get(
                        current_url,
                        timeout=self.config.fetch_timeout,
                        headers={"User-Agent": self.config.user_agent},
                        allow_redirects=False,
                        stream=True,
                    )
                    if response.is_redirect or response.is_permanent_redirect:
                        location = response.headers.get("Location")
                        response.close()
                        if not location:
                            raise ValueError("Redirect response is missing Location")
                        current_url = urljoin(current_url, location)
                        continue

                    with response:
                        response.raise_for_status()
                        body = bytearray()
                        for chunk in response.iter_content(64 * 1024):
                            body.extend(chunk)
                            if len(body) > 5_000_000:
                                raise ValueError("Page exceeds the 5 MB download limit")
                        html = bytes(body).decode(
                            response.encoding or "utf-8",
                            errors="replace",
                        )
                    content = trafilatura.extract(
                        html,
                        url=current_url,
                        output_format="txt",
                        include_comments=False,
                        include_tables=True,
                        favor_precision=True,
                    )
                    if not content or not content.strip():
                        return WebFetchResult(
                            url=current_url,
                            error="Не удалось извлечь текст страницы",
                        )
                    content = content[: self.config.max_content_chars]
                    return WebFetchResult(
                        url=current_url,
                        content=content,
                        content_length=len(content),
                    )
                raise ValueError("Too many redirects")
        except (requests.RequestException, ValueError, OSError) as exc:
            return WebFetchResult(url=current_url, error=str(exc))

    @staticmethod
    def _validate_public_url(url: str) -> None:
        parsed = urlparse(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Only public http/https URLs are allowed")
        try:
            addresses = {
                ipaddress.ip_address(item[4][0])
                for item in socket.getaddrinfo(
                    parsed.hostname,
                    parsed.port,
                    type=socket.SOCK_STREAM,
                )
            }
        except (OSError, ValueError) as exc:
            raise ValueError(f"Could not resolve page host: {parsed.hostname}") from exc
        if not addresses or any(not address.is_global for address in addresses):
            raise ValueError("Private and local network addresses are not allowed")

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