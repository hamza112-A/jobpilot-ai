import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_http_client
from app.discovery.service import run_discovery
from app.models import TriggeredBy

router = APIRouter(prefix="/discovery", tags=["discovery"])


@router.post("/run")
async def trigger_discovery(
    db: Session = Depends(get_db),
    client: httpx.AsyncClient = Depends(get_http_client),
) -> dict:
    """Manually trigger one discovery run across all configured sources.

    Always returns 200 with a per-source breakdown, even if one or
    more sources failed - a source failure is reported, not raised, so
    that a partial result is never mistaken for a crashed request.
    """
    return await run_discovery(db, client, triggered_by=TriggeredBy.manual)
