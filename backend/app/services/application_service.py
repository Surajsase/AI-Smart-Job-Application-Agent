import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from app.models import Application, AutoApplyLog, CaptchaEvent

async def launch_auto_apply_task(db: AsyncSession, user_id: int, config: dict):
    session_id = str(uuid.uuid4())
    # TODO: Enqueue Celery task
    task_id = "dummy-task-id"
    
    return {"session_id": session_id, "task_id": task_id}

async def stop_auto_apply_task(session_id: str):
    # TODO: Set Redis flag stop_{session_id} = 1
    pass

async def get_auto_apply_stats(db: AsyncSession, user_id: int):
    stmt = select(AutoApplyLog).where(AutoApplyLog.user_id == user_id)
    result = await db.execute(stmt)
    logs = result.scalars().all()
    
    total = len(logs)
    applied = sum(1 for log in logs if log.status == 'applied')
    failed = sum(1 for log in logs if log.status == 'failed')
    captcha = sum(1 for log in logs if log.status == 'captcha_required')
    skipped = sum(1 for log in logs if log.status == 'skipped')
    
    return {
        "total": total,
        "applied": applied,
        "failed": failed,
        "captcha": captcha,
        "skipped": skipped,
        "success_rate": round((applied / total * 100) if total > 0 else 0, 1),
    }

async def mark_captcha_resolved(db: AsyncSession, event_id: int):
    stmt = update(CaptchaEvent).where(CaptchaEvent.id == event_id).values(status='solved')
    await db.execute(stmt)
    await db.commit()
    # TODO: Also set Redis flag captcha_solved_{event_id} = 1
    return True
