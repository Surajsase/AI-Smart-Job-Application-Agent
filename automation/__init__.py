"""
automation/__init__.py
─────────────────────
Auto Apply System public API surface.
"""

from .auto_apply import AutoApplyOrchestrator, run_auto_apply_session
from .browser_manager import BrowserManager
from .status_tracker import StatusTracker
from .captcha_handler import CaptchaHandler

__all__ = [
    "AutoApplyOrchestrator",
    "run_auto_apply_session",
    "BrowserManager",
    "StatusTracker",
    "CaptchaHandler",
]
