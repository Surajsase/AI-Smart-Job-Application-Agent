import os
import json
import bcrypt
import hashlib
from datetime import datetime
from sqlalchemy import create_engine, select, update, delete, func, or_
from sqlalchemy.orm import sessionmaker, scoped_session
from sqlalchemy.exc import IntegrityError

from .models import Base, User, Job, Application, Meeting, ApplicationEvent, Offer, SavedFilter, UserMatchFeedback, JobSourceMetric, RecruiterContact
from .models import AutoApplyLog, ApplicationTracking, CaptchaEvent, ResumeUsageLog

# ── Database Configuration ──────────────────────────────────────────────────
# Default to local MySQL if not provided explicitly in env
DB_USER = os.getenv("MYSQL_USER", "root")
DB_PASS = os.getenv("MYSQL_PASSWORD", "root")
DB_NAME = os.getenv("MYSQL_DB", "aijob_db")
DB_HOST = os.getenv("MYSQL_HOST", "localhost")
DB_PORT = os.getenv("MYSQL_PORT", "3306")

# Construct SQLAlchemy Database URL for MySQL
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    DATABASE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

# Create Engine and Session
engine = create_engine(DATABASE_URL, pool_size=10, max_overflow=20)
session_factory = sessionmaker(bind=engine)
Session = scoped_session(session_factory)

def init_db():
    """Initializes the database schema and seeds a default admin user."""
    Base.metadata.create_all(engine)
    
    session = Session()
    try:
        # Check if Admin exists, else create default admin
        admin = session.query(User).filter_by(email='admin@aijob.com').first()
        if not admin:
            admin_pw = bcrypt.hashpw("admin123".encode(), bcrypt.gensalt()).decode('utf-8')
            new_admin = User(
                name='Super Admin',
                email='admin@aijob.com',
                password_hash=admin_pw,
                role='admin'
            )
            session.add(new_admin)
            session.commit()
    except Exception as e:
        print(f"Error initializing database: {e}")
        session.rollback()
    finally:
        Session.remove()

def get_connection():
    """Dummy for backward compatibility if any legacy code uses it directly."""
    return None

# ── User Operations ──────────────────────────────────────────────────────────

def register_user(name, email, password, role="client"):
    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode('utf-8')
    session = Session()
    try:
        new_user = User(name=name, email=email, password_hash=pw_hash, role=role)
        session.add(new_user)
        session.commit()
        return True
    except IntegrityError:
        session.rollback()
        return False
    finally:
        Session.remove()

def verify_login(email, password):
    session = Session()
    try:
        user = session.query(User).filter_by(email=email).first()
        if user:
            if bcrypt.checkpw(password.encode(), user.password_hash.encode('utf-8')):
                # Convert to dict for Streamlit backward compatibility
                return {
                    "id": user.id,
                    "name": user.name,
                    "email": user.email,
                    "auth_role": user.role,
                    "role": user.role # fallback
                }
    finally:
        Session.remove()
    return None

def get_user(email):
    session = Session()
    try:
        user = session.query(User).filter_by(email=email).first()
        if user:
            # Replicate the legacy return structure
            return {
                "id": user.id,
                "name": user.name,
                "email": user.email,
                "skills": json.loads(user.skills) if user.skills else [],
                "target_role": user.target_role,
                "location": user.location,
                "experience": user.experience,
                "availability": json.loads(user.availability) if user.availability else [],
                "linkedin_url": user.linkedin_url,
                "github_url": user.github_url,
                "auth_role": user.role,
                "role": user.target_role or "" 
            }
    finally:
        Session.remove()
    return None

def upsert_user(user_id, name, email, skills, target_role, location, experience, availability, linkedin_url="", github_url=""):
    session = Session()
    try:
        user = session.query(User).get(user_id)
        if user:
            user.name = name
            user.email = email
            user.skills = json.dumps(skills)
            user.target_role = target_role
            user.location = location
            user.experience = experience
            user.availability = json.dumps(availability)
            user.linkedin_url = linkedin_url
            user.github_url = github_url
            session.commit()
            return user_id
    except Exception as e:
        print(f"Update user failed: {e}")
        session.rollback()
    finally:
        Session.remove()
    return None

