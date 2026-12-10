from __future__ import annotations

import logging
import os
import shutil
import stat
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import urlsplit

logger = logging.getLogger("flugel.model_download")

VOSK_MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"
SILERO_MODEL_URL = "https://models.silero.ai/models/tts/ru/v5_ru.pt"


def _download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{destination.name}.",
            suffix=".download",
            dir=destination.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "Flugel/1.0 model downloader"},
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                content_length = response.headers.get("Content-Length")
                expected_size = int(content_length) if content_length else None
                downloaded = 0
                next_log_at = 0
                logger.info(
                    "Downloading model from %s",
                    urlsplit(url).hostname or "configured source",
                )
                while chunk := response.read(1024 * 1024):
                    temporary.write(chunk)
                    downloaded += len(chunk)
                    if expected_size:
                        percentage = downloaded * 100 // expected_size
                        if percentage >= next_log_at:
                            logger.info("Model download: %d%%", percentage)
                            next_log_at = percentage + 20
                temporary.flush()
                os.fsync(temporary.fileno())
        if temporary_path.stat().st_size == 0:
            raise RuntimeError(f"Model download from {url} was empty")
        if expected_size is not None and temporary_path.stat().st_size != expected_size:
            raise RuntimeError(
                f"Incomplete model download: expected {expected_size} bytes, "
                f"received {temporary_path.stat().st_size}"
            )
        os.replace(temporary_path, destination)
        temporary_path = None
        logger.info("Model downloaded to %s", destination)
    except Exception:
        logger.exception("Could not download model from configured source")
        raise
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def ensure_silero_model(model_path: Path, url: str = SILERO_MODEL_URL) -> Path:
    if model_path.is_file() and model_path.stat().st_size > 0:
        logger.info("Silero model is already installed at %s", model_path)
        return model_path
    if model_path.exists():
        raise RuntimeError(
            f"Silero model path exists but is not a valid file: {model_path}"
        )
    _download(url, model_path)
    return model_path


def _safe_extract(zip_path: Path, destination: Path) -> Path:
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            path = PurePosixPath(member.filename)
            mode = member.external_attr >> 16
            if (
                path.is_absolute()
                or PureWindowsPath(member.filename).drive
                or ".." in path.parts
                or "\\" in member.filename
                or stat.S_ISLNK(mode)
            ):
                raise RuntimeError(f"Unsafe path in Vosk model archive: {member.filename}")
        if sum(member.file_size for member in archive.infolist()) > 1024 * 1024 * 1024:
            raise RuntimeError("Vosk model archive exceeds the 1 GB extraction limit")
        archive.extractall(destination)

    for candidate in destination.rglob("am"):
        if (
            candidate.is_dir()
            and (candidate.parent / "conf").is_dir()
            and (candidate.parent / "graph").is_dir()
        ):
            return candidate.parent
    raise RuntimeError("Downloaded archive does not contain a valid Vosk model")


def ensure_vosk_model(model_path: Path, url: str = VOSK_MODEL_URL) -> Path:
    if (
        model_path.is_dir()
        and (model_path / "am").is_dir()
        and (model_path / "conf").is_dir()
        and (model_path / "graph").is_dir()
    ):
        logger.info("Vosk model is already installed at %s", model_path)
        return model_path

    model_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".flugel-vosk-",
        dir=model_path.parent,
    ) as temporary_directory:
        staging = Path(temporary_directory)
        archive_path = staging / "model.zip"
        _download(url, archive_path)
        extracted = staging / "extracted"
        extracted.mkdir()
        model_root = _safe_extract(archive_path, extracted)

        backup_path = staging / "previous-model"
        had_previous = model_path.exists()
        if had_previous:
            os.replace(model_path, backup_path)
        try:
            os.replace(model_root, model_path)
        except Exception:
            if had_previous and backup_path.exists():
                os.replace(backup_path, model_path)
            raise
        if backup_path.is_dir():
            shutil.rmtree(backup_path)
        elif backup_path.exists():
            backup_path.unlink()

    logger.info("Vosk model installed at %s", model_path)
    return model_path
