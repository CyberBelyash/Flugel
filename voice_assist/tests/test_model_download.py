import io
import sys
import zipfile
from pathlib import Path

import pytest

VOICE_ASSIST_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VOICE_ASSIST_DIR))

from api import model_download


class FakeResponse(io.BytesIO):
    def __init__(self, content):
        super().__init__(content)
        self.headers = {"Content-Length": str(len(content))}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _vosk_archive() -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("vosk-model-small-ru-0.22/am/model", "am")
        archive.writestr("vosk-model-small-ru-0.22/conf/model.conf", "conf")
        archive.writestr("vosk-model-small-ru-0.22/graph/model", "graph")
    return output.getvalue()


def test_missing_vosk_model_is_downloaded_and_extracted(monkeypatch, tmp_path):
    archive = _vosk_archive()
    requests = []

    def fake_urlopen(request, timeout):
        requests.append((request.full_url, timeout))
        return FakeResponse(archive)

    monkeypatch.setattr(model_download.urllib.request, "urlopen", fake_urlopen)
    target = tmp_path / "models" / "vosk-model-small-ru-0.22"

    model_download.ensure_vosk_model(target, "https://models.test/vosk.zip")

    assert (target / "am" / "model").read_text() == "am"
    assert (target / "conf" / "model.conf").is_file()
    assert (target / "graph" / "model").is_file()
    assert requests == [("https://models.test/vosk.zip", 60)]


def test_existing_vosk_model_is_not_downloaded(monkeypatch, tmp_path):
    target = tmp_path / "vosk"
    for folder in ("am", "conf", "graph"):
        (target / folder).mkdir(parents=True, exist_ok=True)

    def fail_download(*args, **kwargs):
        raise AssertionError("an installed model must not be downloaded again")

    monkeypatch.setattr(model_download.urllib.request, "urlopen", fail_download)

    assert model_download.ensure_vosk_model(target) == target


def test_unsafe_vosk_archive_does_not_replace_existing_model(monkeypatch, tmp_path):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("../outside", "unsafe")
    monkeypatch.setattr(
        model_download.urllib.request,
        "urlopen",
        lambda *args, **kwargs: FakeResponse(output.getvalue()),
    )
    target = tmp_path / "vosk"
    target.mkdir()
    (target / "existing").write_text("keep")

    with pytest.raises(RuntimeError, match="Unsafe path"):
        model_download.ensure_vosk_model(target)

    assert (target / "existing").read_text() == "keep"
    assert not (tmp_path / "outside").exists()


def test_missing_silero_model_is_downloaded_atomically(monkeypatch, tmp_path):
    payload = b"silero-model"
    monkeypatch.setattr(
        model_download.urllib.request,
        "urlopen",
        lambda *args, **kwargs: FakeResponse(payload),
    )
    target = tmp_path / "models" / "v5_ru.pt"

    model_download.ensure_silero_model(target, "https://models.test/v5_ru.pt")

    assert target.read_bytes() == payload
    assert list(target.parent.glob("*.download")) == []