def get_all_users():
    session = Session()
    try:
        users = session.query(User).order_by(User.created_at.desc()).all()
        return [{"id": u.id, "name": u.name, "email": u.email, "role": u.role, "created_at": u.created_at} for u in users]
    finally:
        Session.remove()

# ── Job Operations ───────────────────────────────────────────────────────────

def insert_jobs(jobs_list):
    session = Session()
    inserted = 0
    try:
        for job_data in jobs_list:
            title_raw = (job_data.get("title", "") or "").strip()
            company_raw = (job_data.get("company", "") or "").strip()
            location_raw = (job_data.get("location", "") or "").strip()

            title = title_raw.lower()
            company = company_raw.lower()
            location = location_raw.lower()
            fingerprint = hashlib.sha256(f"{title}{company}{location}".encode("utf-8")).hexdigest()
            
            # Dedupe by both fingerprint and title/company, matching the DB uniqueness constraint
            existing = session.query(Job).filter_by(fingerprint=fingerprint).first()
            duplicate_title_company = session.query(Job).filter_by(title=title_raw, company=company_raw).first()
            if not existing and not duplicate_title_company:
                req_skills = job_data.get("required_skills") or job_data.get("skills", [])
                link_val = job_data.get("apply_url") or job_data.get("link", "")
                posted_val = job_data.get("posted_date") or job_data.get("posted_at", "")
                
                new_job = Job(
                    title=title_raw,
                    company=company_raw,
                    location=location_raw,
                    description=job_data.get("description", ""),
                    required_skills=json.dumps(req_skills),
                    link=link_val,
                    apply_url=link_val,
                    source=job_data.get("source", ""),
                    posted_at=posted_val,
                    posted_date=posted_val,
                    fingerprint=fingerprint,
                    work_mode=job_data.get("work_mode", "unknown"),
                    city=job_data.get("city", ""),
                    salary_min=job_data.get("salary_min"),
                    salary_max=job_data.get("salary_max"),
                    salary_currency=job_data.get("salary_currency")
                )
                session.add(new_job)
                inserted += 1
        session.commit()
    except Exception as e:
        print(f"Insert jobs failed: {e}")
        session.rollback()
    finally:
        Session.remove()
    return inserted

def get_all_jobs():
    session = Session()
    try:
        jobs = session.query(Job).order_by(Job.scraped_at.desc()).all()
        results = []
        for j in jobs:
            results.append({
                "id": j.id, "title": j.title, "company": j.company, "location": j.location,
                "description": j.description, "required_skills": json.loads(j.required_skills or "[]"),
                "skills": json.loads(j.required_skills or "[]"),
                "link": j.link, "apply_url": j.apply_url or j.link,
                "source": j.source, "posted_at": j.posted_at, "posted_date": j.posted_date or j.posted_at,
                "scraped_at": j.scraped_at, "is_archived": j.is_archived, "work_mode": j.work_mode,
                "city": j.city, "salary_min": j.salary_min, "salary_max": j.salary_max,
                "salary_currency": j.salary_currency
            })
        return results
    finally:
        Session.remove()

def archive_stale_jobs(days=30):
    session = Session()
    try:
        # MySQL syntax for interval
        from sqlalchemy import text
        stmt = text("""
            UPDATE jobs SET is_archived = TRUE, archived_reason = :reason
            WHERE scraped_at < (NOW() - INTERVAL :days DAY)
            AND (is_archived IS NULL OR is_archived = FALSE)
        """)
        result = session.execute(stmt, {"reason": f"stale_older_than_{days}_days", "days": days})
        session.commit()
        return result.rowcount
    finally:
        Session.remove()

