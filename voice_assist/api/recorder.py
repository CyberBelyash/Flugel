# api/recorder.py
import logging
import os
import time
import wave

import numpy as np
import sounddevice as sd

log = logging.getLogger("recorder")

SAMPLE_RATE = 16000
CHANNELS = 1
CHUNK = 1024


def record_to_wav(out_path: str, duration: float = 5.0) -> str:

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    log.info("recording to %s for %.1fs", out_path, duration)

    frames = []
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS,
                        dtype="int16", blocksize=CHUNK) as stream:
        end = time.time() + duration
        while time.time() < end:
            data, _ = stream.read(CHUNK)
            frames.append(data)

    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        for f in frames:
            wf.writeframes(f.tobytes())

    log.info("recorded %s", out_path)
    return out_path