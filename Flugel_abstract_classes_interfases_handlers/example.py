from typing import Any, Dict

from environment_abstractions import AbstractEnvironment, EnvironmentData
from environment_handlers import DefaultEnvironmentHandler


class EchoEnvironment(AbstractEnvironment):
    def execute(self, data: EnvironmentData) -> EnvironmentData:
        return EnvironmentData(
            source=data.source,
            action="echo_result",
            payload={"message": data.payload.get("message", "")},
            context=data.context,
        )

    def get_capabilities(self) -> Dict[str, Any]:
        return {"name": "echo", "actions": ["echo"]}

    def is_available(self) -> bool:
        return True


def main() -> None:
    environment = EchoEnvironment()
    handler = DefaultEnvironmentHandler()
    request = EnvironmentData(
        source="example",
        action="echo",
        payload={"message": "Привет, Flugel!"},
    )

    if not handler.validate(request) or not environment.is_available():
        raise ValueError("Некорректный запрос или среда недоступна")

    result = handler.process(environment.execute(request))
    print("Возможности:", environment.get_capabilities())
    print("Результат:", result.payload["message"])


if __name__ == "__main__":
    main()