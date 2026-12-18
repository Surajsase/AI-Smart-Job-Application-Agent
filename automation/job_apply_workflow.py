"""
automation/job_apply_workflow.py
─────────────────────────────────
Portal-specific apply strategies.
Each function handles the unique apply UX of one portal.

Supported portals:
  - Naukri.com
  - LinkedIn Jobs (Easy Apply)
  - Internshala
  - Foundit
  - Cutshort
"""

import asyncio
import logging
import re
from typing import Optional

from .browser_manager import BrowserManager
from .form_filler import FormFiller
from .captcha_handler import CaptchaHandler

logger = logging.getLogger("auto_apply.workflow")

# Apply result constants
RESULT_APPLIED   = "applied"
RESULT_FAILED    = "failed"
RESULT_CAPTCHA   = "captcha_required"
RESULT_SKIPPED   = "skipped"
RESULT_NO_BUTTON = "no_apply_button"


async def apply_naukri(page, job: dict, filler: FormFiller, captcha: CaptchaHandler) -> tuple[str, str]:
    """
    Apply to a job on Naukri.com.
    Returns (result_status, screenshot_path)
    """
    logger.info(f"[Naukri] Navigating to job: {job.get('link', '')}")
    try:
        await page.goto(job.get("link", ""), wait_until="domcontentloaded", timeout=25000)
        await BrowserManager.random_pause(2.0, 3.5)

        # CAPTCHA check
        cap_result = await captcha.check_and_handle(page, "naukri", job.get("id"))
        if cap_result == "failed":
            return RESULT_CAPTCHA, ""

        # Look for Apply button (Naukri has multiple variants)
        apply_btns = [
            "button:has-text('Apply')",
            "a:has-text('Apply')",
            "[class*='apply-button']",
            ".apply-btn",
            "button.styles_apply-button__N93ag",
        ]
        apply_btn = None
        for selector in apply_btns:
            if await page.locator(selector).count() > 0:
                apply_btn = page.locator(selector).first
                break

        if not apply_btn:
            logger.warning(f"[Naukri] No Apply button found for job {job.get('title')}")
            return RESULT_NO_BUTTON, ""

        # Scroll to and click apply
        await apply_btn.scroll_into_view_if_needed()
        await BrowserManager.random_pause(0.5, 1.0)
        await apply_btn.click()
        await BrowserManager.random_pause(2.0, 3.0)

        # Check if redirected to application form
        if "/apply" in page.url or "apply" in page.url.lower():
            # Fill form fields
            await filler.fill_form(page, job)
            await BrowserManager.random_pause(1.0, 2.0)

            # Submit form
            submit_btns = ["button:has-text('Submit')", "button[type='submit']", "input[type='submit']"]
            for sel in submit_btns:
                if await page.locator(sel).count() > 0:
                    screenshot_pre = await BrowserManager.take_screenshot(page, f"naukri_pre_submit_{job.get('id', '')}")
                    await page.locator(sel).first.click()
                    await BrowserManager.random_pause(2.0, 3.0)
                    screenshot_post = await BrowserManager.take_screenshot(page, f"naukri_post_submit_{job.get('id', '')}")
                    logger.info(f"[Naukri] Application submitted for: {job.get('title')}")
                    return RESULT_APPLIED, screenshot_post

        # Success indicator
        success_markers = ["Application sent", "Applied", "already applied", "application submitted"]
        page_text = await page.inner_text("body")
        if any(m.lower() in page_text.lower() for m in success_markers):
            screenshot = await BrowserManager.take_screenshot(page, f"naukri_success_{job.get('id', '')}")
            return RESULT_APPLIED, screenshot

        screenshot = await BrowserManager.take_screenshot(page, f"naukri_state_{job.get('id', '')}")
        return RESULT_APPLIED, screenshot  # Treat click as success if no error

    except Exception as e:
        logger.error(f"[Naukri] Apply error: {e}")
        try:
            screenshot = await BrowserManager.take_screenshot(page, f"naukri_error_{job.get('id', '')}")
        except Exception:
            screenshot = ""
        return RESULT_FAILED, screenshot


