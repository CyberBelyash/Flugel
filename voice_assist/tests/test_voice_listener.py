import io
import json
import wave

import numpy as np

from voice_assist.api.voice_listener import CommandSegmenter, RATE, command_wav


class FakeRecognizer:
    def __init__(self):
        self.partial = ""

    def Reset(self):
        pass

    def AcceptWaveform(self, data):
        return False

    def PartialResult(self):
        return json.dumps({"partial": self.partial}, ensure_ascii=False)


def frame(level):
    return np.full(RATE // 10, level, dtype="<i2").tobytes()


def test_wake_requires_stable_partial_and_keeps_command_audio():
    recognizer = FakeRecognizer()
    segmenter = CommandSegmenter(recognizer)
    assert segmenter.process(frame(0))[0] is None
    recognizer.partial = "поехали"
    assert segmenter.process(frame(1000))[0] is None
    assert segmenter.process(frame(1000))[0] == "wake"
    for _ in range(12):
        assert segmenter.process(frame(1200))[0] is None
    for _ in range(20):
        event, payload = segmenter.process(frame(0))
        if event == "command":
            break
    assert event == "command"
    with wave.open(io.BytesIO(payload)) as wav:
        assert wav.getframerate() == RATE
        assert wav.getnchannels() == 1
        assert wav.getnframes() >= RATE * 2
    assert segmenter.frames is None


def test_wake_without_pause_preserves_preroll_and_resets():
    recognizer = FakeRecognizer()
    segmenter = CommandSegmenter(recognizer)
    recognizer.partial = "поехали"
    segmenter.process(frame(1200))
    assert segmenter.process(frame(1200))[0] == "wake"
    for _ in range(41):
        event, payload = segmenter.process(frame(0))
        if event:
            break
    assert event == "command"
    assert len(payload) > 44
    assert segmenter.frames is None


def test_command_wav_is_pcm():
    with wave.open(io.BytesIO(command_wav([frame(200)]))) as wav:
        assert wav.getsampwidth() == 2
        assert wav.getnframes() == RATE // 10
