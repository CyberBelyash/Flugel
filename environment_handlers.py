from abc import ABC, abstractmethod
# Импортируем класс данных из первого файла
from .environment_abstractions import EnvironmentData 

class EnvironmentDataHandler(ABC):
    """
    Интерфейс для обработчика данных, поступающих от среды.
    Отвечает за валидацию и нормализацию ответов.
    """

    @abstractmethod
    def validate(self, data: EnvironmentData) -> bool:
        """Проверить корректность данных от среды."""
        pass

    @abstractmethod
    def process(self, data: EnvironmentData) -> EnvironmentData:
        """
        Обработать данные (например, преобразовать сырой JSON от API 
        в формат, понятный ассистенту).
        """
        pass


class DefaultEnvironmentHandler(EnvironmentDataHandler):
    """
    Базовая реализация обработчика.
    В будущем для конкретных сред (например, для Google Calendar) 
    можно будет создавать наследников этого класса.
    """

    def validate(self, data: EnvironmentData) -> bool:
        # Простейшая проверка: есть ли обязательные поля.
        return bool(data.source and data.action and isinstance(data.payload, dict))

    def process(self, data: EnvironmentData) -> EnvironmentData:
        # В реальной реализации здесь может быть парсинг JSON, проверка схемы и т.д.
        # Пока просто возвращаем данные как есть.
        return data