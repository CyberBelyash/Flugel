"""Continuous microphone capture and wake-word command segmentation."""

from __future__ import annotations

import io
import json
import logging
import math
import queue
import threading
import time
import wave
from collections import deque

import numpy as np
from PySide6.QtCore import QThread, Signal

log = logging.getLogger(__name__)
RATE = 16000
BLOCK_SECONDS = 0.1
WAKE_WORD = "поехали"
GRAMMAR = json.dumps([WAKE_WORD, WAKE_WORD + " [unk]", "[unk]"], ensure_ascii=False)


def command_wav(frames: list[bytes]) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(b"".join(frames))
    return output.getvalue()


class CommandSegmenter:
    """Keep a short pre-roll so speech immediately after the wake word is retained."""

    def __init__(self, recognizer):
        self.recognizer = recognizer
        self.reset()

    def reset(self):
        self.recognizer.Reset()
        self.pre_roll = deque(maxlen=16)
        self.frames: list[bytes] | None = None
        self.noise = 80.0
        self.elapsed = self.quiet = self.speech = 0.0
        self.partial_hits = 0

    def process(self, data: bytes, seconds: float = BLOCK_SECONDS):
        samples = np.frombuffer(data, dtype="<i2").astype(np.float32)
        rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
        threshold = max(300.0, self.noise * 3.0)
        voiced = rms > threshold
        if not voiced:
            self.noise = 0.98 * self.noise + 0.02 * rms

        if self.frames is None:
            self.pre_roll.append(data)
            final = self.recognizer.AcceptWaveform(data)
            result = json.loads(self.recognizer.Result() if final else self.recognizer.PartialResult())
            words = (result.get("text" if final else "partial") or "").split()
            self.partial_hits = self.partial_hits + 1 if WAKE_WORD in words else 0
            if (final and WAKE_WORD in words) or self.partial_hits >= 2:
                self.frames = list(self.pre_roll)
                self.elapsed = self.quiet = self.speech = 0.0
                self.partial_hits = 0
                return "wake", None
            return None, None

        self.frames.append(data)
        self.elapsed += seconds
        if self.elapsed > 0.65 and voiced:
            self.speech += seconds
            self.quiet = 0.0
        else:
            self.quiet += seconds
        if (self.speech >= 0.2 and self.quiet >= 1.6 and self.elapsed >= 2.0) or self.elapsed >= 20:
            frames = self.frames
            self.reset()
            return "command", command_wav(frames)
        if self.speech < 0.2 and self.elapsed >= 4:
            frames = self.frames
            self.reset()
            return "command", command_wav(frames)
        return None, None


