# modules/web/providers.py
import asyncio
import httpx
from typing import List
from pydantic import BaseModel


class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str


class SearchProvider:
    async def search(self, query: str, max_results: int) -> List[SearchResult]:
        raise NotImplementedError


class DDGSProvider(SearchProvider):
    async def search(self, query: str, max_results: int) -> List[SearchResult]:
        from ddgs import DDGS

        def _sync():
            with DDGS() as ddgs:
                raw = list(ddgs.text(query, max_results=max_results))
            return [
                SearchResult(
                    title=r.get("title", ""),
                    url=r.get("href", ""),
                    snippet=r.get("body", ""),
                )
                for r in raw
            ]

        return await asyncio.to_thread(_sync)


class BraveProvider(SearchProvider):
    def __init__(self, api_key: str):
        self.api_key = api_key

    async def search(self, query: str, max_results: int) -> List[SearchResult]:
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": self.api_key,
        }
        params = {"q": query, "count": max_results}
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.search.brave.com/res/v1/web/search",
                headers=headers,
                params=params,
            )
            resp.raise_for_status()
            data = resp.json()

        results = []
        for item in data.get("web", {}).get("results", [])[:max_results]:
            results.append(SearchResult(
                title=item.get("title", ""),
                url=item.get("url", ""),
                snippet=item.get("description", ""),
            ))
        return results


class JiroProvider(SearchProvider):
    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url

    async def search(self, query: str, max_results: int) -> List[SearchResult]:
        # Jiro принимает POST-запросы на /search
        payload = {
            "q": query,
            "num": max_results,
            # Можно указать конкретный движок, например "google",
            # или оставить пустым, чтобы Jiro сам выбрал лучшие.
            # "engine": "google"
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                resp = await client.post(f"{self.base_url}/search", json=payload)
                resp.raise_for_status()
                data = resp.json()
            except Exception as e:
                logger.error(f"Jiro search failed: {e}")
                return []

        # Парсим ответ Jiro (структура может немного отличаться от ddgs,
        # но обычно это список органических результатов)
        results = []
        # Предполагаем, что Jiro возвращает {"organic_results": [...]}
        # Если структура другая, посмотрите ответ через print(data) и поправьте ключи.
        for item in data.get("organic_results", [])[:max_results]:
            results.append(SearchResult(
                title=item.get("title", ""),
                url=item.get("link", ""),  # или "url"
                snippet=item.get("snippet", ""),
            ))
        return results