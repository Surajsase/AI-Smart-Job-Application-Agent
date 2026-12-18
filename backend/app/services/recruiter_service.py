import asyncio
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models import RecruiterContact, User
from utils.resume_parser import generate_recruiter_pitch
import json

async def generate_outreach(db: AsyncSession, user_id: int, company: str, job_title: str):
    user = await db.get(User, user_id)
    if not user:
        raise ValueError("User not found")
        
    user_data = {
        "name": user.name,
        "role": user.target_role,
        "experience": user.experience,
        "skills": json.loads(user.skills) if user.skills else [],
        "linkedin_url": user.linkedin_url
    }
    
    pitch = await asyncio.to_thread(generate_recruiter_pitch, user_data, company, job_title)
    return pitch

async def get_recruiter_contacts(db: AsyncSession):
    stmt = select(RecruiterContact).order_by(RecruiterContact.created_at.desc())
    result = await db.execute(stmt)
    return result.scalars().all()
