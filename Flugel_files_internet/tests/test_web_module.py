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


def test_fetch_page_text_uses_requests_and_extracts_plain_text(monkeypatch):
    class FakeResponse:
        encoding = "utf-8"
        is_redirect = False
        is_permanent_redirect = False
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            assert chunk_size == 64 * 1024
            yield b"<html><body><nav>Navigation</nav><main><h1>Page title</h1><p>Useful page text.</p></main></body></html>"

        def close(self):
            pass

    class FakeSession:
        trust_env = True

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url, **kwargs):
            assert url == "https://example.com/article"
            assert kwargs["allow_redirects"] is False
            assert kwargs["stream"] is True
            return FakeResponse()

    monkeypatch.setattr("modules.web.module.requests.Session", FakeSession)
    monkeypatch.setattr(
        WebModule,
        "_validate_public_url",
        staticmethod(lambda url: None),
    )
    web = WebModule(WebModuleConfig(search_provider="ddgs"))

    result = web.fetch_page_text("https://example.com/article")

    assert result.error is None
    assert result.content
    assert "Useful page text." in result.content
    assert "Navigation" not in result.content


def test_fetch_page_text_rejects_private_address(monkeypatch):
    monkeypatch.setattr(
        "modules.web.module.socket.getaddrinfo",
        lambda *args, **kwargs: [
            (None, None, None, None, ("127.0.0.1", 0)),
        ],
    )
    web = WebModule(WebModuleConfig(search_provider="ddgs"))

    result = web.fetch_page_text("http://localhost/private")

    assert result.content is None
    assert result.error == "Private and local network addresses are not allowed"