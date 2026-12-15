"""Start Flugel services using the Python that runs this launcher."""

from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "Flugel_logs_cache" / "logs"
SERVICES = (
    ("llm", "Flugel_llm", 8006, "service:app"),
    ("logs_cache", "Flugel_logs_cache", 8002, "service:app"),
    ("executor", "Flugel_executor", 8005, "service:app"),
    ("files_internet", "Flugel_files_internet", 8003, "service:app"),
    ("router", ".", 8004, "Flugel_router.service:app"),
    ("desktop_api", "Flugel_python_webui", 8100, "service:app"),
    ("stt", "voice_assist", 8101, "api.stt_service:app"),
    ("tts", "voice_assist", 8102, "api.tts_service:app"),
)


def port_in_use(port: int) -> bool:
    with socket.socket() as connection:
        connection.settimeout(0.3)
        return connection.connect_ex(("127.0.0.1", port)) == 0


def main() -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
    for name, directory, port, app in SERVICES:
        if port_in_use(port):
            print(f"{name}: port {port} already in use; skipping", flush=True)
            continue
        with (LOG_DIR / f"{name}.log").open("w", encoding="utf-8") as log:
            log.write(f"Starting {name} on port {port}\n")
            log.flush()
            subprocess.Popen(
                [sys.executable, "-m", "uvicorn", app, "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
                cwd=ROOT / directory,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=flags,
            )
        print(f"{name}: starting on http://127.0.0.1:{port}", flush=True)

    with (LOG_DIR / "desktop.log").open("w", encoding="utf-8") as log:
        subprocess.Popen(
            [sys.executable, "main.py"],
            cwd=ROOT / "voice_assist",
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
    print(f"Desktop starting. Logs: {LOG_DIR}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
