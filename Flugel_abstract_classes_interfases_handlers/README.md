# Общие контракты окружений

Пакет описывает формат запросов к средам и обработчики входных данных. Router использует эти классы перед отправкой запроса в целевой сервис.

## Файлы

| Файл | Назначение |
| --- | --- |
| `environment_abstractions.py` | `EnvironmentData` хранит `source`, `action`, `payload` и необязательный `context`. `AbstractEnvironment` задаёт интерфейс среды. |
| `environment_handlers.py` | `EnvironmentDataHandler` определяет методы `validate` и `process`. Специализации проверяют и нормализуют запросы. |
| `example.py` | Пример реализации среды Echo и передачи данных через контракт. |

## Обработчики

- `DefaultEnvironmentHandler` проверяет базовые поля, приводит имена источника и действия к единому виду и распознаёт псевдонимы.
- `LLMEnvironmentHandler` принимает список сообщений с ролями user и assistant либо пару system_prompt и user_prompt.
- `FileEnvironmentHandler` проверяет имя операции файлового CRUD.
- `WebSearchEnvironmentHandler` требует непустой запрос и удаляет пробелы по краям.
- `MemoryEnvironmentHandler` проверяет операции add, search и delete и обязательные поля text, query или id.

## Использование

Импортируйте классы из корня проекта. Сначала вызовите `validate`, затем `process`. Router выбирает обработчик по паре источника и действия.

```python
from Flugel_abstract_classes_interfases_handlers.environment_abstractions import EnvironmentData
from Flugel_abstract_classes_interfases_handlers.environment_handlers import DefaultEnvironmentHandler

data = EnvironmentData(source="flugel_llm", action="chat", payload={"user_prompt": "Привет"})
handler = DefaultEnvironmentHandler()
if handler.validate(data):
    normalized = handler.process(data)
    print(normalized.source)
```

Этот пример проверяет общий контракт. Для запроса к LLM используйте `LLMEnvironmentHandler`, который дополнительно проверяет содержимое payload.
