"""
Standalone browser launcher for Auto-Apply.
Called as a subprocess so it has its own event loop and can show a visible window on Windows.
Usage: python bots/browser_launcher.py <job_url> [profile_json_path]
"""
import sys
import os
import time
import traceback
import asyncio
import json

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs", "browser_launcher.log")
if len(sys.argv) > 3:
    LOG_FILE = sys.argv[3]
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

def log(msg):
    timestamp = time.strftime("%H:%M:%S")
    line = f"[{timestamp}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

async def main():
    if len(sys.argv) < 2:
        log("ERROR: No URL provided.")
        sys.exit(1)

    job_url = sys.argv[1]
    
    user_profile = {}
    job_data = {}
    if len(sys.argv) > 2:
        profile_path = sys.argv[2]
        try:
            with open(profile_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            user_profile = data.get("user", {})
            job_data = data.get("job", {})
        except Exception as e:
            log(f"WARNING: Could not load profile data: {e}")

    log(f"Opening: {job_url}")

    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        log(f"FATAL: Playwright not installed: {e}")
        input("Press Enter to close...")
        sys.exit(1)

    try:
        async with async_playwright() as pw:
            log("Launching Chromium browser...")
            browser = await pw.chromium.launch(
                headless=False,
                args=[
                    "--start-maximized",
                    "--disable-blink-features=AutomationControlled",
                    "--no-first-run",
                ],
            )
            context = await browser.new_context(
                no_viewport=True,
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            )
            page = await context.new_page()

            log(f"Navigating to {job_url}...")
            await page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2)

            # Try to find and click the Apply button (poll for up to 60 seconds in case of manual login)
            apply_selectors = [
                "button:has-text('Easy Apply')",
                "button:has-text('Apply Now')",
                "button:has-text('Apply')",
                "a:has-text('Apply Now')",
                "a:has-text('Apply')",
                "[class*='apply-button']",
                "[class*='applyBtn']",
                ".apply-btn",
                "#apply-button",
                "[data-qa='apply-button']",
            ]

            clicked = False
            log("Waiting for job page and Apply button (Please log in if prompted)...")
            
            for attempt in range(30): # Poll every 2s for 60s
                for sel in apply_selectors:
                    try:
                        btn = page.locator(sel).first
                        if await btn.count() > 0 and await btn.is_visible(timeout=500):
                            await btn.scroll_into_view_if_needed()
                            await asyncio.sleep(0.5)
                            await btn.click()
                            clicked = True
                            log(f"✅ Clicked apply button: {sel}")
                            await asyncio.sleep(3)
                            break
                    except Exception:
                        continue
                
                if clicked:
                    break
                
                await asyncio.sleep(2)

            if not clicked:
                log("No apply button found automatically. Proceeding to form scan anyway.")

            # RUN THE AI FORM FILLER & ZERO-CLICK SUBMIT
            if user_profile:
                log("Invoking AI Form Filler (Zero-Click Mode)...")
                try:
                    # Add project root to sys path
                    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                    if root_dir not in sys.path:
                        sys.path.insert(0, root_dir)
                        
                    from automation.form_filler import FormFiller
                    filler = FormFiller(None, user_profile)
                    
                    # Multi-step autonomous loop
                    for step in range(10):
                        log(f"--- Form Step {step + 1} ---")
                        success = await filler.fill_form(page, job_data, resume_path=None)
                        if success:
                            log("AI Form Filler populated fields.")
                        else:
                            log("AI Form Filler couldn't find any supported fields to fill on this step.")
                            
                        # Look for Submit first
                        submit_btn = page.locator("button:text-is('Submit'), button:text-is('Submit application'), button[aria-label*='Submit application']").first
                        if await submit_btn.count() > 0 and await submit_btn.is_visible(timeout=1500):
                            await submit_btn.scroll_into_view_if_needed()
                            await asyncio.sleep(1)
                            await submit_btn.click()
                            log("✅ Clicked SUBMIT! Application sent.")
                            await asyncio.sleep(5)
                            break
                            
                        # Look for Next / Continue / Review
                        next_btn = page.locator("button:text-is('Next'), button:text-is('Continue'), button:text-is('Review'), button[aria-label*='Continue to next']").first
                        if await next_btn.count() > 0 and await next_btn.is_visible(timeout=1500):
                            await next_btn.scroll_into_view_if_needed()
                            await asyncio.sleep(1)
                            await next_btn.click()
                            log("➡️ Clicked Next/Continue.")
                            await asyncio.sleep(2)
                        else:
                            log("No 'Next' or 'Submit' button found. Stopping autonomous loop.")
                            break
                            
                except Exception as e:
                    log(f"Form filler error: {e}")
                    traceback.print_exc()
            else:
                log("No user profile provided, skipping AI Form Filler.")

            log("Browser is open. You have 5 minutes to complete the application.")
            log("The window will close automatically after 5 minutes.")

            # Keep the browser alive for 5 minutes
            await asyncio.sleep(300)

            try:
                await browser.close()
            except Exception:
                pass

            log("Done.")

    except Exception as e:
        log(f"FATAL ERROR: {e}")
        traceback.print_exc()
        log("Full traceback written above.")
        input("Press Enter to close this window...")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
