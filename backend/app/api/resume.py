from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import User
from app.auth.dependencies import get_current_user
from app.schemas.resume import ResumeParseResponse
from app.services import resume_service

router = APIRouter()

@router.post("/upload", response_model=ResumeParseResponse)
async def upload_resume(
    file: UploadFile = File(...),
    target_role: str = Form(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if not file.filename.endswith(('.pdf', '.docx')):
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files are supported.")
        
    content = await file.read()
    
    try:
        result = await resume_service.process_resume(
            db=db,
            user_id=current_user.id,
            filename=file.filename,
            file_content=content,
            target_role=target_role
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
