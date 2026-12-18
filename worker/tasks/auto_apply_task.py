from worker.celery_app import celery
import sys
import os

# Ensure the root of the project is in the Python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from worker.patches.status_tracker_patch import patch_status_tracker
from worker.patches.captcha_patch import patch_captcha_handler
from automation.auto_apply import AutoApplyOrchestrator

@celery.task(name="auto_apply_job", bind=True)
def auto_apply_job(self, user_id: int, config: dict, session_id: str):
    # Apply monkey patches to route UI events to Redis PubSub
    patch_status_tracker(session_id)
    patch_captcha_handler(session_id)
    
    # Run the orchestrator
    orchestrator = AutoApplyOrchestrator(
        user_id=user_id,
        match_threshold=config.get("match_threshold", 60),
        max_applications=config.get("max_applications", 20),
        portals=config.get("portals", ["naukri", "linkedin"]),
        headless=config.get("headless", True)
    )
    
    orchestrator.run()
    
    return {"status": "completed", "session_id": session_id}
