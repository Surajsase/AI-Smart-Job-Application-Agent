from pydantic import BaseModel
from typing import List, Optional

class ApplicationStatusUpdate(BaseModel):
    status: str

class AutoApplyConfig(BaseModel):
    match_threshold: int = 60
    max_applications: int = 20
    portals: List[str] = ["naukri", "linkedin"]
    resume_id: Optional[int] = None
    headless: bool = True

class AutoApplyResponse(BaseModel):
    session_id: str
    task_id: str
