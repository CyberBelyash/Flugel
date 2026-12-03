from abc import ABC, abstractmethod
try:
    from .environment_abstractions import EnvironmentData
except ImportError:
    from environment_abstractions import EnvironmentData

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
        return bool(
            isinstance(data.source, str)
            and data.source.strip()
            and isinstance(data.action, str)
            and data.action.strip()
            and isinstance(data.payload, dict)
            and (data.context is None or isinstance(data.context, dict))
        )

    def process(self, data: EnvironmentData) -> EnvironmentData:
        source = data.source.strip().lower().replace("-", "_")
        source_aliases = {
            "flugel_llm": "llm",
            "flugel_logs_cache": "logs_cache",
            "flugel_files_internet": "files_internet",
        }
        return EnvironmentData(
            source=source_aliases.get(source, source),
            action=data.action.strip().lower().replace("-", "_"),
            payload=dict(data.payload),
            context=dict(data.context) if data.context is not None else None,
        )


class LLMEnvironmentHandler(DefaultEnvironmentHandler):
    def validate(self, data: EnvironmentData) -> bool:
        if not super().validate(data):
            return False

        messages = data.payload.get("messages")
        if messages is not None:
            return (
                isinstance(messages, list)
                and bool(messages)
                and all(
                    isinstance(message, dict)
                    and isinstance(message.get("role"), str)
                    and message["role"].lower() in {"user", "assistant"}
                    and isinstance(message.get("content"), str)
                    and bool(message["content"].strip())
                    for message in messages
                )
            )

        return all(
            isinstance(data.payload.get(field), str) and data.payload[field].strip()
            for field in ("system_prompt", "user_prompt")
        )

    def process(self, data: EnvironmentData) -> EnvironmentData:
        processed = super().process(data)
        payload = dict(processed.payload)
        if "messages" in payload:
            payload["messages"] = [
                {
                    "role": message["role"].strip().lower(),
                    "content": message["content"].strip(),
                }
                for message in payload["messages"]
            ]
            return EnvironmentData(
                source=processed.source,
                action=processed.action,
                payload=payload,
                context=processed.context,
            )

        payload["system_prompt"] = payload["system_prompt"].strip()
        payload["user_prompt"] = payload["user_prompt"].strip()
        return EnvironmentData(
            source=processed.source,
            action=processed.action,
            payload=payload,
            context=processed.context,
        )


class FileEnvironmentHandler(DefaultEnvironmentHandler):
    _operations = {
        "list", "read", "write", "append", "search", "delete", "move",
        "info", "mkdir", "confirm",
    }

    def validate(self, data: EnvironmentData) -> bool:
        operation = data.payload.get("operation")
        return (
            super().validate(data)
            and isinstance(operation, str)
            and operation in self._operations
        )


class WebSearchEnvironmentHandler(DefaultEnvironmentHandler):
    def validate(self, data: EnvironmentData) -> bool:
        query = data.payload.get("query")
        return super().validate(data) and isinstance(query, str) and bool(query.strip())

    def process(self, data: EnvironmentData) -> EnvironmentData:
        processed = super().process(data)
        payload = dict(processed.payload)
        payload["query"] = payload["query"].strip()
        return EnvironmentData(
            source=processed.source,
            action=processed.action,
            payload=payload,
            context=processed.context,
        )


class MemoryEnvironmentHandler(DefaultEnvironmentHandler):
    _required_fields = {
        "add": "text",
        "search": "query",
        "delete": "id",
    }

    def validate(self, data: EnvironmentData) -> bool:
        if not super().validate(data):
            return False
        operation = data.payload.get("operation")
        if not isinstance(operation, str):
            return False
        required_field = self._required_fields.get(operation)
        return (
            required_field is not None
            and isinstance(data.payload.get(required_field), str)
            and bool(data.payload[required_field].strip())
        )

    def process(self, data: EnvironmentData) -> EnvironmentData:
        processed = super().process(data)
        payload = dict(processed.payload)
        field = self._required_fields[payload["operation"]]
        payload[field] = payload[field].strip()
        return EnvironmentData(
            source=processed.source,
            action=processed.action,
            payload=payload,
            context=processed.context,
        )