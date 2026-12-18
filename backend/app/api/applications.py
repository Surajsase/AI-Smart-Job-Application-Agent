from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import User
from app.auth.dependencies import get_current_user
from app.schemas.application import AutoApplyConfig, AutoApplyResponse
from app.services import application_service
import asyncio

router = APIRouter()

@router.post("/auto-apply", response_model=AutoApplyResponse)
async def start_auto_apply(
    config: AutoApplyConfig,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    return await application_service.launch_auto_apply_task(db, current_user.id, config.model_dump())

@router.post("/auto-apply/stop")
async def stop_auto_apply(
    session_id: str,
    current_user: User = Depends(get_current_user)
):
    await application_service.stop_auto_apply_task(session_id)
    return {"status": "stopping"}

@router.get("/auto-apply/status")
async def get_auto_apply_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    return await application_service.get_auto_apply_stats(db, current_user.id)

@router.post("/captcha/{event_id}/resolve")
async def resolve_captcha(
    event_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    await application_service.mark_captcha_resolved(db, event_id)
    return {"status": "resolved"}

@router.websocket("/ws/auto-apply/{session_id}")
async def auto_apply_websocket(websocket: WebSocket, session_id: str):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_text(f"Message text was: {data}")
    except WebSocketDisconnect:
        pass
