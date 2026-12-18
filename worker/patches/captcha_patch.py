import redis
import json
import os
import time

def patch_captcha_handler(session_id: str):
    import automation.captcha_handler as captcha_handler
    
    r = redis.Redis.from_url(os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"))
    
    original_add_pending = getattr(captcha_handler.CaptchaHandler, 'add_pending_captcha', None)
    
    def redis_add_pending(self, portal: str, job_id: int, screenshot_path: str):
        event_id = 9999  # Placeholder for DB event ID
        
        payload = {
            "type": "CAPTCHA_ALERT",
            "data": {
                "event_id": event_id,
                "portal": portal,
                "job_id": job_id,
                "screenshot_path": screenshot_path
            },
            "session_id": session_id
        }
        r.publish(f"auto_apply:{session_id}", json.dumps(payload))
        
        print(f"Waiting for CAPTCHA resolution for event {event_id}...")
        for _ in range(60): # wait up to 5 mins
            if r.get(f"captcha_solved:{event_id}"):
                print("Captcha marked as solved!")
                return True
            time.sleep(5)
            
        print("Captcha timeout.")
        return False
        
    captcha_handler.CaptchaHandler.add_pending_captcha = redis_add_pending
