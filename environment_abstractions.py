from abc import ABC, abstractmethod
from typing import Any, Dict, Optional
from dataclasses import dataclass

@dataclass
class EnvironmentData:
    """
    Универсальная структура данных для обмена между средой и ядром ассистента.
    """
    source: str        # Например: "file_system", "calendar", "email"
    action: str        # Например: "read_file", "create_event"
    payload: Dict[str, Any]  # Параметры действия (например, {"path": "test.txt"})
    context: Optional[Dict[str, Any]] = None  # Доп. контекст (user_id и т.д.)

class AbstractEnvironment(ABC):
    """
    Абстрактный базовый класс для любой среды (инструмента).
    Определяет контракт, которому должен следовать каждый инструмент.
    """

    @abstractmethod
    def execute(self, data: EnvironmentData) -> EnvironmentData:
        """
        Выполнить действие в среде.
        Возвращает новые данные (результат) в той же структуре.
        """
        pass

    @abstractmethod
    def get_capabilities(self) -> Dict[str, Any]:
        """
        Вернуть описание возможностей среды (для function calling в LLM).
        Например: {"name": "filesystem", "actions": ["read", "write", "list"]}
        """
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """
        Проверить, доступна ли среда в данный момент 
        (например, есть ли интернет для погоды).
        """
        pass