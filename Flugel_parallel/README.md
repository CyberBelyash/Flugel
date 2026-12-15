# Изолированные процессы

Самостоятельный пример запуска Python-функций через `multiprocessing`. В состав сервисов `launch.py` этот каталог не входит. Похожие менеджеры процессов есть в LLM, Logs/Cache и голосовом модуле.

## Файлы

| Файл | Назначение |
| --- | --- |
| `process_runner.py` | `TaskManager`, `ProcessHandle`, `TaskResult`, `TaskOutcome` и декоратор `isolated_process`. Управляет запуском, ожиданием результата и очисткой процесса. |
| `tasks.py` | Примерные задачи `task_alpha`, `task_beta`, `task_gamma` и `task_delta`. |
| `main.py` | Запускает демонстрацию задач. |
| `example.py` | Короткий пример применения декоратора к функции сложения. |

## Запуск

Из корня проекта в окружении `flugel` выполните

```powershell
conda activate flugel
Set-Location Flugel_parallel
python main.py
python example.py
```

Часть демонстрационных задач использует задержки. В Windows режим spawn требует импортируемых функций верхнего уровня. Точку запуска защищайте условием `if __name__ == "__main__"`.

## Применение

Декорированная функция возвращает менеджер и идентификатор задачи. Получите результат через `manager.get_result(task_id, timeout=...)` и вызовите `manager.cleanup()` в блоке `finally`. Пример вызова находится в `example.py`.
