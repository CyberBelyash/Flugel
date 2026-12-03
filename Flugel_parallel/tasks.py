"""
4 задачи. Каждая спит 15 секунд и возвращает строку.
Живут в отдельном модуле, чтобы spawn мог их импортировать.
"""

import os
import time

from process_runner import isolated_process


@isolated_process
def task_alpha(name: str) -> str:
    print(f"[alpha:{name}] pid={os.getpid()} start", flush=True)
    for i in range(15000):
        print(f"[alpha:{name}] pid={os.getpid()} {i}", flush=True)
        time.sleep(0.001)
    print(f"[alpha:{name}] pid={os.getpid()} done", flush=True)
    return f"alpha-{name}"


@isolated_process
def task_beta(name: str) -> str:
    print(f"[beta:{name}] pid={os.getpid()} start", flush=True)
    time.sleep(15)
    print(f"[beta:{name}] pid={os.getpid()} done", flush=True)
    return f"beta-{name}"


@isolated_process
def task_gamma(name: str) -> str:
    print(f"[gamma:{name}] pid={os.getpid()} start", flush=True)
    time.sleep(15)
    print(f"[gamma:{name}] pid={os.getpid()} done", flush=True)
    return f"gamma-{name}"


@isolated_process
def task_delta(name: str) -> str:
    print(f"[delta:{name}] pid={os.getpid()} start", flush=True)
    time.sleep(15)
    print(f"[delta:{name}] pid={os.getpid()} done", flush=True)
    return f"delta-{name}"