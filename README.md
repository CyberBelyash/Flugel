# Flugel
Flugel is an user support system based on a text‑generative model for their daily tasks.

# Quick start
Download python >= 3.10 and run
```bash
main.py
```

# Decorator for yours functions
@isolated_process (используйте его в ваших скриптах импортировав его из файла process_runner.py)
```bash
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
...
```
