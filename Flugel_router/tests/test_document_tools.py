import asyncio
import json
from types import SimpleNamespace

from pypdf import PdfReader

from Flugel_files_internet.document_tools import DocumentService, page_margins
from Flugel_router.tools import LOCAL_TOOLS, local_tool_schemas
from Flugel_router.service import (
    DOCUMENT_CONFIRMATION_MARKER, TOOL_ENDPOINTS, _document_confirmation_allowed, _route_llm_with_tools,
)
import Flugel_router.tools as router_tools


def test_document_tools_available_to_both_providers():
    names = {"document_crud", "document_formula", "document_table", "schedule_report"}
    assert names <= set(LOCAL_TOOLS)
    assert names <= {s["function"]["name"] for s in local_tool_schemas()}
    assert all(TOOL_ENDPOINTS[name] == ("files", "POST", f"/document/{name}") for name in names)


def test_formula_and_table_fragments(tmp_path):
    service = DocumentService(tmp_path)
    formula = service.execute("document_formula", {"latex": r"\frac{a}{b}", "display": True})
    assert formula["success"]
    assert formula["data"]["markdown"].startswith("$$")
    table = service.execute("document_table", {
        "headers": ["A", "B"], "rows": [["x|y", "$x^2$"]], "alignment": ["left", "right"],
    })
    assert table["success"]
    assert r"x\|y" in table["data"]["markdown"]
    assert not service.execute("document_table", {"headers": ["A"], "rows": [["1", "2"]]})["success"]
    assert not service.execute("document_formula", {"latex": r"\input{secret}"})["success"]


def test_pdf_and_docx_crud(tmp_path):
    service = DocumentService(tmp_path)
    markdown = "# Report\n\nFormula $E=mc^2$.\n\n| A | B |\n|---|---:|\n| 1 | 2 |\n"
    for extension in ("pdf", "docx"):
        path = f"reports/test.{extension}"
        create = service.execute("document_crud", {"operation": "create", "path": path, "markdown": markdown})
        assert create["success"], create
        assert (tmp_path / path).stat().st_size > 1000
        assert (tmp_path / (path + ".md")).read_text(encoding="utf-8") == markdown
        if extension == "pdf":
            assert len(PdfReader(tmp_path / path).pages) >= 1
        assert not service.execute("document_crud", {"operation": "create", "path": path, "markdown": markdown})["success"]
        read = service.execute("document_crud", {"operation": "read", "path": path})
        assert read["data"]["markdown"] == markdown
        update = service.execute("document_crud", {"operation": "update", "path": path,
                                                   "find": "Report", "replace": "Updated"})
        assert update["success"], update
        assert "Updated" in (tmp_path / (path + ".md")).read_text(encoding="utf-8")
        deletion = service.execute("document_crud", {"operation": "delete", "path": path})
        assert deletion["requires_confirmation"] and (tmp_path / path).exists()
        confirmed = service.execute("document_crud", {"operation": "confirm", "path": path,
                                                       "confirmation_token": deletion["confirmation_token"]})
        assert confirmed["success"]
        assert not (tmp_path / path).exists()
        assert not (tmp_path / (path + ".md")).exists()


def test_rejects_unsafe_paths_and_markdown(tmp_path):
    service = DocumentService(tmp_path)
    assert not service.execute("document_crud", {"operation": "create", "path": "../bad.pdf",
                                                 "markdown": "text"})["success"]
    assert not service.execute("document_crud", {"operation": "create", "path": "bad.pdf",
                                                 "markdown": r"$\input{secret}$"})["success"]
    assert page_margins() == {"left": 30, "right": 15, "top": 16, "bottom": 16}


def test_lab_report(tmp_path):
    service = DocumentService(tmp_path)
    result = service.execute("schedule_report", {"path": "schedule.pdf", "tasks": [4, 3, 2, 1],
                                                 "processors": 2, "iterations": 3, "generations": 2})
    assert result["success"], result
    assert (tmp_path / "schedule.pdf").is_file()


def test_document_confirmation_requires_next_user_approval():
    pending = {"role": "assistant", "content": "Подтвердите удаление." + DOCUMENT_CONFIRMATION_MARKER
               + json.dumps({"path": "a.pdf", "confirmation_token": "abc"})}
    assert _document_confirmation_allowed([pending, {"role": "user", "content": "Да"}], "abc")
    assert not _document_confirmation_allowed([pending, {"role": "user", "content": "Нет"}], "abc")
    assert not _document_confirmation_allowed([pending, {"role": "user", "content": "Да"}], "wrong")


def test_model_tool_calls_reach_document_service(monkeypatch):
    class Response:
        status_code = 200

        def __init__(self, value):
            self.value = value

        def json(self):
            return self.value

    class Client:
        def __init__(self):
            self.calls = []
            self.round = 0

        async def get(self, url):
            if url.endswith("/tools") and "files" in url:
                return Response({"tools": [
                    {"type": "function", "function": {"name": "document_crud"}}
                ]})
            return Response({"tools": []})

        async def post(self, url, json, **kwargs):
            if url.endswith("/completion"):
                self.round += 1
                if self.round == 1:
                    return Response({"message": {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "1", "type": "function", "function": {"name": "document_crud",
                         "arguments": '{"operation":"create","path":"test.pdf","markdown":"Hello"}'}}
                    ]}})
                return Response({"message": {"role": "assistant", "content": "Готово"}})
            if url.endswith("/workspace/usage"):
                return Response({"used_count": 1})
            self.calls.append((url, json))
            return Response({"success": True, "operation": "create", "data": {"path": "test.pdf"}})

    async def local_service(service, method, endpoint, payload=None):
        assert endpoint == "/document/document_crud"
        return {"success": True, "operation": "create", "data": {"path": "test.pdf"}}

    monkeypatch.setattr(router_tools, "_call_tool_service", local_service)
    defaults = {"FLUGEL_LOGS_CACHE_URL": "http://cache", "FLUGEL_FILES_INTERNET_URL": "http://files",
                "FLUGEL_EXECUTOR_URL": "http://executor"}
    for local in (True, False):
        client = Client()
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(http_client=client)))
        response = asyncio.run(_route_llm_with_tools(
            {"messages": [{"role": "user", "content": "Создай PDF"}], "is_local_model": local},
            request, defaults))
        result = json.loads(response.body)["result"]
        assert result["tool_outputs"][0]["output"]["success"]
        if not local:
            assert client.calls[0][0] == "http://files/document/document_crud"
