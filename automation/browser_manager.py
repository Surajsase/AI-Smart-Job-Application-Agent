"""
automation/browser_manager.py
──────────────────────────────
Production-grade Playwright browser pool with human-like behaviour,
stealth anti-detection measures, and cookie persistence.
"""

import os
import json
import asyncio
import random
import time
from pathlib import Path
from typing import Optional, Dict, Any

import logging
logger = logging.getLogger("auto_apply.browser")

SESSIONS_DIR = Path("playwright_sessions")
SESSIONS_DIR.mkdir(exist_ok=True)

SCREENSHOTS_DIR = Path("screenshots")
SCREENSHOTS_DIR.mkdir(exist_ok=True)

# Env config
HEADLESS = os.getenv("AUTO_APPLY_HEADLESS", "true").lower() == "true"

# Common stealth User-Agents
_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]


class BrowserManager:
    """
    Manages a pool of Playwright browser contexts with stealth configuration,
    cookie persistence, and human-like interaction helpers.
    """

    def __init__(self, headless: bool = HEADLESS, max_contexts: int = 3):
        self.headless = headless
        self.max_contexts = max_contexts
        self._playwright = None
        self._browser = None
        self._contexts: Dict[str, Any] = {}  # portal -> context

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def start(self):
        """Launch the browser."""
        try:
            from playwright.async_api import async_playwright
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=self.headless,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-infobars",
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--window-size=1280,900",
                    "--start-maximized",
                ],
            )
            logger.info(f"[BrowserManager] Browser launched (headless={self.headless})")
        except ImportError:
            raise RuntimeError(
                "Playwright is not installed. Run: pip install playwright && playwright install chromium"
            )

    async def stop(self):
        """Close all contexts and browser."""
        for ctx in self._contexts.values():
            try:
                await ctx.close()
            except Exception:
                pass
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("[BrowserManager] Browser closed.")

    # ── Context creation ──────────────────────────────────────────────────────

    async def get_context(self, portal: str):
        """
        Get or create a browser context for a portal.
        Loads saved cookies if available to reuse sessions.
        """
        if portal in self._contexts:
            return self._contexts[portal]

        ua = random.choice(_USER_AGENTS)
        context = await self._browser.new_context(
            user_agent=ua,
            viewport={"width": 1280, "height": 900},
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            java_script_enabled=True,
            extra_http_headers={
                "Accept-Language": "en-IN,en;q=0.9",
                "Accept-Encoding": "gzip, deflate, br",
            },
        )

        # Apply stealth overrides
        await self._apply_stealth(context)

        # Load saved cookies
        cookie_path = SESSIONS_DIR / f"{portal}_cookies.json"
        if cookie_path.exists():
            try:
                cookies = json.loads(cookie_path.read_text())
                await context.add_cookies(cookies)
                logger.info(f"[BrowserManager] Loaded saved cookies for {portal}")
            except Exception as e:
                logger.warning(f"[BrowserManager] Could not load cookies for {portal}: {e}")

        self._contexts[portal] = context
        return context

    async def save_cookies(self, portal: str):
        """Persist cookies for a portal to disk."""
        if portal not in self._contexts:
            return
        try:
            cookies = await self._contexts[portal].cookies()
            cookie_path = SESSIONS_DIR / f"{portal}_cookies.json"
            cookie_path.write_text(json.dumps(cookies, indent=2))
            logger.info(f"[BrowserManager] Saved {len(cookies)} cookies for {portal}")
        except Exception as e:
            logger.warning(f"[BrowserManager] Could not save cookies for {portal}: {e}")

    async def new_page(self, portal: str):
        """Open a new page within the portal's context."""
        context = await self.get_context(portal)
        page = await context.new_page()
        # Block heavy analytics/ads to be faster and less detectable
        await page.route("**/*", self._block_unwanted)
        return page

    # ── Stealth ───────────────────────────────────────────────────────────────

    async def _apply_stealth(self, context):
        """Inject stealth JS overrides to hide Playwright fingerprints."""
        stealth_js = """
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
        Object.defineProperty(navigator, 'languages', { get: () => ['en-IN', 'en-US', 'en'] });
        window.chrome = { runtime: {} };
        Object.defineProperty(navigator, 'platform', { get: () => 'Win32' });
        delete navigator.__proto__.webdriver;
        """
        await context.add_init_script(stealth_js)

        # Try playwright-stealth if available
        try:
            from playwright_stealth import stealth_async
            page = await context.new_page()
            await stealth_async(page)
            await page.close()
        except ImportError:
            pass

    async def _block_unwanted(self, route, request):
        """Block ads, analytics, and tracking requests."""
        blocked = ["doubleclick.net", "google-analytics.com", "hotjar.com", "ads."]
        if any(b in request.url for b in blocked):
            await route.abort()
        else:
            await route.continue_()

    # ── Human-like helpers ────────────────────────────────────────────────────

    @staticmethod
    async def human_type(page, selector: str, text: str, delay_range=(60, 180)):
        """Type text with random per-keystroke delays to simulate humans."""
        element = page.locator(selector).first
        await element.click()
        await asyncio.sleep(random.uniform(0.3, 0.7))
        # Clear existing content
        await element.select_text()
        await page.keyboard.press("Backspace")
        for char in text:
            await page.keyboard.type(char)
            await asyncio.sleep(random.uniform(*delay_range) / 1000)
        await asyncio.sleep(random.uniform(0.2, 0.5))

    @staticmethod
    async def human_scroll(page, steps: int = 3):
        """Scroll down the page in natural increments."""
        for _ in range(steps):
            await page.mouse.wheel(0, random.randint(200, 500))
            await asyncio.sleep(random.uniform(0.4, 1.0))

    @staticmethod
    async def random_pause(min_s: float = 1.0, max_s: float = 3.0):
        """Random pause between actions."""
        await asyncio.sleep(random.uniform(min_s, max_s))

    @staticmethod
    async def take_screenshot(page, name: str) -> str:
        """Take a screenshot and save it. Returns the file path."""
        ts = int(time.time())
        path = str(SCREENSHOTS_DIR / f"{name}_{ts}.png")
        await page.screenshot(path=path, full_page=False)
        logger.info(f"[BrowserManager] Screenshot saved: {path}")
        return path
