from sqlalchemy import Column, Integer, String, Text, Float, DateTime, Boolean, ForeignKey, SmallInteger, UniqueConstraint
from sqlalchemy.orm import relationship, declarative_base
from datetime import datetime
from sqlalchemy.dialects.postgresql import JSONB

Base = declarative_base()

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(50), default='client')  # 'admin' or 'client'
    skills = Column(Text)  # JSON string
    target_role = Column(String(255))
    location = Column(String(255))
    experience = Column(Integer, default=0)
    availability = Column(Text)  # JSON string
    linkedin_url = Column(String(255))
    github_url = Column(String(255))
    created_at = Column(DateTime, default=datetime.utcnow)

    applications = relationship("Application", back_populates="user", cascade="all, delete-orphan")
    filters = relationship("SavedFilter", back_populates="user", cascade="all, delete-orphan")
    feedback = relationship("UserMatchFeedback", back_populates="user", cascade="all, delete-orphan")
    resumes = relationship("Resume", back_populates="user", cascade="all, delete-orphan")
    reports = relationship("AIReport", back_populates="user", cascade="all, delete-orphan")

class Job(Base):
    __tablename__ = 'jobs'
    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(255), nullable=False)
    company = Column(String(255), nullable=False)
    location = Column(String(255))
    description = Column(Text)
    required_skills = Column(Text)  # JSON string
    link = Column(Text)
    apply_url = Column(Text)
    source = Column(String(100))
    posted_at = Column(String(100))
    posted_date = Column(String(100))
    scraped_at = Column(DateTime, default=datetime.utcnow)
    fingerprint = Column(String(64), unique=True)
    is_archived = Column(Boolean, default=False)
    archived_reason = Column(String(255))
    work_mode = Column(String(50), default='unknown')
    city = Column(String(120))
    salary_min = Column(Float)
    salary_max = Column(Float)
    salary_currency = Column(String(16))

    __table_args__ = (UniqueConstraint('title', 'company', name='_title_company_uc'),)
    applications = relationship("Application", back_populates="job", cascade="all, delete-orphan")

class Application(Base):
    __tablename__ = 'applications'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    job_id = Column(Integer, ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False)
    match_score = Column(Float, nullable=False)
    matched_skills = Column(Text)  # JSON string
    missing_skills = Column(Text)  # JSON string
    status = Column(String(50), default='matched')
    applied_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint('user_id', 'job_id', name='_user_job_uc'),)

    user = relationship("User", back_populates="applications")
    job = relationship("Job", back_populates="applications")
    meetings = relationship("Meeting", back_populates="application", cascade="all, delete-orphan")
    events = relationship("ApplicationEvent", back_populates="application", cascade="all, delete-orphan")
    offer = relationship("Offer", back_populates="application", uselist=False, cascade="all, delete-orphan")

class Meeting(Base):
    __tablename__ = 'meetings'
    id = Column(Integer, primary_key=True, autoincrement=True)
    application_id = Column(Integer, ForeignKey('applications.id', ondelete='CASCADE'), nullable=False)
    meeting_time = Column(String(100), nullable=False)
    recruiter_email = Column(String(255))
    notes = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    application = relationship("Application", back_populates="meetings")

class ApplicationEvent(Base):
    __tablename__ = 'application_events'
    id = Column(Integer, primary_key=True, autoincrement=True)
    application_id = Column(Integer, ForeignKey('applications.id', ondelete='CASCADE'), nullable=False)
    old_status = Column(String(50))
    new_status = Column(String(50), nullable=False)
    notes = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    application = relationship("Application", back_populates="events")

class Offer(Base):
    __tablename__ = 'offers'
    id = Column(Integer, primary_key=True, autoincrement=True)
    application_id = Column(Integer, ForeignKey('applications.id', ondelete='CASCADE'), nullable=False)
    base_salary = Column(Float)
    bonus = Column(Float)
    equity = Column(String(255))
    currency = Column(String(16), default='USD')
    offer_notes = Column(Text)
    decision_status = Column(String(50), default='open')
    created_at = Column(DateTime, default=datetime.utcnow)

    application = relationship("Application", back_populates="offer")

class JobSourceMetric(Base):
    __tablename__ = 'job_source_metrics'
    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String(100), nullable=False)
    role_query = Column(String(255))
    ok = Column(Boolean, default=True)
    latency_ms = Column(Integer, default=0)
    jobs_fetched = Column(Integer, default=0)
    error_message = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

class RecruiterContact(Base):
    __tablename__ = 'recruiter_contacts'
    id = Column(Integer, primary_key=True, autoincrement=True)
    company = Column(String(255), unique=True, nullable=False)
    domain = Column(String(255))
    recruiter_email = Column(String(255))
    confidence = Column(Float, default=0.0)
    source = Column(String(100), default='heuristic')
    created_at = Column(DateTime, default=datetime.utcnow)

class SavedFilter(Base):
    __tablename__ = 'saved_filters'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    name = Column(String(255), nullable=False)
    filter_json = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="filters")
    __table_args__ = (UniqueConstraint('user_id', 'name', name='_user_filter_name_uc'),)

class UserMatchFeedback(Base):
    __tablename__ = 'user_match_feedback'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    job_id = Column(Integer, ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False)
    vote = Column(SmallInteger, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="feedback")
    __table_args__ = (UniqueConstraint('user_id', 'job_id', name='_user_job_feedback_uc'),)

class AutoApplyLog(Base):
    __tablename__ = 'auto_apply_logs'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    job_id = Column(Integer, ForeignKey('jobs.id', ondelete='SET NULL'), nullable=True)
    portal = Column(String(100))
    status = Column(String(50), default='applying')
    resume_used = Column(String(500))
    screenshot_path = Column(String(500))
    error_message = Column(Text)
    applied_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    tracking_events = relationship("ApplicationTracking", back_populates="log", cascade="all, delete-orphan")

class ApplicationTracking(Base):
    __tablename__ = 'application_tracking'
    id = Column(Integer, primary_key=True, autoincrement=True)
    auto_apply_log_id = Column(Integer, ForeignKey('auto_apply_logs.id', ondelete='CASCADE'), nullable=False)
    event_type = Column(String(100))
    event_data = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    log = relationship("AutoApplyLog", back_populates="tracking_events")

class CaptchaEvent(Base):
    __tablename__ = 'captcha_events'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    portal = Column(String(100))
    job_id = Column(Integer, nullable=True)
    screenshot_path = Column(String(500))
    status = Column(String(50), default='detected')
    detected_at = Column(DateTime, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)

class ResumeUsageLog(Base):
    __tablename__ = 'resume_usage_logs'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    job_id = Column(Integer, ForeignKey('jobs.id', ondelete='SET NULL'), nullable=True)
    resume_file = Column(String(500))
    similarity_score = Column(Float, default=0.0)
    used_at = Column(DateTime, default=datetime.utcnow)

# ── New Tables ───────────────────────────────────────────────────────────────

class Resume(Base):
    __tablename__ = 'resumes'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    filename = Column(String(500), nullable=False)
    file_path = Column(String(500))
    file_size = Column(Integer)
    parsed_data = Column(JSONB) # Full LLM parse result
    ats_score = Column(Integer, default=0)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="resumes")

class AIReport(Base):
    __tablename__ = 'ai_reports'
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    report_type = Column(String(100)) # 'resume_eval', 'interview', 'learning_path'
    content = Column(JSONB, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="reports")
