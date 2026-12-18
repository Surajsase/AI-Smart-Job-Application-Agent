import io
import wave
from collections import deque
from typing import Optional

import numpy as np

try:
    from streamlit_webrtc import AudioProcessorBase
except Exception:
    AudioProcessorBase = object

try:
    import speech_recognition as sr
except Exception:
    sr = None


_AUDIO_FRAMES = deque(maxlen=1200)


class ContinuousAudioProcessor(AudioProcessorBase):
    """Collect inbound audio frames from streamlit-webrtc."""

    def recv(self, frame):
        _AUDIO_FRAMES.append(frame)
        return frame

    def recv_queued(self, frames):
        # Recommended by streamlit-webrtc for stable audio processing.
        out = []
        for frame in frames:
            _AUDIO_FRAMES.append(frame)
            out.append(frame)
        return out


def _frames_to_wav_bytes(frames: list) -> bytes:
    if not frames:
        return b""

    sample_rate = int(getattr(frames[0], "sample_rate", 48000) or 48000)
    chunks = []
    for fr in frames:
        arr = fr.to_ndarray()
        # shape usually (channels, samples)
        if arr.ndim == 2:
            mono = arr.mean(axis=0)
        else:
            mono = arr
        mono = np.clip(mono, -32768, 32767).astype(np.int16)
        chunks.append(mono.tobytes())

    pcm = b"".join(chunks)
    if not pcm:
        return b""

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def pop_audio_window(max_frames: int = 220) -> bytes:
    """Pop a small rolling audio window and return wav bytes."""
    frames = []
    for _ in range(min(max_frames, len(_AUDIO_FRAMES))):
        frames.append(_AUDIO_FRAMES.popleft())
    return _frames_to_wav_bytes(frames)


def transcribe_wav_bytes(wav_bytes: bytes) -> str:
    if not wav_bytes or sr is None:
        return ""
    try:
        rec = sr.Recognizer()
        with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
            audio = rec.record(source)
        text = rec.recognize_google(audio)
        return (text or "").strip()
    except Exception:
        return ""
