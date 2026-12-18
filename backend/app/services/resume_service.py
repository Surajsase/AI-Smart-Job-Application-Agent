import io
import asyncio
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Resume, User
from utils.resume_parser import extract_text_from_pdf, extract_text_from_docx, parse_and_evaluate_resume

async def process_resume(db: AsyncSession, user_id: int, filename: str, file_content: bytes, target_role: str = None):
    # Extract text (CPU bound)
    file_obj = io.BytesIO(file_content)
    if filename.endswith('.pdf'):
        text = await asyncio.to_thread(extract_text_from_pdf, file_obj)
    elif filename.endswith('.docx'):
        text = await asyncio.to_thread(extract_text_from_docx, file_obj)
    else:
        raise ValueError("Unsupported file format")
        
    if not text:
        raise ValueError("Could not extract text from file.")
        
    # Parse and evaluate (I/O bound LLM call)
    parsed_data = await asyncio.to_thread(parse_and_evaluate_resume, text, target_role)
    
    # Save to database
    resume_record = Resume(
        user_id=user_id,
        filename=filename,
        file_path="",  # Placeholder for local/S3 storage path
        file_size=len(file_content),
        parsed_data=parsed_data,
        ats_score=parsed_data.get("evaluation", {}).get("score", 0)
    )
    db.add(resume_record)
    
    # Update the user profile minimally if missing info
    user = await db.get(User, user_id)
    if user:
        profile = parsed_data.get("profile", {})
        if not user.target_role and profile.get("target_role"):
            user.target_role = profile.get("target_role")
            
    await db.commit()
    await db.refresh(resume_record)
    
    return {
        "resume_id": resume_record.id,
        "profile": parsed_data.get("profile", {}),
        "evaluation": parsed_data.get("evaluation", {})
    }
