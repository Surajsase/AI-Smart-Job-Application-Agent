"""
automation/login_manager.py
────────────────────────────
Portal-specific login automation.
Handles cookie reuse, auto re-login, and login failure detection.

Supported portals:
  - Naukri.com
  - LinkedIn Jobs
  - Internshala
  - Foundit.in
  - Cutshort.io
"""

import os
import asyncio
import logging
from typing import Optional

from .browser_manager import BrowserManager

logger = logging.getLogger("auto_apply.login")


class LoginManager:
    """
    Manages authenticated sessions for each job portal.
    Loads credentials from environment variables and persists cookies.
    """

    PORTAL_CONFIG = {
        "naukri": {
            "login_url": "https://www.naukri.com/nlogin/login",
            "email_selector": "#usernameField",
            "password_selector": "#passwordField",
            "submit_selector": "button[type='submit']",
            "success_indicator": ".nI-gNb-drawer",
            "env_email": "NAUKRI_EMAIL",
            "env_password": "NAUKRI_PASSWORD",
        },
        "linkedin": {
            "login_url": "https://www.linkedin.com/login",
            "email_selector": "#username",
            "password_selector": "#password",
            "submit_selector": ".login__form_action_container button",
            "success_indicator": ".global-nav",
            "env_email": "LINKEDIN_EMAIL",
            "env_password": "LINKEDIN_PASSWORD",
        },
        "internshala": {
            "login_url": "https://internshala.com/login/user",
            "email_selector": "#email",
            "password_selector": "#password",
            "submit_selector": "#login_submit",
            "success_indicator": ".profile-bar",
            "env_email": "INTERNSHALA_EMAIL",
            "env_password": "INTERNSHALA_PASSWORD",
        },
        "foundit": {
            "login_url": "https://www.foundit.in/login",
            "email_selector": "input[name='email']",
            "password_selector": "input[name='password']",
            "submit_selector": "button[type='submit']",
            "success_indicator": ".user-menu",
            "env_email": "FOUNDIT_EMAIL",
            "env_password": "FOUNDIT_PASSWORD",
        },
        "cutshort": {
            "login_url": "https://cutshort.io/login",
            "email_selector": "input[type='email']",
            "password_selector": "input[type='password']",
            "submit_selector": "button[type='submit']",
            "success_indicator": ".user-avatar",
            "env_email": "CUTSHORT_EMAIL",
            "env_password": "CUTSHORT_PASSWORD",
        },
    }

    def __init__(self, browser_manager: BrowserManager):
        self.bm = browser_manager
        self._logged_in: set = set()

    def get_credentials(self, portal: str) -> tuple[str, str]:
        """Load credentials from environment. Raises if not configured."""
        cfg = self.PORTAL_CONFIG.get(portal, {})
        email = os.getenv(cfg.get("env_email", ""), "")
        password = os.getenv(cfg.get("env_password", ""), "")
        if not email or not password:
            raise ValueError(
                f"[LoginManager] Credentials for '{portal}' not found. "
                f"Set {cfg.get('env_email')} and {cfg.get('env_password')} in .env"
            )
        return email, password

    async def ensure_logged_in(self, portal: str) -> bool:
        """Returns True if session is authenticated. Triggers login if not."""
        # Normalize portal name (e.g. 'linkedin (api)' -> 'linkedin')
        base_portal = portal.split("(")[0].strip().lower()
        if base_portal == "linkedin jobs":
            base_portal = "linkedin"

        if base_portal not in self.PORTAL_CONFIG:
            logger.warning(f"[LoginManager] Portal {base_portal} not configured for login. Assuming logged in.")
            self._logged_in.add(portal)
            return True

        if portal in self._logged_in:
            return True

        # Check existing browser context cookie state
        page = await self.bm.new_page(portal)
        cfg = self.PORTAL_CONFIG.get(base_portal)
        if not cfg:
            logger.error(f"[LoginManager] Unknown portal: {portal}")
            await page.close()
            return False

        try:
            # Check if cookie session is still valid
            logger.info(f"[LoginManager] Verifying session for {portal}...")
            await page.goto(cfg["login_url"].replace("/login", "").replace("/nlogin/login", ""), wait_until="domcontentloaded", timeout=20000)
            await BrowserManager.random_pause(1.5, 2.5)

            if await page.locator(cfg["success_indicator"]).count() > 0:
                logger.info(f"[LoginManager] Session already active for {portal}")
                self._logged_in.add(portal)
                await page.close()
                return True

            # Session expired - do fresh login
            return await self._do_login(page, portal)

        except Exception as e:
            logger.error(f"[LoginManager] Session check failed for {portal}: {e}")
            try:
                return await self._do_login(page, portal)
            except Exception as e2:
                logger.error(f"[LoginManager] Login attempt failed for {portal}: {e2}")
                await page.close()
                return False

    async def _do_login(self, page, portal: str) -> bool:
        """Perform fresh login for a portal."""
        base_portal = portal.split("(")[0].strip().lower()
        if base_portal == "linkedin jobs":
            base_portal = "linkedin"
        cfg = self.PORTAL_CONFIG[base_portal]
        try:
            email, password = self.get_credentials(base_portal)
        except ValueError as e:
            logger.error(str(e))
            await page.close()
            return False

        try:
            logger.info(f"[LoginManager] Logging into {portal}...")
            await page.goto(cfg["login_url"], wait_until="domcontentloaded", timeout=25000)
            await BrowserManager.random_pause(1.0, 2.0)

            # Fill email
            await BrowserManager.human_type(page, cfg["email_selector"], email)
            await BrowserManager.random_pause(0.5, 1.0)

            # Fill password
            await BrowserManager.human_type(page, cfg["password_selector"], password)
            await BrowserManager.random_pause(0.5, 1.2)

            # Screenshot before submit
            await BrowserManager.take_screenshot(page, f"login_{portal}_pre")

            # Click submit
            await page.locator(cfg["submit_selector"]).click()
            await page.wait_for_load_state("networkidle", timeout=15000)
            await BrowserManager.random_pause(2.0, 3.0)

            # Verify success
            if await page.locator(cfg["success_indicator"]).count() > 0:
                logger.info(f"[LoginManager] Successfully logged into {portal}")
                await self.bm.save_cookies(portal)
                self._logged_in.add(portal)
                await page.close()
                return True
            else:
                logger.warning(f"[LoginManager] Login may have failed for {portal}. "
                               f"URL={page.url}")
                await BrowserManager.take_screenshot(page, f"login_{portal}_failed")
                await page.close()
                return False

        except Exception as e:
            logger.error(f"[LoginManager] Login error for {portal}: {e}")
            try:
                await BrowserManager.take_screenshot(page, f"login_{portal}_error")
                await page.close()
            except Exception:
                pass
            return False

    def reset_session(self, portal: str):
        """Force re-login on next attempt by clearing cached state."""
        self._logged_in.discard(portal)

    @staticmethod
    def available_portals() -> list[str]:
        """Return list of supported portals with configured credentials."""
        available = []
        for portal, cfg in LoginManager.PORTAL_CONFIG.items():
            if os.getenv(cfg.get("env_email", ""), "") and os.getenv(cfg.get("env_password", ""), ""):
                available.append(portal)
        return available
