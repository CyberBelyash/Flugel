# Параллельные процессы

`Flugel_parallel` — самостоятельный пример выполнения Python-функций в отдельных процессах с помощью `multiprocessing` и `spawn`. Декоратор `@isolated_process` возвращает менеджер и идентификатор задачи, а вызывающий код получает результат асинхронно относительно запуска процесса.

## Быстрый запуск

Используется только стандартная библиотека Python 3.10+:

```powershell
Set-Location Flugel_parallel
python main.py
```

Пример запускает задачи из `tasks.py`; часть ожидает около 15 секунд. В Windows функции воркеров должны находиться в импортируемом модуле, а вызов запуска процессов — под `if __name__ == "__main__":`.

## Использование декоратора

```python
from process_runner import isolated_process


@isolated_process
def calculate(left: int, right: int) -> int:
    return left + right


if __name__ == "__main__":
    manager, task_id = calculate(20, 22)
    try:
        print(manager.get_result(task_id, timeout=10))
    finally:
        manager.cleanup()
```

Вызов декорированной функции возвращает `(TaskManager, task_id)`, а не результат. `get_result()` блокируется до ответа или таймаута; `is_done()` проверяет статус, `cancel()` останавливает задачу, `get_results()` собирает результаты нескольких задач, `cleanup()` удаляет завершённые handles. Контекстный менеджер `TaskManager` вызывает `shutdown()` при выходе.

## Ограничения

- Аргументы и результат должны сериализоваться между процессами.
- Воркер импортирует функцию по имени модуля и qualified name; вложенные локальные функции не подходят.
- Ошибка дочернего процесса возвращается как `RuntimeError` с traceback.
- Это демонстрационный модуль и он не запускается как HTTP-служба в `start.bat`.
