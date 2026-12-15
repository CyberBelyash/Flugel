"""Exercise the local speech services and wake detector with synthesized commands."""

import io
import json
import wave
from pathlib import Path

import httpx
import numpy as np
from scipy.signal import resample_poly
from vosk import KaldiRecognizer, Model, SetLogLevel
from api.voice_listener import CommandSegmenter, GRAMMAR, RATE
from api.stt import DEFAULT_MODEL_PATH, _windows_short_path
from math import gcd


def main():
    target = Path(__file__).parent / "test_recordings"
    target.mkdir(exist_ok=True)
    SetLogLevel(-1)
    model = Model(_windows_short_path(DEFAULT_MODEL_PATH))
    phrases = [
        "Поехали, открой калькулятор.",
        "Поехали, покажи список файлов.",
        "Поехали, сколько будет десять плюс пять?",
    ]
    with httpx.Client(timeout=180, trust_env=False) as client:
        for i, phrase in enumerate(phrases, 1):
            response = client.post("http://127.0.0.1:8102/synthesize", json={"text": phrase})
            response.raise_for_status()
            raw = response.content
            (target / f"command-{i}.wav").write_bytes(raw)
            transcription = client.post("http://127.0.0.1:8101/transcribe",
                                        files={"file": (f"command-{i}.wav", raw, "audio/wav")})
            transcription.raise_for_status()
            with wave.open(io.BytesIO(raw)) as wav:
                rate = wav.getframerate()
                assert wav.getsampwidth() == 2
                samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
                if wav.getnchannels() > 1:
                    samples = samples.reshape(-1, wav.getnchannels()).mean(axis=1)
            divisor = gcd(rate, RATE)
            samples = resample_poly(samples.astype(np.float32), RATE // divisor, rate // divisor)
            samples = np.concatenate((samples, np.zeros(RATE * 5))).astype("<i2").tobytes()
            segmenter = CommandSegmenter(KaldiRecognizer(model, RATE, GRAMMAR))
            events = []
            for offset in range(0, len(samples), RATE // 10 * 2):
                event, payload = segmenter.process(samples[offset:offset + RATE // 10 * 2])
                if event:
                    events.append(event)
                if event == "command":
                    break
            print(json.dumps({"phrase": i, "stt": transcription.json()["text"],
                              "events": events}, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
