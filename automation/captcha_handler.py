"""
automation/captcha_handler.py
──────────────────────────────
CAPTCHA detection, database event logging, and optional solving
via 2Captcha API. Notifies the Streamlit UI to pause automation.

IMPORTANT: This module NEVER bypasses CAPTCHAs illegally.
  - For automatic solving: optional 2Captcha API (paid service)
  - Default: pause and prompt user to solve manually
"""

import os
import asyncio
import logging
import time
from pathlib import Path

logger = logging.getLogger("auto_apply.captcha")

TWOCAPTCHA_KEY = os.getenv("TWOCAPTCHA_KEY", "")
SCREENSHOTS_DIR = Path("screenshots")

# DOM signatures for CAPTCHA detection
_HCAPTCHA_MARKERS = ["h-captcha", "hcaptcha", "data-hcaptcha-sitekey"]
_RECAPTCHA_MARKERS = ["g-recaptcha", "recaptcha", "data-sitekey"]
_TEXT_CAPTCHA_MARKERS = ["captcha", "security code", "verification code"]


class CaptchaHandler:
    """
    Detects CAPTCHAs on a page, logs them to the database, and
    either pauses for manual solving or uses 2Captcha API.
    """

    # Shared event queue that Streamlit polls
    pending_captchas: list = []

    def __init__(self, user_id: int):
        self.user_id = user_id

    async def check_and_handle(self, page, portal: str, job_id: int = None) -> str:
        """
        Check for CAPTCHAs on the current page.
        Returns:
          'none'    — no CAPTCHA detected
          'solved'  — CAPTCHA was solved (via API)
          'pending' — CAPTCHA needs manual solving
          'failed'  — CAPTCHA handling failed
        """
        captcha_type = await self._detect(page)
        if not captcha_type:
            return "none"

        logger.warning(f"[CaptchaHandler] CAPTCHA detected on {portal}: {captcha_type}")

        # Screenshot the CAPTCHA
        ts = int(time.time())
        screenshot_path = str(SCREENSHOTS_DIR / f"captcha_{portal}_{ts}.png")
        try:
            await page.screenshot(path=screenshot_path)
        except Exception:
            screenshot_path = ""

        # Log to DB
        try:
            from database.db import save_captcha_event
            event_id = save_captcha_event(
                user_id=self.user_id,
                portal=portal,
                job_id=job_id,
                screenshot_path=screenshot_path,
                status="detected",
            )
        except Exception as e:
            logger.error(f"[CaptchaHandler] DB save failed: {e}")
            event_id = None

        # Try 2Captcha API if key present
        if TWOCAPTCHA_KEY and captcha_type == "recaptcha":
            solved = await self._solve_2captcha(page, portal)
            if solved:
                if event_id:
                    try:
                        from database.db import resolve_captcha_event
                        resolve_captcha_event(event_id, "solved")
                    except Exception:
                        pass
                return "solved"

        # Add to pending queue for Streamlit UI
        event = {
            "event_id": event_id,
            "portal": portal,
            "url": page.url,
            "screenshot": screenshot_path,
            "captcha_type": captcha_type,
            "timestamp": ts,
            "status": "pending",
        }
        CaptchaHandler.pending_captchas.append(event)

        # Pause and wait for manual resolution (up to 5 minutes)
        logger.info(f"[CaptchaHandler] Waiting for manual CAPTCHA solve (max 5min)...")
        for _ in range(60):  # 60 x 5s = 5 minutes
            await asyncio.sleep(5)
            ev = next((e for e in CaptchaHandler.pending_captchas if e.get("event_id") == event_id), None)
            if ev and ev.get("status") == "user_solved":
                logger.info(f"[CaptchaHandler] User reported CAPTCHA solved for {portal}")
                CaptchaHandler.pending_captchas.remove(ev)
                return "solved"

        logger.error(f"[CaptchaHandler] CAPTCHA timed out for {portal}")
        return "failed"

    async def _detect(self, page) -> str:
        """Detect CAPTCHA type on the page. Returns type string or empty string."""
        try:
            html = await page.content()
            html_lower = html.lower()
            if any(m in html_lower for m in _HCAPTCHA_MARKERS):
                return "hcaptcha"
            if any(m in html_lower for m in _RECAPTCHA_MARKERS):
                return "recaptcha"
            if any(m in html_lower for m in _TEXT_CAPTCHA_MARKERS):
                # Check if it's actually a CAPTCHA field, not just text
                if await page.locator("input[id*='captcha'], input[name*='captcha']").count() > 0:
                    return "text_captcha"
        except Exception as e:
            logger.warning(f"[CaptchaHandler] Detection error: {e}")
        return ""

    async def _solve_2captcha(self, page, portal: str) -> bool:
        """
        Attempt to solve reCAPTCHA using 2Captcha API.
        This is a legitimate paid solving service.
        """
        try:
            import httpx
            # Get sitekey
            sitekey_el = page.locator("[data-sitekey]").first
            if await sitekey_el.count() == 0:
                return False
            sitekey = await sitekey_el.get_attribute("data-sitekey")
            if not sitekey:
                return False

            logger.info(f"[CaptchaHandler] Submitting to 2Captcha API (sitekey={sitekey[:20]}...)")
            async with httpx.AsyncClient(timeout=120) as client:
                # Step 1: Submit
                resp = await client.post("http://2captcha.com/in.php", data={
                    "key": TWOCAPTCHA_KEY,
                    "method": "userrecaptcha",
                    "googlekey": sitekey,
                    "pageurl": page.url,
                    "json": 1,
                })
                data = resp.json()
                if data.get("status") != 1:
                    logger.error(f"[CaptchaHandler] 2Captcha submit failed: {data}")
                    return False

                captcha_id = data["request"]
                logger.info(f"[CaptchaHandler] 2Captcha job submitted: {captcha_id}")

                # Step 2: Poll for solution
                for _ in range(20):
                    await asyncio.sleep(10)
                    res = await client.get("http://2captcha.com/res.php", params={
                        "key": TWOCAPTCHA_KEY,
                        "action": "get",
                        "id": captcha_id,
                        "json": 1,
                    })
                    res_data = res.json()
                    if res_data.get("status") == 1:
                        token = res_data["request"]
                        # Inject token into page
                        await page.evaluate(f"""
                            document.getElementById('g-recaptcha-response').innerHTML = '{token}';
                        """)
                        logger.info("[CaptchaHandler] 2Captcha solution injected successfully!")
                        return True
                    elif res_data.get("request") != "CAPCHA_NOT_READY":
                        logger.error(f"[CaptchaHandler] 2Captcha error: {res_data}")
                        return False

        except Exception as e:
            logger.error(f"[CaptchaHandler] 2Captcha solving failed: {e}")
        return False

    @classmethod
    def mark_solved(cls, event_id: int):
        """Called from Streamlit UI when user manually solves a CAPTCHA."""
        for ev in cls.pending_captchas:
            if ev.get("event_id") == event_id:
                ev["status"] = "user_solved"
                try:
                    from database.db import resolve_captcha_event
                    resolve_captcha_event(event_id, "solved")
                except Exception:
                    pass
                return True
        return False

    @classmethod
    def get_pending(cls) -> list:
        """Return all pending CAPTCHAs for the Streamlit UI."""
        return [e for e in cls.pending_captchas if e.get("status") == "pending"]