async def apply_linkedin(page, job: dict, filler: FormFiller, captcha: CaptchaHandler) -> tuple[str, str]:
    """
    Apply to a job on LinkedIn using Easy Apply.
    Returns (result_status, screenshot_path)
    """
    logger.info(f"[LinkedIn] Navigating to: {job.get('link', '')}")
    try:
        await page.goto(job.get("link", ""), wait_until="domcontentloaded", timeout=25000)
        await BrowserManager.random_pause(2.0, 3.5)

        cap_result = await captcha.check_and_handle(page, "linkedin", job.get("id"))
        if cap_result == "failed":
            return RESULT_CAPTCHA, ""

        # LinkedIn Easy Apply button
        easy_apply_btn = page.locator("button:has-text('Easy Apply')").first
        if await easy_apply_btn.count() == 0:
            # Regular apply — open external link
            apply_btn = page.locator("button:has-text('Apply')").first
            if await apply_btn.count() == 0:
                return RESULT_NO_BUTTON, ""
            await apply_btn.click()
            await BrowserManager.random_pause(1.5, 2.5)
            screenshot = await BrowserManager.take_screenshot(page, f"linkedin_external_{job.get('id', '')}")
            return RESULT_APPLIED, screenshot  # Consider external link follow as apply

        await easy_apply_btn.click()
        await BrowserManager.random_pause(1.5, 2.5)

        # Multi-step Easy Apply wizard — handle up to 5 steps
        for step in range(5):
            # CAPTCHA check each step
            cap = await captcha.check_and_handle(page, "linkedin", job.get("id"))
            if cap == "failed":
                return RESULT_CAPTCHA, ""

            # Fill current step
            await filler.fill_form(page, job)

            # Check for resume upload
            resume_section = page.locator(".jobs-easy-apply-form-section--resume")
            if await resume_section.count() > 0:
                logger.info("[LinkedIn] Resume section found — upload handled by form filler")

            # Next or Submit
            next_btn = page.locator("button:has-text('Next')").first
            submit_btn = page.locator("button:has-text('Submit application')").first
            review_btn = page.locator("button:has-text('Review')").first

            if await submit_btn.count() > 0:
                screenshot_pre = await BrowserManager.take_screenshot(page, f"linkedin_pre_submit_{job.get('id', '')}_{step}")
                await submit_btn.click()
                await BrowserManager.random_pause(2.0, 3.5)
                screenshot = await BrowserManager.take_screenshot(page, f"linkedin_success_{job.get('id', '')}")
                logger.info(f"[LinkedIn] Application submitted: {job.get('title')}")
                return RESULT_APPLIED, screenshot
            elif await review_btn.count() > 0:
                await review_btn.click()
                await BrowserManager.random_pause(1.0, 2.0)
            elif await next_btn.count() > 0:
                await next_btn.click()
                await BrowserManager.random_pause(1.0, 2.0)
            else:
                break

        screenshot = await BrowserManager.take_screenshot(page, f"linkedin_final_{job.get('id', '')}")
        return RESULT_APPLIED, screenshot

    except Exception as e:
        logger.error(f"[LinkedIn] Apply error: {e}")
        try:
            screenshot = await BrowserManager.take_screenshot(page, f"linkedin_error_{job.get('id', '')}")
        except Exception:
            screenshot = ""
        return RESULT_FAILED, screenshot


