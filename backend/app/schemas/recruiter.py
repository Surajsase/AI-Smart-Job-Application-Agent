from pydantic import BaseModel
from typing import List, Optional

class RecruiterContactBase(BaseModel):
    company: str
    domain: Optional[str] = None
    recruiter_email: Optional[str] = None
    confidence: float = 0.0
    source: str = "heuristic"

class RecruiterContactResponse(RecruiterContactBase):
    id: int

class OutreachRequest(BaseModel):
    company: str
    job_title: str

class OutreachResponse(BaseModel):
    cold_email: str
    inmail_message: str