def save_source_metric(source, role_query, ok, latency_ms=0, jobs_fetched=0, error_message=""):
    session = Session()
    try:
        metric = JobSourceMetric(
            source=source, role_query=role_query, ok=bool(ok),
            latency_ms=int(latency_ms), jobs_fetched=int(jobs_fetched),
            error_message=error_message[:1000]
        )
        session.add(metric)
        session.commit()
    finally:
        Session.remove()

def get_source_health(limit=200):
    session = Session()
    try:
        from sqlalchemy import func
        results = session.query(
            JobSourceMetric.source,
            func.count(JobSourceMetric.id).label('runs'),
            func.sum(func.cast(JobSourceMetric.ok, Integer)).label('success_runs'),
            func.round(func.avg(JobSourceMetric.latency_ms), 1).label('avg_latency_ms'),
            func.round(func.avg(JobSourceMetric.jobs_fetched), 1).label('avg_jobs')
        ).group_by(JobSourceMetric.source).order_by(JobSourceMetric.source.asc()).limit(limit).all()
        
        return [{"source": r[0], "runs": r[1], "success_runs": r[2], "avg_latency_ms": r[3], "avg_jobs": r[4]} for r in results]
    finally:
        Session.remove()

# ── Application Operations ────────────────────────────────────────────────────

def save_match(user_id, job_id, match_score, matched_skills, missing_skills):
    session = Session()
    try:
        app = session.query(Application).filter_by(user_id=user_id, job_id=job_id).first()
        if not app:
            app = Application(user_id=user_id, job_id=job_id)
            session.add(app)
        
        app.match_score = match_score
        app.matched_skills = json.dumps(matched_skills)
        app.missing_skills = json.dumps(missing_skills)
        session.commit()
        return app.id
    except Exception as e:
        print(f"Save match failed: {e}")
        session.rollback()
    finally:
        Session.remove()
    return None

def get_top_matches(user_id, limit=20):
    session = Session()
    try:
        results = session.query(Application, Job).join(Job, Application.job_id == Job.id)\
            .filter(Application.user_id == user_id)\
            .order_by(Application.match_score.desc())\
            .limit(limit).all()
        
        matches = []
        for app, job in results:
            # Prefer apply_url (set by Indian scrapers), fall back to link, then None
            best_url = (job.apply_url or job.link or "").strip()
            matches.append({
                "app_id": app.id, "match_score": app.match_score,
                "matched_skills": json.loads(app.matched_skills or "[]"),
                "missing_skills": json.loads(app.missing_skills or "[]"),
                "status": app.status,
                "job_id": job.id, "title": job.title, "company": job.company,
                "location": job.location,
                "link": best_url,          # canonical URL used by the job card
                "apply_url": best_url,     # explicit copy for auto-apply engine
                "source": job.source,
                "description": job.description,
                "required_skills": json.loads(job.required_skills or "[]")
            })
        return matches
    finally:
        Session.remove()

def update_application_status(app_id, status):
    session = Session()
    try:
        app = session.query(Application).get(app_id)
        if app:
            old_status = app.status
            app.status = status
            event = ApplicationEvent(application_id=app_id, old_status=old_status, new_status=status, notes="status_changed")
            session.add(event)
            session.commit()
    finally:
        Session.remove()

def get_all_applications_count():
    session = Session()
    try:
        return session.query(func.count(Application.id)).scalar()
    finally:
        Session.remove()

# ── Meetings Operations ──────────────────────────────────────────────────────

def save_meeting(application_id, meeting_time, recruiter_email, notes):
    session = Session()
    try:
        meeting = Meeting(application_id=application_id, meeting_time=meeting_time, recruiter_email=recruiter_email, notes=notes)
        session.add(meeting)
        session.commit()
        return meeting.id
    finally:
        Session.remove()