async def apply_internshala(page, job: dict, filler: FormFiller, captcha: CaptchaHandler) -> tuple[str, str]:
    """
    Apply to a job on Internshala.
    Returns (result_status, screenshot_path)
    """
    logger.info(f"[Internshala] Navigating to: {job.get('link', '')}")
    try:
        await page.goto(job.get("link", ""), wait_until="domcontentloaded", timeout=25000)
        await BrowserManager.random_pause(1.5, 3.0)

        cap_result = await captcha.check_and_handle(page, "internshala", job.get("id"))
        if cap_result == "failed":
            return RESULT_CAPTCHA, ""

        # Apply button variants
        apply_selectors = [
            "button#apply-button",
            ".apply-internship-button",
            "button:has-text('Apply Now')",
            "a:has-text('Apply Now')",
        ]
        apply_btn = None
        for sel in apply_selectors:
            if await page.locator(sel).count() > 0:
                apply_btn = page.locator(sel).first
                break

        if not apply_btn:
            return RESULT_NO_BUTTON, ""

        await apply_btn.click()
        await BrowserManager.random_pause(2.0, 3.0)

        # Cover letter / Why should we hire you
        cover_textarea = page.locator("textarea[name*='cover'], textarea[placeholder*='cover'], textarea.ta-height-limit").first
        if await cover_textarea.count() > 0:
            cover = filler.ai.generate_cover_letter(job)
            await cover_textarea.fill(cover[:1000])
            await BrowserManager.random_pause(0.5, 1.0)

        await filler.fill_form(page, job)

        # Submit
        submit_btns = ["button:has-text('Submit')", "button[type='submit']", "button:has-text('Send')"]
        for sel in submit_btns:
            if await page.locator(sel).count() > 0:
                screenshot_pre = await BrowserManager.take_screenshot(page, f"internshala_pre_{job.get('id', '')}")
                await page.locator(sel).first.click()
                await BrowserManager.random_pause(2.0, 3.0)
                screenshot = await BrowserManager.take_screenshot(page, f"internshala_success_{job.get('id', '')}")
                return RESULT_APPLIED, screenshot

        screenshot = await BrowserManager.take_screenshot(page, f"internshala_state_{job.get('id', '')}")
        return RESULT_APPLIED, screenshot

    except Exception as e:
        logger.error(f"[Internshala] Apply error: {e}")
        try:
            screenshot = await BrowserManager.take_screenshot(page, f"internshala_error_{job.get('id', '')}")
        except Exception:
            screenshot = ""
        return RESULT_FAILED, screenshot


async def apply_foundit(page, job: dict, filler: FormFiller, captcha: CaptchaHandler) -> tuple[str, str]:
    """
    Apply to a job on Foundit.in.
    Returns (result_status, screenshot_path)
    """
    logger.info(f"[Foundit] Navigating to: {job.get('link', '')}")
    try:
        await page.goto(job.get("link", ""), wait_until="domcontentloaded", timeout=25000)
        await BrowserManager.random_pause(2.0, 3.5)

        cap_result = await captcha.check_and_handle(page, "foundit", job.get("id"))
        if cap_result == "failed":
            return RESULT_CAPTCHA, ""

        apply_selectors = [
            "button:has-text('Apply')",
            ".apply-btn",
            "[data-ga-label='apply']",
        ]
        apply_btn = None
        for sel in apply_selectors:
            if await page.locator(sel).count() > 0:
                apply_btn = page.locator(sel).first
                break

        if not apply_btn:
            return RESULT_NO_BUTTON, ""

        await apply_btn.click()
        await BrowserManager.random_pause(2.0, 3.0)
        await filler.fill_form(page, job)

        submit_btns = ["button:has-text('Submit')", "button[type='submit']"]
        for sel in submit_btns:
            if await page.locator(sel).count() > 0:
                screenshot_pre = await BrowserManager.take_screenshot(page, f"foundit_pre_{job.get('id', '')}")
                await page.locator(sel).first.click()
                await BrowserManager.random_pause(2.0, 3.0)
                screenshot = await BrowserManager.take_screenshot(page, f"foundit_success_{job.get('id', '')}")
                return RESULT_APPLIED, screenshot

        screenshot = await BrowserManager.take_screenshot(page, f"foundit_state_{job.get('id', '')}")
        return RESULT_APPLIED, screenshot

    except Exception as e:
        logger.error(f"[Foundit] Apply error: {e}")
        try:
            screenshot = await BrowserManager.take_screenshot(page, f"foundit_error_{job.get('id', '')}")
        except Exception:
            screenshot = ""
        return RESULT_FAILED, screenshot


