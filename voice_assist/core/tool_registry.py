# core/tool_registry.py

from __future__ import annotations

import inspect
import logging
from typing import Any, Awaitable, Callable, Dict, List, Protocol, Union

from core.schemas import OperationResult

log = logging.getLogger("tool_registry")




class ToolProtocol(Protocol):
    def execute(self, params: Dict[str, Any]) -> Union[
        OperationResult, Awaitable[OperationResult]
    ]: ...


class ToolRegistry:

    def __init__(self):
        # name -> {"instance": ToolProtocol, "schema": dict}
        self.tools: Dict[str, Dict[str, Any]] = {}



    def register(self, name: str, instance: ToolProtocol,
                 schema: Dict[str, Any]) -> None:
        if name in self.tools:
            raise ValueError(f"tool '{name}' already registered")
        if "name" not in schema:
            schema = {"name": name, **schema}
        self.tools[name] = {"instance": instance, "schema": schema}
        log.info("tool registered: %s", name)


    def get_llm_schemas(self) -> List[Dict[str, Any]]:
        return [t["schema"] for t in self.tools.values()]

    def has(self, name: str) -> bool:
        return name in self.tools

    async def execute_async(self, name: str,
                            params: Dict[str, Any]) -> OperationResult:

        if name not in self.tools:
            return OperationResult(
                success=False, operation=name,
                error=f"tool '{name}' not found",
            )

        instance = self.tools[name]["instance"]
        try:
            result = instance.execute(params)
            if inspect.isawaitable(result):
                result = await result
            if not isinstance(result, OperationResult):
                return OperationResult(
                    success=False, operation=name,
                    error=f"tool returned {type(result).__name__}, "
                          f"expected OperationResult",
                )
            return result
        except Exception as e:
            log.exception("tool '%s' raised", name)
            return OperationResult(
                success=False, operation=name,
                error=f"{type(e).__name__}: {e}",
            )

    def execute_sync(self, name: str,
                     params: Dict[str, Any]) -> OperationResult:

        import asyncio
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.execute_async(name, params))
        raise RuntimeError(
            "execute_sync called inside a running event loop; "
            "use execute_async instead"
        )