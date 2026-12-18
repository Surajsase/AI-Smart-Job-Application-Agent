from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List
from app.database import get_db
from app.models import User
from app.auth.dependencies import get_current_user
from app.schemas.recruiter import RecruiterContactResponse, OutreachRequest, OutreachResponse
from app.services import recruiter_service

router = APIRouter()

@router.post("/contact", response_model=OutreachResponse)
async def generate_outreach(
    req: OutreachRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    try:
        pitch = await recruiter_service.generate_outreach(db, current_user.id, req.company, req.job_title)
        return pitch
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

@router.get("/", response_model=List[RecruiterContactResponse])
async def get_recruiters(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    return await recruiter_service.get_recruiter_contacts(db)
