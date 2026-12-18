import asyncio
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Job, Application, User, UserMatchFeedback
from scrapers.job_scraper import fetch_jobs
from nlp.matcher import rank_jobs, skill_gap_summary, learning_path_from_gaps
from sqlalchemy import select
import json
import hashlib

async def search_and_recommend_jobs(db: AsyncSession, user_id: int, role: str, location: str = "", max_jobs: int = 10, sources: list = None):
    # Fetch jobs via scraper
    jobs = await asyncio.to_thread(fetch_jobs, role, location, max_jobs, sources)
    
    # Get user profile
    user = await db.get(User, user_id)
    if not user:
        raise ValueError("User not found")
        
    user_skills = json.loads(user.skills) if user.skills else []
    
    # Get feedback weights
    stmt = select(Job.required_skills, UserMatchFeedback.vote).join(
        UserMatchFeedback, Job.id == UserMatchFeedback.job_id
    ).where(UserMatchFeedback.user_id == user_id)
    result = await db.execute(stmt)
    
    weights = {}
    for skills_json, vote in result.all():
        skills = json.loads(skills_json or "[]")
        delta = 0.12 if vote > 0 else -0.10
        for s in skills:
            k = s.lower().strip()
            weights[k] = weights.get(k, 0.0) + delta
            
    # Rank jobs
    ranked_jobs = await asyncio.to_thread(
        rank_jobs,
        user_skills=user_skills,
        jobs=jobs,
        user_experience=user.experience or 0,
        top_n=20,
        user_target_role=user.target_role or role,
        feedback_weights=weights
    )
    
    # Save jobs and matches to database
    matches = []
    for rj in ranked_jobs:
        # Check if job exists
        fingerprint = rj.get("fingerprint") or ""
        if not fingerprint:
            fingerprint = hashlib.sha256(f"{rj.get('title')}{rj.get('company')}{rj.get('location')}".encode("utf-8")).hexdigest()
            
        stmt = select(Job).where(Job.fingerprint == fingerprint)
        existing_job = (await db.execute(stmt)).scalars().first()
        
        if not existing_job:
            new_job = Job(
                title=rj.get("title", ""),
                company=rj.get("company", ""),
                location=rj.get("location", ""),
                description=rj.get("description", ""),
                required_skills=json.dumps(rj.get("required_skills", [])),
                link=rj.get("link", ""),
                apply_url=rj.get("apply_url", ""),
                source=rj.get("source", ""),
                posted_at=str(rj.get("posted_at", "")),
                fingerprint=fingerprint,
                work_mode=rj.get("work_mode", "unknown"),
                city=rj.get("city", ""),
                salary_min=rj.get("salary_min"),
                salary_max=rj.get("salary_max"),
                salary_currency=rj.get("salary_currency")
            )
            db.add(new_job)
            await db.flush() # get new_job.id
            job_id = new_job.id
        else:
            job_id = existing_job.id
            
        # Check application
        stmt = select(Application).where(Application.user_id == user_id, Application.job_id == job_id)
        existing_app = (await db.execute(stmt)).scalars().first()
        
        if not existing_app:
            new_app = Application(
                user_id=user_id,
                job_id=job_id,
                match_score=rj.get("score", 0.0),
                matched_skills=json.dumps(rj.get("matched_skills", [])),
                missing_skills=json.dumps(rj.get("missing_skills", []))
            )
            db.add(new_app)
            await db.flush()
            app_id = new_app.id
            status = "matched"
        else:
            app_id = existing_app.id
            status = existing_app.status
            
        rj["app_id"] = app_id
        rj["job_id"] = job_id
        rj["status"] = status
        rj["match_score"] = rj.get("score", 0.0)
        matches.append(rj)
        
    await db.commit()
    return matches
