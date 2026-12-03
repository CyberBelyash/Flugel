import re
import logging
from typing import Optional, Dict, Any, Callable, List
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("PatternRouter")

# --- Схемы данных ---

class RoutingDecision(BaseModel):
    """Решение роутера: что делать и с какими аргументами."""
    action: str = Field(..., description="Имя действия, например 'file_crud', 'web_search', 'app_launch'")
    params: Dict[str, Any] = Field(default_factory=dict, description="Параметры для действия")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Уверенность от 0 до 1")
    source: str = Field(..., description="'pattern' или 'llm_fallback'")

# --- Паттерны ---

class PatternRule:
    def __init__(self, name: str, regex: str, action: str, param_extractor: Callable[[re.Match], Dict], priority: int = 0):
        self.name = name
        self.regex = re.compile(regex, re.IGNORECASE)
        self.action = action
        self.param_extractor = param_extractor
        self.priority = priority

    def match(self, text: str) -> Optional[RoutingDecision]:
        m = self.regex.search(text)
        if m:
            params = self.param_extractor(m)
            return RoutingDecision(
                action=self.action,
                params=params,
                confidence=0.95,  # детерминированное совпадение — высокая уверенность
                source="pattern"
            )
        return None

# --- Примеры извлечения параметров ---

def extract_file_path(match: re.Match) -> Dict[str, Any]:
    # Группа 1 должна содержать путь или имя файла
    return {"path": match.group(1).strip()}

def extract_search_query(match: re.Match) -> Dict[str, Any]:
    return {"query": match.group(1).strip()}

def extract_app_name(match: re.Match) -> Dict[str, Any]:
    return {"app_name": match.group(1).strip()}

# --- Реестр паттернов ---

class PatternRouter:
    def __init__(self, llm_fallback: Optional[Callable[[str], RoutingDecision]] = None):
        self.rules: List[PatternRule] = []
        self.llm_fallback = llm_fallback
        self._register_default_rules()

    def _register_default_rules(self):
        # 1. Открыть / показать файл (русский и английский)
        self.add_rule(PatternRule(
            name="open_file",
            regex=r"(?:открой|покажи|open|show)\s+(?:файл\s+)?(.+)",
            action="file_crud",
            param_extractor=lambda m: {"operation": "open", "path": m.group(1).strip()},
            priority=10
        ))
        # 2. Удалить файл
        self.add_rule(PatternRule(
            name="delete_file",
            regex=r"(?:удали|сотри|delete|remove)\s+(?:файл\s+)?(.+)",
            action="file_crud",
            param_extractor=lambda m: {"operation": "delete", "path": m.group(1).strip()},
            priority=10
        ))
        # 3. Поиск в интернете
        self.add_rule(PatternRule(
            name="web_search",
            regex=r"(?:найди|поищи|search|google|look up)\s+(?:в интернете\s+)?(.+)",
            action="web_search",
            param_extractor=extract_search_query,
            priority=5
        ))
        # 4. Открыть приложение
        self.add_rule(PatternRule(
            name="launch_app",
            regex=r"(?:запусти|открой|launch|start|run)\s+(?:приложение\s+)?(.+)",
            action="app_launch",
            param_extractor=extract_app_name,
            priority=5
        ))

    def add_rule(self, rule: PatternRule):
        self.rules.append(rule)
        # Сортируем по приоритету (высший приоритет проверяется первым)
        self.rules.sort(key=lambda r: r.priority, reverse=True)

    def route(self, text: str) -> RoutingDecision:
        text_clean = text.strip()
        if not text_clean:
            raise ValueError("Пустой запрос")

        # 1. Пробуем паттерны
        matches = []
        for rule in self.rules:
            decision = rule.match(text_clean)
            if decision:
                matches.append(decision)
                logger.debug(f"Pattern matched: {rule.name} -> {decision.action}")

        if matches:
            # Если есть несколько совпадений, берём с наибольшей уверенностью (или первый по приоритету)
            # В реальной системе можно добавить разрешение конфликтов
            best = max(matches, key=lambda d: d.confidence)
            logger.info(f"Routing by pattern: {best.action} (conf={best.confidence})")
            return best

        # 2. Fallback на LLM
        if self.llm_fallback:
            logger.info("No pattern matched. Falling back to LLM.")
            decision = self.llm_fallback(text_clean)
            decision.source = "llm_fallback"
            return decision

        # 3. Если ничего нет — возвращаем "unknown" с низкой уверенностью
        logger.warning("No pattern and no LLM fallback. Returning unknown.")
        return RoutingDecision(
            action="unknown",
            params={"original_text": text_clean},
            confidence=0.1,
            source="pattern"
        )