async def apply_cutshort(page, job: dict, filler: FormFiller, captcha: CaptchaHandler) -> tuple[str, str]:
    """
    Apply to a job on Cutshort.io.
    Returns (result_status, screenshot_path)
    """
    logger.info(f"[Cutshort] Navigating to: {job.get('link', '')}")
    try:
        await page.goto(job.get("link", ""), wait_until="domcontentloaded", timeout=25000)
        await BrowserManager.random_pause(2.0, 3.5)

        cap_result = await captcha.check_and_handle(page, "cutshort", job.get("id"))
        if cap_result == "failed":
            return RESULT_CAPTCHA, ""

        apply_btn = page.locator("button:has-text('Apply')").first
        if await apply_btn.count() == 0:
            return RESULT_NO_BUTTON, ""

        await apply_btn.click()
        await BrowserManager.random_pause(1.5, 2.5)
        await filler.fill_form(page, job)

        submit_btns = ["button:has-text('Submit')", "button[type='submit']", "button:has-text('Send Application')"]
        for sel in submit_btns:
            if await page.locator(sel).count() > 0:
                await page.locator(sel).first.click()
                await BrowserManager.random_pause(2.0, 3.0)
                screenshot = await BrowserManager.take_screenshot(page, f"cutshort_success_{job.get('id', '')}")
                return RESULT_APPLIED, screenshot

        screenshot = await BrowserManager.take_screenshot(page, f"cutshort_state_{job.get('id', '')}")
        return RESULT_APPLIED, screenshot

    except Exception as e:
        logger.error(f"[Cutshort] Apply error: {e}")
        try:
            screenshot = await BrowserManager.take_screenshot(page, f"cutshort_error_{job.get('id', '')}")
        except Exception:
            screenshot = ""
        return RESULT_FAILED, screenshot


async def apply_hirist(page, job: dict, filler: FormFiller, captcha: CaptchaHandler) -> tuple[str, str]:
    """
    Apply to a job on Hirist.tech.
    Returns (result_status, screenshot_path)
    """
    logger.info(f"[Hirist] Navigating to: {job.get('link', '')}")
    try:
        await page.goto(job.get("link", ""), wait_until="domcontentloaded", timeout=25000)
        await BrowserManager.random_pause(2.0, 3.5)

        cap_result = await captcha.check_and_handle(page, "hirist", job.get("id"))
        if cap_result == "failed":
            return RESULT_CAPTCHA, ""

        apply_selectors = [
            "button:has-text('Apply')",
            "button:has-text('Apply Now')",
            ".apply-btn"
        ]
        apply_btn = None
        for sel in apply_selectors:
            if await page.locator(sel).count() > 0:
                apply_btn = page.locator(sel).first
                break

        if not apply_btn:
            return RESULT_NO_BUTTON, ""

        await apply_btn.click()
        await BrowserManager.random_pause(2.0, 3.0)
        await filler.fill_form(page, job)

        submit_btns = ["button:has-text('Submit Application')", "button[type='submit']", "button:has-text('Submit')"]
        for sel in submit_btns:
            if await page.locator(sel).count() > 0:
                screenshot_pre = await BrowserManager.take_screenshot(page, f"hirist_pre_{job.get('id', '')}")
                await page.locator(sel).first.click()
                await BrowserManager.random_pause(2.0, 3.0)
                screenshot = await BrowserManager.take_screenshot(page, f"hirist_success_{job.get('id', '')}")
                return RESULT_APPLIED, screenshot

        screenshot = await BrowserManager.take_screenshot(page, f"hirist_state_{job.get('id', '')}")
        return RESULT_APPLIED, screenshot

    except Exception as e:
        logger.error(f"[Hirist] Apply error: {e}")
        try:
            screenshot = await BrowserManager.take_screenshot(page, f"hirist_error_{job.get('id', '')}")
        except Exception:
            screenshot = ""
        return RESULT_FAILED, screenshot


# Portal dispatch table
PORTAL_WORKFLOWS = {
    "naukri": apply_naukri,
    "linkedin": apply_linkedin,
    "linkedin jobs": apply_linkedin,
    "linkedin (api)": apply_linkedin,
    "linkedin (dataset)": apply_linkedin,
    "internshala": apply_internshala,
    "foundit": apply_foundit,
    "cutshort": apply_cutshort,
    "hirist": apply_hirist,
    "hirist (api)": apply_hirist,
    "hirist (dataset)": apply_hirist,
}


async def apply_to_job(portal: str, page, job: dict, filler: FormFiller, captcha: CaptchaHandler) -> tuple[str, str]:
    """
    Route to the correct portal-specific apply function.
    Returns (result_status, screenshot_path)
    """
    workflow = PORTAL_WORKFLOWS.get(portal.lower())
    if not workflow:
        logger.warning(f"[Workflow] No workflow for portal '{portal}'. Using generic.")
        return RESULT_NO_BUTTON, ""
    return await workflow(page, job, filler, captcha)