class VoiceListener(QThread):
    status = Signal(str)
    commandReady = Signal(object)

    def __init__(self, device=None, parent=None):
        super().__init__(parent)
        self.device = device
        self._stop = threading.Event()
        self._paused = threading.Event()

    def request_stop(self):
        self._stop.set()

    def set_paused(self, paused: bool):
        self._paused.set() if paused else self._paused.clear()

    def run(self):
        import sounddevice as sd
        from vosk import KaldiRecognizer, Model, SetLogLevel
        from api.stt import DEFAULT_MODEL_PATH, _windows_short_path

        try:
            SetLogLevel(-1)
            self.status.emit("Загрузка модели распознавания…")
            model = Model(_windows_short_path(DEFAULT_MODEL_PATH))
        except Exception as exc:
            log.exception("Could not load wake-word model")
            self.status.emit(f"Не удалось загрузить модель речи: {exc}")
            return

        delay = 1
        while not self._stop.is_set():
            audio = queue.Queue(maxsize=40)
            def callback(data, frames, timing, status):
                if status:
                    log.warning("Microphone stream: %s", status)
                try:
                    audio.put_nowait(bytes(data))
                except queue.Full:
                    try:
                        audio.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        audio.put_nowait(bytes(data))
                    except queue.Full:
                        pass

            try:
                rate = RATE
                try:
                    sd.check_input_settings(device=self.device, channels=1, dtype="int16", samplerate=rate)
                except Exception:
                    rate = int(sd.query_devices(self.device, "input")["default_samplerate"])
                block = round(rate * BLOCK_SECONDS)
                segmenter = CommandSegmenter(KaldiRecognizer(model, RATE, GRAMMAR))
                with sd.RawInputStream(device=self.device, samplerate=rate, channels=1,
                                       dtype="int16", blocksize=block, callback=callback) as stream:
                    delay = 1
                    self.status.emit("Ожидаю «поехали»")
                    was_paused = False
                    silent_seconds = 0.0
                    last_data = time.monotonic()
                    while not self._stop.is_set():
                        try:
                            data = audio.get(timeout=0.5)
                        except queue.Empty:
                            if not stream.active or time.monotonic() - last_data > 5:
                                raise RuntimeError("Микрофон перестал передавать звук")
                            continue
                        last_data = time.monotonic()
                        if self._paused.is_set():
                            if not was_paused:
                                segmenter.reset()
                                self.status.emit("Ожидаю окончания озвучивания")
                            was_paused = True
                            continue
                        if was_paused:
                            segmenter.reset()
                            was_paused = False
                            self.status.emit("Ожидаю «поехали»")
                        if rate != RATE:
                            from scipy.signal import resample_poly
                            divisor = math.gcd(rate, RATE)
                            samples = np.frombuffer(data, dtype="<i2")
                            samples = resample_poly(samples.astype(np.float32), RATE // divisor, rate // divisor)
                            data = np.clip(samples, -32768, 32767).astype("<i2").tobytes()
                        peak = int(np.max(np.abs(np.frombuffer(data, dtype="<i2").astype(np.int32)))) if data else 0
                        silent_seconds = silent_seconds + BLOCK_SECONDS if peak <= 2 else 0.0
                        if silent_seconds >= 8:
                            self.status.emit("Микрофон не передаёт звук. Проверьте устройство в настройках")
                            silent_seconds = -1e9
                        event, payload = segmenter.process(data)
                        if event == "wake":
                            self.status.emit("Слушаю команду…")
                        elif event == "command":
                            self.commandReady.emit(payload)
                            self.status.emit("Ожидаю «поехали»")
                        elif event == "timeout":
                            self.status.emit("Команда не прозвучала. Ожидаю «поехали»")
            except Exception as exc:
                if self._stop.is_set():
                    break
                log.warning("Microphone stream failed, retrying: %s", exc)
                self.status.emit(f"Микрофон недоступен, повтор через {delay} с: {exc}")
                self._stop.wait(delay)
                delay = min(delay * 2, 10)


class MicrophoneTest(QThread):
    level = Signal(float)
    result = Signal(str)

    def __init__(self, device=None, parent=None):
        super().__init__(parent)
        self.device = device
        self._stop = threading.Event()

    def request_stop(self):
        self._stop.set()

    def run(self):
        import sounddevice as sd

        peak_rms = [0.0]
        def callback(data, frames, timing, status):
            samples = np.frombuffer(data, dtype="<i2").astype(np.float32)
            rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
            peak_rms[0] = max(peak_rms[0], rms)
            self.level.emit(min(1.0, rms / 3000.0))

        try:
            rate = RATE
            try:
                sd.check_input_settings(device=self.device, channels=1, dtype="int16", samplerate=rate)
            except Exception:
                rate = int(sd.query_devices(self.device, "input")["default_samplerate"])
            with sd.RawInputStream(device=self.device, channels=1, dtype="int16",
                                   samplerate=rate, blocksize=round(rate * BLOCK_SECONDS),
                                   callback=callback):
                self._stop.wait(4)
            if self._stop.is_set():
                self.result.emit("Проверка остановлена")
            elif peak_rms[0] < 5:
                self.result.emit("Звук не поступает. Выберите другое устройство или проверьте микрофон в Windows.")
            else:
                self.result.emit("Сигнал получен. Проверьте индикатор во время речи.")
        except Exception as exc:
            self.result.emit(f"Не удалось открыть микрофон: {exc}")
