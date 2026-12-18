import redis
import json
import os

def patch_status_tracker(session_id: str):
    import automation.status_tracker as status_tracker
    
    r = redis.Redis.from_url(os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"))
    
    original_emit = status_tracker.StatusTracker._emit if hasattr(status_tracker.StatusTracker, '_emit') else None
    
    def redis_emit(self, event_type: str, data: dict):
        if original_emit:
            try:
                original_emit(self, event_type, data)
            except Exception:
                pass
                
        payload = {
            "type": event_type,
            "data": data,
            "session_id": session_id
        }
        r.publish(f"auto_apply:{session_id}", json.dumps(payload))
        
    status_tracker.StatusTracker._emit = redis_emit
