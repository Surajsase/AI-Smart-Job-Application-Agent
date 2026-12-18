from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import User
from app.auth.dependencies import get_current_user
from app.services import user_service

router = APIRouter()

@router.get("/me")
async def get_my_profile(current_user: User = Depends(get_current_user)):
    return current_user

@router.put("/me")
async def update_my_profile(update_data: dict, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    updated = await user_service.update_user_profile(db, current_user.id, update_data)
    return updated
