from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from src.constants import HandoffStatus
from src.repositories.handoffs import (
    HandoffClosed, PageConflict, PageOutOfRange,
    create_handoff, list_handoffs, read_handoff, submit_page,
)
from src.schemas.jobs import HandoffCreate, PageSubmit
from src.security.access import Actor, actor, can_write
from src.services.evidence import make_handoff_export
from src.services.profile import describe


router = APIRouter(prefix="/api/handoffs", tags=["handoffs"])


@router.get("", dependencies=[Depends(actor)])
def index(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"items": list_handoffs(limit, offset), "limit": limit, "offset": offset}


@router.post("", status_code=201)
def create(body: HandoffCreate, current: Actor = Depends(can_write)):
    return create_handoff(body.label, body.dispatch_pages, body.receipt_pages, current.email)


def require_handoff(handoff_id: UUID):
    value = read_handoff(str(handoff_id))
    if value is None:
        raise HTTPException(404, "Handoff not found")
    return value


@router.get("/{handoff_id}", dependencies=[Depends(actor)])
def detail(handoff_id: UUID):
    return require_handoff(handoff_id)


@router.post("/{handoff_id}/pages", status_code=201)
def submit(handoff_id: UUID, body: PageSubmit, response: Response, current: Actor = Depends(can_write)):
    lines = [line.model_dump(mode="json") for line in body.lines]
    try:
        result = submit_page(str(handoff_id), body.side, body.page, lines, current.email)
    except PageOutOfRange as error:
        raise HTTPException(422, str(error)) from error
    except (PageConflict, HandoffClosed) as error:
        raise HTTPException(409, str(error)) from error
    if result is None:
        raise HTTPException(404, "Handoff not found")
    if result["duplicate"]:
        response.status_code = 200
    return result


@router.get("/{handoff_id}/export", dependencies=[Depends(actor)])
def export(handoff_id: UUID):
    handoff = require_handoff(handoff_id)
    if handoff["status"] != HandoffStatus.SUCCEEDED:
        raise HTTPException(409, "Evidence is available after reconciliation completes")
    return Response(
        make_handoff_export(describe(), handoff), media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{handoff_id}.json"'},
    )
