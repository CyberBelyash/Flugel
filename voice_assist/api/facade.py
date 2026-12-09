# api/facade.py

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict
from typing import Any, Dict

from core.schemas import OperationResult, RoutingDecision
from core.tool_registry import ToolRegistry
from core.pattern_router import PatternRouter

log = logging.getLogger("api.facade")


class FlugelAPI:

    def __init__(
        self,
        registry: ToolRegistry,
        router: PatternRouter,
        whitelist,
        *,
        stt_backend: str = "vosk",
        tts_backend: str = "silero",
    ):
        self.registry = registry
        self.router = router
        self.whitelist = whitelist
        self.stt_backend = stt_backend
        self.tts_backend = tts_backend


    async def transcribe(self, audio_path: str) -> Dict[str, Any]:

        if self.stt_backend == "vosk":
            from api.stt import stt_vosk
            manager, task_id = await asyncio.to_thread(stt_vosk, audio_path)
        elif self.stt_backend == "whisper":
            from api.stt import stt_whisper_api
            manager, task_id = await asyncio.to_thread(stt_whisper_api, audio_path)
        else:
            raise ValueError(f"unknown stt backend: {self.stt_backend}")

        try:
            resp = await asyncio.to_thread(
                manager.get_result, task_id, timeout=60.0
            )
        finally:
            manager.forget(task_id)

        return asdict(resp)


    def route(self, text: str) -> RoutingDecision:
        return self.router.route(text)


    async def run_tool(self, name: str,
                       params: Dict[str, Any]) -> Dict[str, Any]:
        if not self.registry.has(name):
            return OperationResult(
                success=False, operation=name,
                error=f"tool '{name}' not found",
            ).model_dump()

        if name == "app_launch":
            return await self._run_app_launch(params)

        if name == "web_search":
            result = await self.registry.execute_async(name, params)
            return result.model_dump()

        # file_crud, memory — sync, уводим в поток
        result = await asyncio.to_thread(
            self.registry.execute_sync, name, params
        )
        return result.model_dump()

    async def _run_app_launch(self, params: Dict[str, Any]) -> Dict[str, Any]:
        app_id = params.get("app_id", "")
        ok, rule_name = self.whitelist.check(name=app_id)
        if not ok:
            return OperationResult(
                success=False, operation="app_launch",
                error=f"'{app_id}' not in whitelist",
            ).model_dump()

        entry = self._get_whitelist_entry(app_id)
        if entry is None:
            return OperationResult(
                success=False, operation="app_launch",
                error=f"whitelist entry for '{app_id}' has no path",
            ).model_dump()

        from api.app_launcher import launch_app_isolated
        try:
            resp = await asyncio.to_thread(
                launch_app_isolated, entry["path"], entry.get("args", [])
            )
            return OperationResult(
                success=bool(resp.get("ok")),
                operation="app_launch",
                data=resp,
                error=resp.get("error"),
            ).model_dump()
        except Exception as e:
            log.exception("app_launch failed")
            return OperationResult(
                success=False, operation="app_launch", error=str(e),
            ).model_dump()

    def _get_whitelist_entry(self, app_id: str):
        if hasattr(self.whitelist, "get_entry"):
            try:
                return self.whitelist.get_entry(app_id)
            except Exception:
                return None
        if hasattr(self.whitelist, "get"):
            return self.whitelist.get(app_id)
        return None


    async def llm_reply(
        self,
        system: str,
        user: str,
        use_cache: bool = True,
        model: str | None = None,
    ) -> Dict[str, Any]:
        from api.llm import llm_message

        kwargs: Dict[str, Any] = {"use_cache": use_cache}
        if model:
            kwargs["model"] = model

        manager, task_id = await asyncio.to_thread(
            llm_message, system, user, **kwargs
        )

        try:
            resp = await asyncio.to_thread(
                manager.get_result, task_id, timeout=90.0
            )
        finally:
            manager.forget(task_id)

        return asdict(resp)

    async def synthesize(self, text: str) -> Dict[str, Any]:
        #from api.tts import tts_silero
      #  manager, task_id = await asyncio.to_thread(tts_silero, text)
       # try:
          #  resp = await asyncio.to_thread(
           #     manager.get_result, task_id, timeout=60.0
          #  )
        #finally:
         #   manager.forget(task_id)
       # return asdict(resp)
        return {"audio_path": None}

    def get_tool_schemas(self) -> list[dict]:
        return self.registry.get_llm_schemas()