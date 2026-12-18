import os
import time
import json
from scrapers.job_scraper import fetch_jobs
from database.db import insert_jobs, save_match, get_all_jobs, get_feedback_weights, get_user
from nlp.matcher import rank_jobs
from utils.resume_generator import generate_resume as sync_generate_resume

# Status dictionary for background threads to report progress
# In a production multi-server setup, this would be in Redis.
# Here, it's a global in the application process.
task_status = {}

def fetch_jobs_bg_task(task_id, user_id, role, location, max_per_source, top_n=10, sources_to_run=None):
    """
    Standard function to fetch and rank jobs, designed for background threads.
    """
    try:
        task_status[task_id] = {'state': 'PROGRESS', 'status': f'Fetching jobs for {role}...'}
        
        # 0. Clear old 'matched' jobs for this user so the dashboard updates fresh
        from database.db import Session, Application
        db_session = Session()
        try:
            db_session.query(Application).filter_by(user_id=user_id, status='matched').delete()
            db_session.commit()
        except Exception:
            db_session.rollback()
        finally:
            Session.remove()

        # 1. Scrape
        raw_jobs = fetch_jobs(role, location, max_per_source=max_per_source, sources_to_run=sources_to_run)
        
        # 2. Save to DB
        task_status[task_id] = {'state': 'PROGRESS', 'status': f'Saving {len(raw_jobs)} jobs to DB...'}
        inserted = insert_jobs(raw_jobs)
        
        # 3. Match & Rank
        task_status[task_id] = {'state': 'PROGRESS', 'status': 'Ranking matches...'}
        user_data = get_user_by_id(user_id)
        if not user_data:
            task_status[task_id] = {'state': 'FAILURE', 'status': 'User not found'}
            return
        
        # Re-fetch jobs from DB (now with real IDs) filtered to only the newly scraped ones.
        # This guarantees the user only sees fresh jobs from this specific search run,
        # preventing old stale jobs from piling up in the dashboard.
        all_db_jobs = get_all_jobs()
        
        raw_urls = {j.get("apply_url") or j.get("link") for j in raw_jobs if (j.get("apply_url") or j.get("link"))}
        candidate_jobs = [j for j in all_db_jobs if (j.get("apply_url") or j.get("link")) in raw_urls]
        
        # Fallback: if url matching is empty, fallback to role keyword filtering
        if not candidate_jobs:
            role_lower = role.lower()
            role_words = [w for w in role_lower.split() if len(w) > 2]
            def _job_matches_role(j):
                title = (j.get("title") or "").lower()
                desc = (j.get("description") or "").lower()
                return any(w in title or w in desc for w in role_words)
            candidate_jobs = [j for j in all_db_jobs if _job_matches_role(j)]
            if not candidate_jobs:
                candidate_jobs = all_db_jobs
        
        # Use the search role for ranking (not just the user's profile role)
        # so results are tuned to what the user is actively searching for.
        effective_role = role or user_data.get("role", "")
        
        ranked = rank_jobs(
            user_skills=user_data["skills"],
            jobs=candidate_jobs,
            user_experience=user_data["experience"],
            top_n=max(top_n, 150),
            user_target_role=effective_role,
            feedback_weights=get_feedback_weights(user_id),
        )
        
        # 4. Save matches (only jobs that have valid DB ids)
        matches_saved = 0
        for job in ranked:
            job_id = job.get("id")
            if not job_id:
                continue
            save_match(
                user_id=user_id,
                job_id=job_id,
                match_score=job["score"],
                matched_skills=job.get("matched_skills", []),
                missing_skills=job.get("missing_skills", []),
            )
            matches_saved += 1
            
        task_status[task_id] = {
            'state': 'SUCCESS',
            'status': 'Complete',
            'result': {
                "jobs_fetched": len(raw_jobs),
                "jobs_inserted": inserted,
                "matches_saved": matches_saved,
                "top_match": ranked[0]["title"] if ranked else "N/A",
                "scraped_jobs": raw_jobs
            }
        }
    except Exception as e:
        task_status[task_id] = {'state': 'FAILURE', 'status': str(e)}

def generate_resume_bg_task(task_id, user_data, target_job_title=None, variant="A"):
    """
    Standard function to generate a tailored resume for background threads.
    """
    try:
        task_status[task_id] = {'state': 'PROGRESS', 'status': 'Generating resume...'}
        resume_md = sync_generate_resume(user_data, target_job_title, variant)
        task_status[task_id] = {
            'state': 'SUCCESS',
            'status': 'Complete',
            'result': {"resume_md": resume_md}
        }
    except Exception as e:
        task_status[task_id] = {'state': 'FAILURE', 'status': str(e)}

def get_user_by_id(user_id):
    """Temporary helper until we refine get_user in db.py to accept ID."""
    from database.db import Session, User
    import json
    session = Session()
    try:
        user = session.query(User).get(user_id)
        if user:
            return {
                "id": user.id,
                "name": user.name,
                "email": user.email,
                "skills": json.loads(user.skills) if user.skills else [],
                "target_role": user.target_role,
                "location": user.location,
                "experience": user.experience,
                "role": user.target_role or ""
            }
    finally:
        Session.remove()
    return None
