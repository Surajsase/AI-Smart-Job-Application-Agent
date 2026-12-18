from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from app.models import User
import json

async def get_user_profile(db: AsyncSession, user_id: int):
    stmt = select(User).where(User.id == user_id)
    result = await db.execute(stmt)
    return result.scalars().first()

async def update_user_profile(db: AsyncSession, user_id: int, data: dict):
    # Only update allowed fields
    allowed_fields = {"name", "skills", "target_role", "location", "experience", "availability", "linkedin_url", "github_url"}
    update_data = {k: v for k, v in data.items() if k in allowed_fields}
    
    if "skills" in update_data and isinstance(update_data["skills"], (list, dict)):
        update_data["skills"] = json.dumps(update_data["skills"])
    if "availability" in update_data and isinstance(update_data["availability"], (list, dict)):
        update_data["availability"] = json.dumps(update_data["availability"])

    if update_data:
        stmt = update(User).where(User.id == user_id).values(**update_data)
        await db.execute(stmt)
        await db.commit()
    
    return await get_user_profile(db, user_id)
