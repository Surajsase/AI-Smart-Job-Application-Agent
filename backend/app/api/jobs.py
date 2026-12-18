from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
from app.database import get_db
from app.models import User
from app.auth.dependencies import get_current_user
from app.schemas.job import JobMatch
from app.services import job_service

router = APIRouter()

@router.get("/search", response_model=List[JobMatch])
async def search_jobs(
    role: str,
    location: Optional[str] = "",
    max_jobs: int = 10,
    sources: Optional[List[str]] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    try:
        results = await job_service.search_and_recommend_jobs(
            db=db,
            user_id=current_user.id,
            role=role,
            location=location,
            max_jobs=max_jobs,
            sources=sources
        )
        return results
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))
