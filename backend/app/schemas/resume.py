from pydantic import BaseModel
from typing import List, Dict, Optional

class ResumeEvaluation(BaseModel):
    score: int
    score_breakdown: Dict[str, int]
    summary: str
    strengths: List[str]
    improvements: List[str]
    matching_skills: List[str]
    missing_skills: List[str]
    detailed_report: str

class ResumeProfile(BaseModel):
    name: str
    target_role: str
    location: str
    experience: int
    skills: List[str]
    linkedin_url: str
    github_url: str

class ResumeParseResponse(BaseModel):
    resume_id: int
    profile: ResumeProfile
    evaluation: ResumeEvaluation