def get_meetings(user_id):
    session = Session()
    try:
        results = session.query(Meeting, Job, Application).select_from(Meeting)\
            .join(Application, Meeting.application_id == Application.id)\
            .join(Job, Application.job_id == Job.id)\
            .filter(Application.user_id == user_id)\
            .order_by(Meeting.meeting_time.asc()).all()
            
        return [{
            "id": m.id, "meeting_time": m.meeting_time, "recruiter_email": m.recruiter_email,
            "notes": m.notes, "title": j.title, "company": j.company, "match_score": a.match_score
        } for m, j, a in results]
    finally:
        Session.remove()

# ── Admin Operations ──────────────────────────────────────────────────────────

def delete_user(user_id):
    session = Session()
    try:
        user = session.query(User).get(user_id)
        if user:
            session.delete(user)
            session.commit()
    finally:
        Session.remove()

def delete_old_jobs(days=30):
    session = Session()
    try:
        from sqlalchemy import text
        stmt = text("DELETE FROM jobs WHERE scraped_at < (NOW() - INTERVAL :days DAY)")
        result = session.execute(stmt, {"days": days})
        session.commit()
        return result.rowcount
    finally:
        Session.remove()

def get_all_meetings():
    session = Session()
    try:
        results = session.query(Meeting, Job, User).select_from(Meeting)\
            .join(Application, Meeting.application_id == Application.id)\
            .join(Job, Application.job_id == Job.id)\
            .join(User, Application.user_id == User.id)\
            .order_by(Meeting.meeting_time.asc()).all()
            
        return [{
            "id": m.id, "meeting_time": m.meeting_time, "recruiter_email": m.recruiter_email,
            "notes": m.notes, "title": j.title, "company": j.company,
            "client_name": u.name, "client_email": u.email
        } for m, j, u in results]
    finally:
        Session.remove()

def delete_meeting(meeting_id):
    session = Session()
    try:
        meeting = session.query(Meeting).get(meeting_id)
        if meeting:
            session.delete(meeting)
            session.commit()
    finally:
        Session.remove()

def get_application_events(user_id, limit=200):
    session = Session()
    try:
        results = session.query(ApplicationEvent, Job, Application)\
            .join(Application, ApplicationEvent.application_id == Application.id)\
            .join(Job, Application.job_id == Job.id)\
            .filter(Application.user_id == user_id)\
            .order_by(ApplicationEvent.created_at.desc()).limit(limit).all()
            
        return [{
            "id": e.id, "old_status": e.old_status, "new_status": e.new_status, "notes": e.notes,
            "created_at": e.created_at, "title": j.title, "company": j.company
        } for e, j, a in results]
    finally:
        Session.remove()

def save_offer(application_id, base_salary=None, bonus=None, equity="", currency="USD", offer_notes="", decision_status="open"):
    session = Session()
    try:
        offer = Offer(
            application_id=application_id, base_salary=base_salary, bonus=bonus,
            equity=equity, currency=currency, offer_notes=offer_notes, decision_status=decision_status
        )
        session.add(offer)
        session.commit()
    finally:
        Session.remove()

def get_offers(user_id):
    session = Session()
    try:
        results = session.query(Offer, Job).select_from(Offer)\
            .join(Application, Offer.application_id == Application.id)\
            .join(Job, Application.job_id == Job.id)\
            .filter(Application.user_id == user_id)\
            .order_by(Offer.created_at.desc()).all()
            
        return [{
            "id": o.id, "base_salary": o.base_salary, "bonus": o.bonus, "equity": o.equity,
            "currency": o.currency, "offer_notes": o.offer_notes, "decision_status": o.decision_status,
            "title": j.title, "company": j.company
        } for o, j in results]
    finally:
        Session.remove()

def save_filter(user_id, name, payload: dict):
    session = Session()
    try:
        filt = session.query(SavedFilter).filter_by(user_id=user_id, name=name).first()
        if not filt:
            filt = SavedFilter(user_id=user_id, name=name)
            session.add(filt)
        filt.filter_json = json.dumps(payload)
        session.commit()
    finally:
        Session.remove()

