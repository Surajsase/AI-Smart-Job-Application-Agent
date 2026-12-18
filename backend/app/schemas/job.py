from pydantic import BaseModel
from typing import List, Optional

class JobMatch(BaseModel):
    app_id: Optional[int] = None
    match_score: float
    matched_skills: List[str]
    missing_skills: List[str]
    status: Optional[str] = "matched"
    job_id: Optional[int] = None
    title: str
    company: str
    location: str
    link: str
    apply_url: Optional[str] = None
    source: str
    description: str
    required_skills: List[str]

class JobSearchParams(BaseModel):
    role: str
    location: Optional[str] = ""
    max_jobs: Optional[int] = 10
    sources: Optional[List[str]] = None
