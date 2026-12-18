"""
automation/status_tracker.py
──────────────────────────────
Real-time application status tracking.
Writes all state changes to auto_apply_logs and application_tracking tables.
Emits live events that the Streamlit dashboard polls.
"""

import logging
import time
from typing import Optional

logger = logging.getLogger("auto_apply.status")

# Global event bus (in-process — for Streamlit session polling)
_live_events: list = []
_MAX_EVENTS = 500


class StatusTracker:
    """
    Tracks the lifecycle of each auto-apply attempt and persists
    all status changes to the database for the dashboard.
    """

    # Canonical status values
    APPLYING     = "applying"
    APPLIED      = "applied"
    FAILED       = "failed"
    CAPTCHA      = "captcha_required"
    SKIPPED      = "skipped"
    SHORTLISTED  = "shortlisted"
    INTERVIEW    = "interview"
    REJECTED     = "rejected"

    def __init__(self, user_id: int):
        self.user_id = user_id

    def start_apply(self, job: dict, portal: str, resume_path: str) -> int:
        """
        Create a new auto_apply_log record. Returns the log_id.
        """
        try:
            from database.db import save_auto_apply_log
            log_id = save_auto_apply_log(
                user_id=self.user_id,
                job_id=job.get("id"),
                portal=portal,
                status=self.APPLYING,
                resume_used=str(resume_path) if resume_path else "",
            )
            self._emit(log_id, self.APPLYING, job, f"Starting apply to {job.get('title')} @ {job.get('company')}")
            return log_id or 0
        except Exception as e:
            logger.error(f"[StatusTracker] start_apply DB error: {e}")
            return 0

    def applied(self, log_id: int, job: dict, screenshot_path: str = ""):
        """Mark application as successfully submitted."""
        try:
            from database.db import update_auto_apply_status
            update_auto_apply_status(log_id, self.APPLIED, screenshot_path=screenshot_path)
        except Exception as e:
            logger.error(f"[StatusTracker] applied DB error: {e}")
        self._emit(log_id, self.APPLIED, job, "Application submitted successfully", screenshot_path)

    def failed(self, log_id: int, job: dict, reason: str, screenshot_path: str = ""):
        """Mark application as failed."""
        try:
            from database.db import update_auto_apply_status
            update_auto_apply_status(log_id, self.FAILED, error_message=reason, screenshot_path=screenshot_path)
        except Exception as e:
            logger.error(f"[StatusTracker] failed DB error: {e}")
        self._emit(log_id, self.FAILED, job, f"FAILED: {reason}", screenshot_path)

    def captcha_required(self, log_id: int, job: dict):
        """Mark application as paused due to CAPTCHA."""
        try:
            from database.db import update_auto_apply_status
            update_auto_apply_status(log_id, self.CAPTCHA)
        except Exception as e:
            logger.error(f"[StatusTracker] captcha DB error: {e}")
        self._emit(log_id, self.CAPTCHA, job, "CAPTCHA required — user action needed")

    def skipped(self, log_id: int, job: dict, reason: str):
        """Mark application as intentionally skipped (threshold, salary, etc.)."""
        try:
            from database.db import update_auto_apply_status
            update_auto_apply_status(log_id, self.SKIPPED, error_message=reason)
        except Exception as e:
            logger.error(f"[StatusTracker] skipped DB error: {e}")
        self._emit(log_id, self.SKIPPED, job, f"Skipped: {reason}")

    def _emit(self, log_id: int, status: str, job: dict, message: str, screenshot: str = ""):
        """Push a live event to the in-process event bus."""
        event = {
            "log_id": log_id,
            "status": status,
            "title": job.get("title", ""),
            "company": job.get("company", ""),
            "portal": job.get("source", ""),
            "message": message,
            "screenshot": screenshot,
            "ts": int(time.time()),
        }
        _live_events.insert(0, event)
        if len(_live_events) > _MAX_EVENTS:
            _live_events.pop()
        logger.info(f"[StatusTracker] [{status.upper()}] {job.get('title')} @ {job.get('company')}: {message}")

    @staticmethod
    def get_live_events(limit: int = 50) -> list:
        """Return the most recent live events for the Streamlit dashboard."""
        return _live_events[:limit]

    @staticmethod
    def clear_events():
        """Clear the event bus."""
        _live_events.clear()