def get_saved_filters(user_id):
    session = Session()
    try:
        filters = session.query(SavedFilter).filter_by(user_id=user_id).order_by(SavedFilter.created_at.desc()).all()
        return [{"id": f.id, "name": f.name, "filter_json": json.loads(f.filter_json or "{}"), "created_at": f.created_at} for f in filters]
    finally:
        Session.remove()

def upsert_recruiter_contact(company, domain="", recruiter_email="", confidence=0.0, source="heuristic"):
    session = Session()
    try:
        contact = session.query(RecruiterContact).filter_by(company=company).first()
        if not contact:
            contact = RecruiterContact(company=company)
            session.add(contact)
        contact.domain = domain
        contact.recruiter_email = recruiter_email
        contact.confidence = confidence
        contact.source = source
        session.commit()
    finally:
        Session.remove()

def save_match_feedback(user_id, job_id, vote):
    session = Session()
    try:
        fb = session.query(UserMatchFeedback).filter_by(user_id=user_id, job_id=job_id).first()
        if not fb:
            fb = UserMatchFeedback(user_id=user_id, job_id=job_id)
            session.add(fb)
        fb.vote = int(vote)
        session.commit()
    finally:
        Session.remove()

def get_feedback_weights(user_id):
    session = Session()
    try:
        results = session.query(Job.required_skills, UserMatchFeedback.vote)\
            .join(UserMatchFeedback, Job.id == UserMatchFeedback.job_id)\
            .filter(UserMatchFeedback.user_id == user_id).all()
            
        weights = {}
        for skills_json, vote in results:
            skills = json.loads(skills_json or "[]")
            delta = 0.12 if vote > 0 else -0.10
            for s in skills:
                k = s.lower().strip()
                weights[k] = weights.get(k, 0.0) + delta
        return weights
    finally:
        Session.remove()


# ── Auto Apply CRUD Operations ───────────────────────────────────────────────

def save_auto_apply_log(user_id: int, job_id: int = None, portal: str = "",
                        status: str = "applying", resume_used: str = "") -> int:
    """Create a new auto-apply log record. Returns the log id."""
    session = Session()
    try:
        log = AutoApplyLog(
            user_id=user_id,
            job_id=job_id,
            portal=portal,
            status=status,
            resume_used=resume_used,
        )
        session.add(log)
        session.commit()
        return log.id
    except Exception as e:
        print(f"[DB] save_auto_apply_log failed: {e}")
        session.rollback()
        return 0
    finally:
        Session.remove()


def update_auto_apply_status(log_id: int, status: str,
                             screenshot_path: str = None,
                             error_message: str = None) -> bool:
    """Update the status (and optionally screenshot/error) of an auto-apply log."""
    session = Session()
    try:
        log = session.query(AutoApplyLog).get(log_id)
        if log:
            log.status = status
            if screenshot_path is not None:
                log.screenshot_path = screenshot_path
            if error_message is not None:
                log.error_message = error_message
            log.updated_at = datetime.utcnow()
            session.commit()
            return True
        return False
    except Exception as e:
        print(f"[DB] update_auto_apply_status failed: {e}")
        session.rollback()
        return False
    finally:
        Session.remove()


def get_auto_apply_logs(user_id: int, limit: int = 100) -> list:
    """Fetch recent auto-apply logs for a user."""
    session = Session()
    try:
        rows = session.query(AutoApplyLog, Job).outerjoin(
            Job, AutoApplyLog.job_id == Job.id
        ).filter(AutoApplyLog.user_id == user_id).order_by(
            AutoApplyLog.applied_at.desc()
        ).limit(limit).all()
        results = []
        for log, job in rows:
            results.append({
                "log_id": log.id,
                "portal": log.portal,
                "status": log.status,
                "resume_used": log.resume_used,
                "screenshot_path": log.screenshot_path,
                "error_message": log.error_message,
                "applied_at": str(log.applied_at),
                "title": job.title if job else "",
                "company": job.company if job else "",
                "location": job.location if job else "",
            })
        return results
    finally:
        Session.remove()


