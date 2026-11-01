"""
Запускает 4 задачи параллельно, каждая в своём процессе.
Ожидаемое общее время — около 15 секунд, а не 60.
"""

import os
import time

from tasks import task_alpha, task_beta, task_gamma, task_delta


def main():
    print(f"[main] pid={os.getpid()}, starting 4 tasks", flush=True)
    t0 = time.time()

    # Запускаем все 4 — мгновенно, каждый в своём процессе
    handles = [
        task_alpha("A0"),
        task_alpha("A1"),
        task_alpha("A2"),
        task_alpha("A3"),
        task_alpha("A4"),
        task_alpha("A5"),
        task_alpha("A6"),
        task_alpha("A7"),
        task_beta("B"),
        task_gamma("C"),
        task_delta("D"),
    ]

    print(f"[main] all submitted in {time.time() - t0:.3f}s, "
          f"waiting for results...", flush=True)

    # Собираем результаты
    for h in handles:
        try:
            value = h.result(timeout=30)
            print(f"[main] {h.task_id} -> {value} "
                  f"(took {h.duration:.2f}s)", flush=True)
        except Exception as e:
            print(f"[main] {h.task_id} FAILED: {e}", flush=True)

    total = time.time() - t0
    print(f"[main] all done in {total:.2f}s", flush=True)


if __name__ == "__main__":
    main()