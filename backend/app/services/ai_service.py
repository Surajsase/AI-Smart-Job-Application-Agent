import asyncio
from typing import Dict, Any

async def get_learning_path(user_skills: list, top_jobs: list) -> Dict[str, Any]:
    from nlp.matcher import skill_gap_summary, learning_path_from_gaps
    gap_dict = await asyncio.to_thread(skill_gap_summary, user_skills, top_jobs)
    path = await asyncio.to_thread(learning_path_from_gaps, gap_dict)
    return {"gaps": gap_dict, "learning_path": path}

async def get_interview_prep(job_title: str, user_resume: str) -> str:
    # Future integration with InterviewCoachAgent
    return "Interview prep notes."
