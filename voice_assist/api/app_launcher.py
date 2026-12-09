# api/app_launcher.py

import logging
import os
import subprocess
import time
from typing import Any


from process_runner import isolated_process

log = logging.getLogger("app_launcher")


@isolated_process
def _launch_raw(path: str, args: list[str], timeout: float = 3.0) -> dict:

    try:
        if not os.path.isfile(path) and not os.access(path, os.X_OK):
            return {"ok": False, "error": f"not executable: {path}"}

        proc = subprocess.Popen(
            [path, *args],
            shell=False,               # критично
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,    # отвязать от родителя
        )
        time.sleep(0.1)                 # дать шанс упасть при битом path
        if proc.poll() is not None:
            return {"ok": False, "error": f"exited immediately: {proc.returncode}"}
        return {"ok": True, "pid": proc.pid}
    except Exception as e:
        log.exception("launch failed")
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def launch_app_isolated(path: str, args: list[str]) -> dict[str, Any]:
    manager, task_id = _launch_raw(path, args)
    try:
        return manager.get_result(task_id, timeout=10.0)
    finally:
        manager.forget(task_id)