"""
automation/auto_apply.py
─────────────────────────
Main orchestrator for the Real AI Auto Apply System.

Flow:
  1. Load pending high-match jobs from DB
  2. Filter by match_score threshold, location, salary
  3. Group by portal
  4. Log in to each portal
  5. Sequentially apply to jobs in async queue
  6. Track status, screenshots, and DB logs

Thread-safe: designed to run in a background asyncio thread
triggered from Streamlit without blocking the UI.
"""

import os
import asyncio
import logging
import json
import time
from typing import Optional

from .browser_manager import BrowserManager
from .login_manager import LoginManager
from .form_filler import FormFiller
from .captcha_handler import CaptchaHandler
from .resume_selector import select_best_resume, get_available_resumes
from .status_tracker import StatusTracker
from .job_apply_workflow import apply_to_job, RESULT_APPLIED, RESULT_FAILED, RESULT_CAPTCHA, RESULT_SKIPPED

logger = logging.getLogger("auto_apply")

# Shared session state — read from Streamlit
_session: dict = {
    "running": False,
    "stop_requested": False,
    "stats": {
        "applied": 0,
        "failed": 0,
        "skipped": 0,
        "captcha": 0,
        "total": 0,
    },
}


def get_session_state() -> dict:
    """Return the current session state for Streamlit polling."""
    return _session.copy()


def request_stop():
    """Signal the running session to stop gracefully."""
    _session["stop_requested"] = True
    logger.info("[AutoApply] Stop requested by user.")


