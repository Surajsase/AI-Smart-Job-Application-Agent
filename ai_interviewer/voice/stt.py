"""
voice/stt.py — Speech-to-Text Module
─────────────────────────────────────
Captures microphone input and converts speech to text
using Google's free speech recognition API.

Features:
  • Ambient noise adjustment
  • Configurable timeout and phrase limits
  • Graceful error handling for silence / noise
  • Continuous listening mode support
"""

import io
import speech_recognition as sr


# ── Global recognizer (reuse across calls) ────────────────────────────────────
_recognizer = sr.Recognizer()

# Tune for responsiveness
_recognizer.energy_threshold = 300        # baseline mic sensitivity
_recognizer.dynamic_energy_threshold = True
_recognizer.pause_threshold = 1.2         # seconds of silence to end phrase
_recognizer.phrase_threshold = 0.3        # min seconds of speech to count


def listen_once(
    timeout: float = 8.0,
    phrase_time_limit: float = 30.0,
    calibrate_seconds: float = 0.5,
) -> str:
    """
    Capture a single phrase from the microphone.

    Args:
        timeout: Max seconds to wait for speech to start.
        phrase_time_limit: Max seconds of speech to capture.
        calibrate_seconds: Seconds of ambient noise calibration.

    Returns:
        Transcribed string, or empty string on failure.
    """
    try:
        with sr.Microphone() as source:
            # Quick ambient noise calibration
            _recognizer.adjust_for_ambient_noise(source, duration=calibrate_seconds)

            # Listen for audio
            audio = _recognizer.listen(
                source,
                timeout=timeout,
                phrase_time_limit=phrase_time_limit,
            )

        # Transcribe using Google Web Speech API (free, no key needed)
        text = _recognizer.recognize_google(audio)
        return (text or "").strip()

    except sr.WaitTimeoutError:
        # No speech detected within timeout
        return ""
    except sr.UnknownValueError:
        # Speech was detected but not understood
        return ""
    except sr.RequestError as e:
        print(f"[STT] Google API error: {e}")
        return ""
    except OSError as e:
        # Microphone not available
        print(f"[STT] Microphone error: {e}")
        return ""
    except Exception as e:
        print(f"[STT] Unexpected error: {type(e).__name__}: {e}")
        return ""


def listen_from_wav_bytes(wav_bytes: bytes) -> str:
    """
    Transcribe audio from WAV bytes (used for WebRTC / buffer-based input).

    Args:
        wav_bytes: Raw WAV file content.

    Returns:
        Transcribed string, or empty string on failure.
    """
    if not wav_bytes:
        return ""
    try:
        audio = sr.AudioData(wav_bytes, sample_rate=16000, sample_width=2)
        text = _recognizer.recognize_google(audio)
        return (text or "").strip()
    except (sr.UnknownValueError, sr.RequestError):
        return ""
    except Exception as e:
        print(f"[STT] WAV transcription error: {type(e).__name__}: {e}")
        return ""


def is_microphone_available() -> bool:
    """Check if a microphone is accessible."""
    try:
        with sr.Microphone() as _:
            return True
    except (OSError, AttributeError, Exception):
        return False
