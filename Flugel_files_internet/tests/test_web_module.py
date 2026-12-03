# tests/test_web_module.py
import sys
import types
from unittest.mock import patch
import pytest
from modules.web.module import WebModule, WebModuleConfig
from modules.web.providers import DDGSProvider

def _install_fake_ddgs(monkeypatch, results=None):
    """Подменяет ddgs.DDGS фейковым классом, возвращающим заданные результаты."""
    fake = types.ModuleType("ddgs")
    class FakeDDGS:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def text(self, query, max_results=5):
            yield from (results or [])
    fake.DDGS = FakeDDGS
    monkeypatch.setitem(sys.modules, "ddgs", fake)

async def test_search_returns_normalized_results(monkeypatch):
    _install_fake_ddgs(monkeypatch, [
        {"title": "Test Page", "href": "https://example.com/page", "body": "A snippet"},
    ])
    module = WebModule(WebModuleConfig(search_provider="ddgs", max_results=5))
    results = await module.search("test query")
    assert len(results) == 1
    assert results[0].title == "Test Page"
    assert results[0].url == "https://example.com/page"