class AutoApplyOrchestrator:
    """
    Main orchestrator: loads jobs, decides which to apply to,
    manages browser sessions, and drives the full apply workflow.
    """

    def __init__(
        self,
        user_id: int,
        user_profile: dict,
        match_threshold: float = 0.60,
        portals: list[str] = None,
        max_concurrent: int = 1,
        headless: bool = True,
        resume_override: str = None,
    ):
        self.user_id = user_id
        self.user = user_profile
        self.threshold = match_threshold
        self.portals = [p.lower() for p in (portals or [])]
        self.max_concurrent = max(1, min(max_concurrent, 5))
        self.headless = headless
        self.resume_override = resume_override

        self.bm = BrowserManager(headless=headless, max_contexts=self.max_concurrent)
        self.login_mgr = LoginManager(self.bm)
        self.tracker = StatusTracker(user_id)
        self.captcha = CaptchaHandler(user_id)
        self.filler = FormFiller(self.bm, user_profile)

    async def run(self, job_ids: list[int] = None, limit: int = 20) -> dict:
        """
        Main entry point. Loads and applies to jobs.
        Returns a summary stats dict.
        """
        global _session
        _session["running"] = True
        _session["stop_requested"] = False
        _session["stats"] = {"applied": 0, "failed": 0, "skipped": 0, "captcha": 0, "total": 0}

        stats = _session["stats"]

        try:
            # Load jobs to apply
            jobs = self._load_jobs(job_ids, limit)
            if not jobs:
                logger.info("[AutoApply] No qualifying jobs found.")
                return stats

            logger.info(f"[AutoApply] Starting session: {len(jobs)} jobs to apply to.")
            await self.bm.start()

            # Log in to all required portals
            needed_portals = set(j.get("source", "").lower() for j in jobs if j.get("source"))
            if self.portals:
                needed_portals = needed_portals.intersection(set(self.portals))

            for portal in needed_portals:
                if _session["stop_requested"]:
                    break
                logged_in = await self.login_mgr.ensure_logged_in(portal)
                if not logged_in:
                    logger.warning(f"[AutoApply] Could not log into {portal} — skipping its jobs.")

            # Apply queue
            queue = asyncio.Queue()
            for job in jobs:
                await queue.put(job)

            workers = [self._worker(queue, stats) for _ in range(self.max_concurrent)]
            await asyncio.gather(*workers)

        except Exception as e:
            logger.error(f"[AutoApply] Session error: {e}")
        finally:
            await self.bm.stop()
            _session["running"] = False
            logger.info(f"[AutoApply] Session complete. Stats: {stats}")

        return stats

    async def _worker(self, queue: asyncio.Queue, stats: dict):
        """Worker coroutine: processes jobs from the queue."""
        while not queue.empty() and not _session["stop_requested"]:
            try:
                job = queue.get_nowait()
            except asyncio.QueueEmpty:
                break

            stats["total"] += 1
            portal = (job.get("source") or "").lower()

            # Smart apply decision
            skip_reason = self._should_skip(job)
            if skip_reason:
                log_id = self.tracker.start_apply(job, portal, "")
                self.tracker.skipped(log_id, job, skip_reason)
                stats["skipped"] += 1
                continue

            # Select best resume
            resume_path = select_best_resume(job, override=self.resume_override)
            if not resume_path:
                logger.warning(f"[AutoApply] No resume found — skipping {job.get('title')}")
                stats["skipped"] += 1
                continue

            log_id = self.tracker.start_apply(job, portal, resume_path)

            # Check if portal is logged in
            if portal not in self.login_mgr._logged_in:
                self.tracker.failed(log_id, job, f"Not logged into {portal}")
                stats["failed"] += 1
                continue

            # Open page and apply
            page = None
            try:
                page = await self.bm.new_page(portal)
                # Pass resume path to form filler
                self.filler.ai.user = self.user  # Refresh user context
                result, screenshot = await apply_to_job(
                    portal=portal,
                    page=page,
                    job=job,
                    filler=self.filler,
                    captcha=self.captcha,
                )

                if result == RESULT_APPLIED:
                    self.tracker.applied(log_id, job, screenshot)
                    stats["applied"] += 1
                    # Also update the Application row status
                    try:
                        from database.db import update_application_status
                        if job.get("app_id"):
                            update_application_status(job["app_id"], "applied")
                    except Exception:
                        pass
                elif result == RESULT_CAPTCHA:
                    self.tracker.captcha_required(log_id, job)
                    stats["captcha"] += 1
                else:
                    self.tracker.failed(log_id, job, result, screenshot)
                    stats["failed"] += 1

            except Exception as e:
                logger.error(f"[AutoApply] Worker error for {job.get('title')}: {e}")
                try:
                    screenshot = await BrowserManager.take_screenshot(page, f"error_{job.get('id', '')}") if page else ""
                except Exception:
                    screenshot = ""
                self.tracker.failed(log_id, job, str(e), screenshot)
                stats["failed"] += 1
            finally:
                if page:
                    try:
                        await page.close()
                    except Exception:
                        pass

            # Polite delay between applications
            await asyncio.sleep(2.0)

    def _load_jobs(self, job_ids: list[int] = None, limit: int = 20) -> list[dict]:
        """Load jobs from the database, filtering by threshold and portals."""
        try:
            from database.db import get_top_matches
            matches = get_top_matches(self.user_id, limit=200)
            jobs = []
            for m in matches:
                if m.get("match_score", 0) < self.threshold:
                    continue
                if m.get("status") in ("applied", "offer", "interview"):
                    continue
                source = (m.get("source") or "").lower()
                if self.portals and source not in self.portals:
                    continue
                if job_ids and m.get("job_id") not in job_ids:
                    continue
                jobs.append({
                    "id": m.get("job_id"),
                    "app_id": m.get("app_id"),
                    "title": m.get("title"),
                    "company": m.get("company"),
                    "location": m.get("location"),
                    "source": m.get("source"),
                    "link": m.get("link"),
                    "description": m.get("description"),
                    "required_skills": m.get("required_skills", []),
                    "match_score": m.get("match_score", 0),
                })
            jobs.sort(key=lambda x: x["match_score"], reverse=True)
            return jobs[:limit]
        except Exception as e:
            logger.error(f"[AutoApply] Load jobs error: {e}")
            return []

    def _should_skip(self, job: dict) -> Optional[str]:
        """
        Decide whether to skip a job. Returns None to proceed, or a reason string to skip.
        """
        score = job.get("match_score", 0)
        if score < self.threshold:
            return f"Match score {score:.0%} below threshold {self.threshold:.0%}"
        if not job.get("link"):
            return "No direct apply link"
        portal = (job.get("source") or "").lower()
        if self.portals and portal not in self.portals:
            return f"Portal '{portal}' not in selected portals"
        return None


def run_auto_apply_session(
    user_id: int,
    user_profile: dict,
    match_threshold: float = 0.60,
    portals: list[str] = None,
    job_ids: list[int] = None,
    headless: bool = True,
    resume_override: str = None,
    limit: int = 20,
) -> dict:
    """
    Synchronous wrapper for use with Streamlit background threads.
    Runs the async orchestrator in a new event loop.
    """
    logging.basicConfig(level=logging.INFO)
    orchestrator = AutoApplyOrchestrator(
        user_id=user_id,
        user_profile=user_profile,
        match_threshold=match_threshold,
        portals=portals,
        headless=headless,
        resume_override=resume_override,
    )
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        stats = loop.run_until_complete(orchestrator.run(job_ids=job_ids, limit=limit))
    finally:
        loop.close()
    return stats