def get_auto_apply_stats(user_id: int) -> dict:
    """Return aggregated stats for the analytics dashboard."""
    session = Session()
    try:
        total = session.query(func.count(AutoApplyLog.id)).filter_by(user_id=user_id).scalar() or 0
        applied = session.query(func.count(AutoApplyLog.id)).filter_by(user_id=user_id, status='applied').scalar() or 0
        failed  = session.query(func.count(AutoApplyLog.id)).filter_by(user_id=user_id, status='failed').scalar() or 0
        captcha = session.query(func.count(AutoApplyLog.id)).filter_by(user_id=user_id, status='captcha_required').scalar() or 0
        skipped = session.query(func.count(AutoApplyLog.id)).filter_by(user_id=user_id, status='skipped').scalar() or 0
        # Top portals
        portal_rows = session.query(
            AutoApplyLog.portal,
            func.count(AutoApplyLog.id).label('cnt')
        ).filter_by(user_id=user_id).group_by(AutoApplyLog.portal).order_by(
            func.count(AutoApplyLog.id).desc()
        ).limit(10).all()
        return {
            "total": total,
            "applied": applied,
            "failed": failed,
            "captcha": captcha,
            "skipped": skipped,
            "success_rate": round((applied / total * 100) if total > 0 else 0, 1),
            "portals": [{"portal": r.portal, "count": r.cnt} for r in portal_rows],
        }
    finally:
        Session.remove()


def save_captcha_event(user_id: int, portal: str, job_id: int = None,
                       screenshot_path: str = "", status: str = "detected") -> int:
    """Log a new CAPTCHA detection event. Returns event id."""
    session = Session()
    try:
        ev = CaptchaEvent(
            user_id=user_id,
            portal=portal,
            job_id=job_id,
            screenshot_path=screenshot_path,
            status=status,
        )
        session.add(ev)
        session.commit()
        return ev.id
    except Exception as e:
        print(f"[DB] save_captcha_event failed: {e}")
        session.rollback()
        return 0
    finally:
        Session.remove()


def resolve_captcha_event(event_id: int, status: str = "solved") -> bool:
    """Mark a CAPTCHA event as resolved."""
    session = Session()
    try:
        ev = session.query(CaptchaEvent).get(event_id)
        if ev:
            ev.status = status
            ev.resolved_at = datetime.utcnow()
            session.commit()
            return True
        return False
    except Exception as e:
        print(f"[DB] resolve_captcha_event failed: {e}")
        session.rollback()
        return False
    finally:
        Session.remove()


def get_pending_captcha_events(user_id: int) -> list:
    """Return all unresolved CAPTCHA events for the dashboard."""
    session = Session()
    try:
        rows = session.query(CaptchaEvent).filter_by(
            user_id=user_id, status='detected'
        ).order_by(CaptchaEvent.detected_at.desc()).all()
        return [{
            "event_id": r.id,
            "portal": r.portal,
            "job_id": r.job_id,
            "screenshot_path": r.screenshot_path,
            "status": r.status,
            "detected_at": str(r.detected_at),
        } for r in rows]
    finally:
        Session.remove()


def save_resume_usage_log(user_id: int, job_id: int, resume_file: str,
                          similarity_score: float = 0.0) -> int:
    """Log resume selection for a job application."""
    session = Session()
    try:
        log = ResumeUsageLog(
            user_id=user_id,
            job_id=job_id,
            resume_file=resume_file,
            similarity_score=similarity_score,
        )
        session.add(log)
        session.commit()
        return log.id
    except Exception as e:
        print(f"[DB] save_resume_usage_log failed: {e}")
        session.rollback()
        return 0
    finally:
        Session.remove()
