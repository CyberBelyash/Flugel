from core.logger import get_logger

def _worker_entry(task_id: str, module_name: str, qualname: str,
                  args: tuple, kwargs: dict, result_queue: mp.Queue):
    """Точка входа дочернего процесса."""
    log = get_logger(f"worker.{task_id}")
    started = time.time()
    
    try:
        log.info(f"Старт задачи: {qualname}")
        fn = _resolve_callable(module_name, qualname)
        value = fn(*args, **kwargs)
        
        log.info(f"Задача {task_id} успешно завершена за {time.time() - started:.2f}с")
        result_queue.put(TaskResult(task_id=task_id, status="ok", value=value,
                                    started_at=started, finished_at=time.time()))
    except Exception as e:
        log.error(f"Задача {task_id} упала: {e}")
        result_queue.put(TaskResult(task_id=task_id, status="error", error=f"{type(e).__name__}: {e}",
                                    traceback=tb_module.format_exc(), started_at=started, finished_at=time.time()))