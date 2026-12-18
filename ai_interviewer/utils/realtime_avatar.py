"""
utils/realtime_avatar.py — Avatar State Manager
────────────────────────────────────────────────
Manages the visual state of the AI interviewer avatar:
  • idle   → static image shown
  • talking → animated/talking image shown

Thread-safe state tracking for UI synchronization.
"""

import threading
from pathlib import Path
from enum import Enum


class AvatarState(Enum):
    IDLE = "idle"
    TALKING = "talking"
    THINKING = "thinking"


# ── Asset paths ───────────────────────────────────────────────────────────────
_ASSETS_DIR = Path(__file__).parent.parent / "assets"
IDLE_IMAGE = _ASSETS_DIR / "idle.png"
TALKING_IMAGE = _ASSETS_DIR / "talking.png"

# ── State ─────────────────────────────────────────────────────────────────────
_state_lock = threading.Lock()
_current_state = AvatarState.IDLE


def set_state(state: AvatarState):
    """Set the current avatar visual state."""
    global _current_state
    with _state_lock:
        _current_state = state


def get_state() -> AvatarState:
    """Get the current avatar visual state."""
    with _state_lock:
        return _current_state


def get_avatar_image_path() -> Path:
    """Return the image file path for the current state."""
    state = get_state()
    if state == AvatarState.TALKING:
        return TALKING_IMAGE
    return IDLE_IMAGE


def set_talking():
    """Shortcut: switch avatar to talking mode."""
    set_state(AvatarState.TALKING)


def set_idle():
    """Shortcut: switch avatar to idle mode."""
    set_state(AvatarState.IDLE)


def set_thinking():
    """Shortcut: switch avatar to thinking mode."""
    set_state(AvatarState.THINKING)
