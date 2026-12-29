"""Procurement API routes.

Endpoints for submitting procurement analysis requests, tracking task status
via SSE, viewing analysis history, exporting results to CSV, and deleting
sessions. All endpoints require JWT authentication and scope data to the
authenticated user.
"""

import io
import csv
import logging
import time
import uuid
from sqlalchemy import select
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse, JSONResponse
import json
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import async_session_factory, get_db
from app.auth import get_current_user
from app.queue import task_channel
from app.models.task import ProcurementTask
from app.models.procurement import ProcurementSession
from app.services.procurement_service import ProcurementService
from app.schemas.procurement_schema import (
    TaskAcceptedResponse,
    TaskStatusResponse,
    ProcurementHistorySessionResponse,
    ProcurementHistoryPaginatedResponse,
    ProcurementRequest as ProcurementRequestSchema,
)

logger = logging.getLogger(__name__)
# Seconds between keep-alives (and status re-checks) on the live-update stream
SSE_HEARTBEAT_SECONDS = 15

router = APIRouter(prefix="/api/procurement", tags=["Procurement"])

@router.post("/analyze", response_model=TaskAcceptedResponse)
async def analyze_procurement(
    payload: ProcurementRequestSchema,
    request: Request,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Submit a procurement analysis request.

    If an identical request was recently processed (cache hit), returns the
    cached result immediately. Otherwise, enqueues a background ARQ job
    and returns a ``task_id`` for polling or SSE subscription.

    Returns:
        TaskAcceptedResponse: Contains ``task_id`` and initial ``status``.

    Raises:
        422: If request payload fails Pydantic validation (e.g. weights don't sum to 1.0).
        401: If the user is not authenticated.
    """
    result = await ProcurementService.analyze(
        payload, 
        current_user["user_id"], 
        request.app.state.arq_pool, 
        db
    )
    return TaskAcceptedResponse(**result)


@router.get("/status/{task_id}", response_model=TaskStatusResponse)
async def get_task_status(
    task_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Poll the current status of a background procurement task.

    Args:
        task_id: UUID of the task returned by ``/analyze``.

    Returns:
        TaskStatusResponse: Contains ``status`` ('pending' | 'processing' | 'completed' | 'failed')
        and ``result`` (populated only when status is 'completed').

    Raises:
        404: If the task does not exist or belongs to another user.
    """
    result = await db.execute(
        select(ProcurementTask).where(
            ProcurementTask.id == task_id,
            ProcurementTask.user_id == current_user["user_id"]
        )
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    return TaskStatusResponse(
        task_id=task.id,
        status=task.status,
        result=task.result if task.status == "completed" else None
    )


@router.get("/events/{task_id}")
async def task_events(
    task_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """
    Server-Sent Events (SSE) endpoint for real-time task updates.
    """
    async def read_status():
        """Return a finished task's event, None while it runs, or raise LookupError."""
        async with async_session_factory() as session:
            task = await session.scalar(
                select(ProcurementTask).where(
                    ProcurementTask.id == task_id,
                    ProcurementTask.user_id == current_user["user_id"],
                )
            )
        if not task:
            raise LookupError
        if task.status in ("completed", "failed"):
            return {"status": task.status, "result": task.result}
        return None

    async def event_generator():
        # Subscribe before reading the status, so an update in between isn't missed
        channel = task_channel(task_id)
        async with request.app.state.arq_pool.pubsub() as pubsub:
            await pubsub.subscribe(channel)
            try:
                last_check = float("-inf")
                while not await request.is_disconnected():
                    if time.monotonic() - last_check >= SSE_HEARTBEAT_SECONDS:
                        finished = await read_status()
                        if finished:
                            yield f"data: {json.dumps(finished)}\n\n"
                            return
                        # A queued or paced analysis can be silent for a while;
                        # without traffic, proxies close the connection.
                        yield ": keep-alive\n\n"
                        last_check = time.monotonic()

                    message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                    if message:
                        data = message["data"].decode("utf-8")
                        yield f"data: {data}\n\n"
                        if json.loads(data).get("status") in ("completed", "failed"):
                            return
            except LookupError:
                yield f"data: {json.dumps({'error': 'Task not found'})}\n\n"
            finally:
                await pubsub.unsubscribe(channel)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"  # Disable buffering for Nginx/Cloudflare
        }
    )


@router.get("/history", response_model=ProcurementHistoryPaginatedResponse)
async def get_procurement_history(
    limit: int = 10,
    offset: int = 0,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve paginated procurement analysis history for the authenticated user.

    Args:
        limit: Maximum number of sessions to return (default 10).
        offset: Number of sessions to skip for pagination.

    Returns:
        ProcurementHistoryPaginatedResponse: Contains ``total`` count and ``items`` list.
    """
    total, sessions = await ProcurementService.get_history(current_user["user_id"], limit, offset, db)
    
    response = []
    for s in sessions:
        vendor_dicts = []
        for v in s.vendor_results:
            vendor_dicts.append({
                **(v.details or {}),
                "vendor_id": v.vendor_id or v.id,
                "vendor_name": v.vendor_name,
                "final_score": v.final_score,
                "risk_score": v.risk_score,
                "reliability_score": v.reliability_score,
                "cost_score": v.cost_score,
                "rank": v.rank,
                "risk_reasoning": v.explanation,
            })
            
        results_obj = {
            "ranked_vendors": vendor_dicts,
            "total_vendors_evaluated": len(vendor_dicts),
            "ai_explanation": s.ai_explanation,
            "scoring_weights_used": s.scoring_weights,
            "product_name": s.product_name,
            "product_category": s.category,
            "budget_usd": s.budget,
            "payment_terms": s.payment_terms,
            "shipping_destination": s.shipping_destination,
            "incoterms": s.incoterms,
            "delivery_deadline_days": s.delivery_deadline_days,
            "vendor_region_preference": s.vendor_region_preference,
        }
        
        response.append(ProcurementHistorySessionResponse(
            id=s.id,
            timestamp=s.created_at.isoformat(),
            product_name=s.product_name,
            category=s.category,
            status=s.status,
            results=results_obj,
        ))

    return ProcurementHistoryPaginatedResponse(total=total, items=response)


@router.delete("/history/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_procurement_session(
    session_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Delete a procurement session and its associated vendor results.

    Args:
        session_id: UUID of the session to delete.

    Returns:
        204 No Content on success.

    Raises:
        404: If the session does not exist or belongs to another user.
    """
    success = await ProcurementService.delete_session(session_id, current_user["user_id"], db)
    if not success:
        raise HTTPException(status_code=404, detail="Session not found or forbidden")
    return None


@router.get("/export/{session_id}")
async def export_procurement_results(
    session_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Export procurement results as a CSV file.
    Only accessible by the owner of the session.
    """
    from sqlalchemy.orm import selectinload
    
    # 1. Fetch the session and its results
    result = await db.execute(
        select(ProcurementSession)
        .where(
            ProcurementSession.id == session_id,
            ProcurementSession.user_id == current_user["user_id"]
        )
        .options(selectinload(ProcurementSession.vendor_results))
    )
    session = result.scalar_one_or_none()
    
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="Session not found or access denied"
        )
    
    # 2. Generate CSV using utility
    from app.utils.export import ProcurementExporter
    output = ProcurementExporter.generate_csv(session)
    
    # 3. Stream back
    # Sanitize filename
    safe_product_name = "".join([c if c.isalnum() else "_" for c in session.product_name])
    filename = f"procurement_results_{safe_product_name}_{session_id[:8]}.csv"
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )