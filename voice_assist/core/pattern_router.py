# core/pattern_router.py
"""
Принципы:
1. Правило матчит, только если действие реально существует.
2. launch_app матчит только то, что есть в whitelist.
3. llm_fallback — опциональный, синхронный; если нужен async — см.
   route_async() и передавайте fallback туда.
4. При нескольких совпадениях — сортировка по (priority, confidence, name).
   Детерминированно, без dict-порядка.
5. Пороговая проверка опасных действий — в оркестраторе (см. orchestrator.py),
   здесь только маркируем confidence.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel, Field

log = logging.getLogger("pattern_router")
class RoutingDecision(BaseModel):
    action: str = Field(..., description="Имя инструмента или 'llm'/'unknown'")
    params: Dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(..., ge=0.0, le=1.0)
    source: str = Field(..., description="'pattern' | 'llm_fallback' | 'none'")

class PatternRule:

    def __init__(
        self,
        name: str,
        regex: str,
        action: str,
        param_extractor: Callable[[re.Match], Optional[Dict[str, Any]]],
        priority: int = 0,
        confidence: float = 0.95,
    ):
        self.name = name
        self.regex = re.compile(regex, re.IGNORECASE)
        self.action = action
        self.param_extractor = param_extractor
        self.priority = priority
        self.confidence = confidence

    def match(self, text: str) -> Optional[RoutingDecision]:
        m = self.regex.search(text)
        if not m:
            return None
        params = self.param_extractor(m)
        if params is None:
            return None
        return RoutingDecision(
            action=self.action,
            params=params,
            confidence=self.confidence,
            source="pattern",
        )


def _extract_path(m: re.Match) -> Dict[str, Any]:
    return {"path": m.group(1).strip().strip("'\"")}


def _extract_query(m: re.Match) -> Dict[str, Any]:
    return {"query": m.group(1).strip().strip("'\"")}


class PatternRouter:
    def __init__(
        self,
        whitelist=None,
        llm_fallback: Optional[Callable[[str], RoutingDecision]] = None,
    ):
        self.whitelist = whitelist
        self.llm_fallback = llm_fallback
        self.rules: List[PatternRule] = []
        self._register_default_rules()


    def add_rule(self, rule: PatternRule) -> None:
        self.rules.append(rule)
        self.rules.sort(
            key=lambda r: (-r.priority, -r.confidence, r.name)
        )

    def _register_default_rules(self) -> None:


        #прочитай файл /покажи содержимое
        self.add_rule(PatternRule(
            name="read_file",
            regex=r"(?:прочитай|прочти|покажи|read|cat)\s+(?:содержимое\s+)?"
                  r"(?:файл[а]?\s+)?(.+)$",
            action="file_crud",
            param_extractor=lambda m: {
                "operation": "read", "path": _extract_path(m)["path"]
            },
            priority=10,
        ))

        #открой файл именно файл, не приложение
        self.add_rule(PatternRule(
            name="open_file",
            regex=r"открой\s+(?:файл\s+)?(.+)$",
            action="file_crud",
            param_extractor=lambda m: {
                "operation": "read", "path": _extract_path(m)["path"]
            },
            priority=10,
        ))

        # удали файл
        self.add_rule(PatternRule(
            name="delete_file",
            regex=r"(?:удали|сотри|delete|remove)\s+(?:файл\s+)?(.+)$",
            action="file_crud",
            param_extractor=lambda m: {
                "operation": "delete", "path": _extract_path(m)["path"]
            },
            priority=10,
            confidence=0.9,          # чуть ниже опасная операция
        ))

        self.add_rule(PatternRule(
            name="list_files",
            regex=r"(?:покажи|список|list)\s+(?:файлы?|папк[уи]|директорию)"
                  r"(?:\s+в\s+(.+))?$",
            action="file_crud",
            param_extractor=lambda m: {
                "operation": "list",
                "path": (m.group(1) or ".").strip().strip("'\""),
            },
            priority=8,
        ))

        self.add_rule(PatternRule(
            name="web_search",
            regex=r"(?:найди|поищи|search|google|look\s+up)\s+"
                  r"(?:в\s+интернете\s+|в\s+сети\s+)?(.+)$",
            action="web_search",
            param_extractor=_extract_query,
            priority=5,
        ))


       #матч только если x в whitelist
        self.add_rule(PatternRule(
            name="launch_app",
            regex=r"(?:запусти|launch|start|run)\s+(?:приложение\s+)?(.+)$",
            action="app_launch",
            param_extractor=self._extract_app,
            priority=8,              # выше web, ниже file
        ))

        self.add_rule(PatternRule(
            name="memory_add",
            regex=r"(?:запомни|remember)\s+(.+)$",
            action="memory",
            param_extractor=lambda m: {
                "operation": "add", "text": m.group(1).strip(),
            },
            priority=6,
        ))

        self.add_rule(PatternRule(
            name="memory_search",
            regex=r"(?:что\s+ты\s+помнишь\s+про|вспомни|recall)\s+(.+)$",
            action="memory",
            param_extractor=lambda m: {
                "operation": "search", "query": m.group(1).strip(),
            },
            priority=6,
        ))


    def _extract_app(self, m: re.Match) -> Optional[Dict[str, Any]]:
        name = m.group(1).strip().strip("'\"")
        if not name:
            return None
        if self.whitelist is None:
            # Без whitelist не матчим, чтобы не запускать
            # что попало. Лучше fallback на LLM
            return None
        try:
            ok, _ = self.whitelist.check(name=name)
        except Exception as e:
            log.warning("whitelist check failed for %r: %s", name, e)
            return None
        if not ok:
            return None
        return {"app_id": name}


    def route(self, text: str) -> RoutingDecision:
        text_clean = (text or "").strip()
        if not text_clean:
            return RoutingDecision(
                action="unknown", params={"original_text": text_clean},
                confidence=0.0, source="none",
            )

        for rule in self.rules:
            decision = rule.match(text_clean)
            if decision is not None:
                log.info("pattern %s -> %s (conf=%.2f)",
                         rule.name, decision.action, decision.confidence)
                return decision

        # 2. Fallback на LLM (синхронно)
        if self.llm_fallback is not None:
            try:
                decision = self.llm_fallback(text_clean)
                if not isinstance(decision, RoutingDecision):
                    raise TypeError("llm_fallback must return RoutingDecision")
                decision.source = "llm_fallback"
                log.info("llm_fallback -> %s (conf=%.2f)",
                         decision.action, decision.confidence)
                return decision
            except Exception as e:
                log.exception("llm_fallback failed")
                # падаем в unknown, не пробрасываем

        # 3. Ничего не нашли
        log.warning("no route for: %r", text_clean)
        return RoutingDecision(
            action="unknown", params={"original_text": text_clean},
            confidence=0.0, source="none",
        )

    async def route_async(self, text: str,
                          llm_fallback_async=None) -> RoutingDecision:

        text_clean = (text or "").strip()
        if not text_clean:
            return RoutingDecision(
                action="unknown", params={"original_text": text_clean},
                confidence=0.0, source="none",
            )

        for rule in self.rules:
            decision = rule.match(text_clean)
            if decision is not None:
                log.info("pattern %s -> %s (conf=%.2f)",
                         rule.name, decision.action, decision.confidence)
                return decision

        if llm_fallback_async is not None:
            try:
                decision = await llm_fallback_async(text_clean)
                if not isinstance(decision, RoutingDecision):
                    raise TypeError("llm_fallback_async must return RoutingDecision")
                decision.source = "llm_fallback"
                return decision
            except Exception:
                log.exception("llm_fallback_async failed")

        return RoutingDecision(
            action="unknown", params={"original_text": text_clean},
            confidence=0.0, source="none",
        )