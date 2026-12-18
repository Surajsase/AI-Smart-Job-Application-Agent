import json
import random
import bcrypt
import traceback
from datetime import datetime, timedelta
import os
from dotenv import load_dotenv

load_dotenv()

# Import the new DB functions
from database.db import Session, User, Job, Application, Meeting, init_db

users_data = [
    {"name": "Alice Johnson", "email": "alice@aijob.com", "role": "Data Scientist", "location": "Remote", "skills": ["Python", "Machine Learning", "Pandas", "Scikit-Learn"], "pw": "test123"},
    {"name": "Bob Smith", "email": "bob@aijob.com", "role": "Frontend Developer", "location": "New York", "skills": ["React", "JavaScript", "CSS", "TypeScript"], "pw": "test123"},
    {"name": "Charlie Davis", "email": "charlie@aijob.com", "role": "UX Designer", "location": "London", "skills": ["Figma", "Sketch", "Prototyping", "User Research"], "pw": "test123"},
    {"name": "Diana Prince", "email": "diana@aijob.com", "role": "Backend Engineer", "location": "San Francisco", "skills": ["Java", "Spring Boot", "Microservices", "PostgreSQL"], "pw": "test123"},
    {"name": "Evan Wright", "email": "evan@aijob.com", "role": "Product Manager", "location": "Berlin", "skills": ["Agile", "Scrum", "Jira", "Strategy"], "pw": "test123"}
]

companies = [
    "Google", "Meta", "Amazon", "Stripe", "Spotify", "Netflix",
    "Microsoft", "Apple", "NVIDIA", "Tesla", "Adobe", "Salesforce",
    "Slack", "Zoom", "Uber", "Lyft", "Airbnb", "Pinterest", "TikTok",
    "OpenAI", "Anthropic", "Oracle", "IBM", "Intel", "GitHub", "GitLab",
    "Atlassian", "Figma", "Canva", "Shopify", "Coinbase", "Robinhood",
    "Plaid", "Brex", "Ramp", "Databricks", "Snowflake", "Palantir",
    "HubSpot", "Twilio"
]

def run_seed():
    print("Initializing database schema...")
    init_db()
    
    session = Session()
    try:
        # Insert 5 Users
        user_objs = []
        for u in users_data:
            pw_hash = bcrypt.hashpw(u["pw"].encode(), bcrypt.gensalt()).decode('utf-8')
            
            # Check if exists
            existing = session.query(User).filter_by(email=u["email"]).first()
            if not existing:
                new_user = User(
                    name=u["name"],
                    email=u["email"],
                    password_hash=pw_hash,
                    role="client",
                    target_role=u["role"],
                    location=u["location"],
                    skills=json.dumps(u["skills"])
                )
                session.add(new_user)
                user_objs.append(new_user)
            else:
                user_objs.append(existing)
        
        session.commit() # Flush users to get IDs
        
        # Insert 40 Jobs
        job_objs = []
        for i in range(40):
            u_data = random.choice(users_data)
            company = random.choice(companies)
            title = f"Senior {u_data['role']}"
            reqs = json.dumps(u_data["skills"] + ["Communication"])
            
            import hashlib
            fingerprint = hashlib.sha256(f"{title}|{company}|{u_data['location']}".lower().encode()).hexdigest()
            
            existing_job = session.query(Job).filter_by(fingerprint=fingerprint).first()
            if not existing_job:
                new_job = Job(
                    title=title,
                    company=company,
                    required_skills=reqs,
                    location=u_data["location"],
                    fingerprint=fingerprint,
                    description=f"Great role at {company} for a {title}."
                )
                session.add(new_job)
                job_objs.append(new_job)
            else:
                job_objs.append(existing_job)
        
        session.commit()

        # Insert Applications
        app_objs = []
        for user in user_objs:
            # pick 2 random jobs
            sample_jobs = random.sample(job_objs, 2) if len(job_objs) >= 2 else job_objs
            for job in sample_jobs:
                existing_app = session.query(Application).filter_by(user_id=user.id, job_id=job.id).first()
                if not existing_app:
                    new_app = Application(
                        user_id=user.id,
                        job_id=job.id,
                        match_score=random.uniform(0.7, 0.99),
                        matched_skills="[\"Python\"]",
                        missing_skills="[]",
                        status="scheduled"
                    )
                    session.add(new_app)
                    app_objs.append(new_app)
                else:
                    app_objs.append(existing_app)
        
        session.commit()
                        
        # Insert Meetings
        for app in app_objs:
            existing_meeting = session.query(Meeting).filter_by(application_id=app.id).first()
            if not existing_meeting:
                future_date = (datetime.now() + timedelta(days=random.randint(1, 5))).strftime("%Y-%m-%d %H:00")
                new_meeting = Meeting(
                    application_id=app.id,
                    meeting_time=future_date,
                    recruiter_email=f"recruiter{app.id}@company.com",
                    notes='Automated Seed Meeting'
                )
                session.add(new_meeting)
        
        session.commit()
        print("[SUCCESS] Successfully seeded 5 users, jobs, apps, and meetings in PostgreSQL!")
        
    except Exception as e:
        print(f"[ERROR] Error seeding DB: {e}")
        traceback.print_exc()
        session.rollback()
    finally:
        Session.remove()

if __name__ == "__main__":
    run_seed()
