"""
voice/tts.py — Text-to-Speech Module
─────────────────────────────────────
Global pyttsx3 engine with:
  • Thread-safe speech execution
  • Interrupt support (stop mid-sentence)
  • Speaking state tracking
  • Configurable voice properties

Compatible with Python 3.13.
"""

import threading
import queue
import time
import atexit

import pyttsx3


# ══════════════════════════════════════════════════════════════════════════════
# GLOBAL ENGINE — initialized once, reused forever
# ══════════════════════════════════════════════════════════════════════════════

_engine: pyttsx3.Engine | None = None
_engine_lock = threading.Lock()
_speech_thread: threading.Thread | None = None
_speech_queue: queue.Queue = queue.Queue()
_is_speaking = threading.Event()         # set while audio is playing
_interrupt_flag = threading.Event()      # set to stop current speech


def _init_engine() -> pyttsx3.Engine:
    """Lazily initialize the global pyttsx3 engine (thread-safe)."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = pyttsx3.init()
                _engine.setProperty("rate", 170)     # words per minute
                _engine.setProperty("volume", 1.0)

                # Try to pick a natural-sounding voice
                voices = _engine.getProperty("voices")
                for v in voices:
                    if "zira" in v.name.lower() or "david" in v.name.lower():
                        _engine.setProperty("voice", v.id)
                        break
    return _engine


def _worker():
    """Background worker that processes speech requests from the queue."""
    while True:
        item = _speech_queue.get()
        if item is None:
            break  # poison pill → shut down

        text = item
        _is_speaking.set()
        _interrupt_flag.clear()

        try:
            engine = _init_engine()

            # Split into sentences for interruptibility
            sentences = _split_sentences(text)
            for sentence in sentences:
                if _interrupt_flag.is_set():
                    break
                engine.say(sentence)
                engine.runAndWait()

        except Exception as e:
            print(f"[TTS] Engine error: {type(e).__name__}: {e}")
        finally:
            _is_speaking.clear()
            _speech_queue.task_done()


def _split_sentences(text: str) -> list[str]:
    """Split text into speakable sentence chunks."""
    import re
    # Split on sentence-ending punctuation
    parts = re.split(r'(?<=[.!?])\s+', text.strip())
    # Filter empty and recombine very short fragments
    result = []
    buffer = ""
    for p in parts:
        buffer += (" " if buffer else "") + p
        if len(buffer) >= 20 or p.endswith((".", "!", "?")):
            result.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        result.append(buffer.strip())
    return result if result else [text]


def _ensure_worker():
    """Start the background speech worker if not already running."""
    global _speech_thread
    if _speech_thread is None or not _speech_thread.is_alive():
        _speech_thread = threading.Thread(target=_worker, daemon=True, name="tts-worker")
        _speech_thread.start()


# ══════════════════════════════════════════════════════════════════════════════
# PUBLIC API
# ══════════════════════════════════════════════════════════════════════════════

def speak(text: str):
    """
    Queue text for speech synthesis (non-blocking).
    Runs in background thread; returns immediately.
    """
    if not text or not text.strip():
        return
    _ensure_worker()
    # Clean the text for speech
    clean = text.replace("**", "").replace("__", "").replace("```", "").replace("#", "").strip()
    _speech_queue.put(clean)


def speak_blocking(text: str):
    """
    Speak text and wait until finished.
    """
    speak(text)
    _speech_queue.join()


def interrupt():
    """
    Immediately interrupt any ongoing speech.
    Clears queue and stops current utterance.
    """
    _interrupt_flag.set()

    # Drain the queue
    while not _speech_queue.empty():
        try:
            _speech_queue.get_nowait()
            _speech_queue.task_done()
        except queue.Empty:
            break

    # Force-stop the engine if possible
    try:
        if _engine is not None:
            _engine.stop()
    except Exception:
        pass


def is_speaking() -> bool:
    """Check if the TTS engine is currently speaking."""
    return _is_speaking.is_set()


def wait_until_done():
    """Block until all queued speech is finished."""
    _speech_queue.join()


def set_rate(wpm: int):
    """Set speech rate in words per minute."""
    engine = _init_engine()
    engine.setProperty("rate", wpm)


def set_volume(vol: float):
    """Set volume (0.0 to 1.0)."""
    engine = _init_engine()
    engine.setProperty("volume", max(0.0, min(1.0, vol)))


# ── Cleanup on exit ──────────────────────────────────────────────────────────

def _shutdown():
    """Clean shutdown of TTS worker."""
    try:
        _speech_queue.put(None)  # poison pill
        if _speech_thread and _speech_thread.is_alive():
            _speech_thread.join(timeout=2.0)
    except Exception:
        pass

atexit.register(_shutdown)
