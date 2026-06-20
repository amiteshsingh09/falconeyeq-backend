import hashlib
import json

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_admin
from app.common.exceptions import ForbiddenException, NotFoundException
from app.common.pagination import PaginationParams
from app.database import get_db
from app.webhook import service
from app.webhook.hmac import verify_webhook_signature
from app.webhook.schemas import IngestionSessionOut, TransactionRow, WebhookIngestResponse

router = APIRouter()


@router.post("/ingest", response_model=WebhookIngestResponse, status_code=202)
async def ingest(
    request: Request,
    x_org_slug: str = Header(..., alias="X-Org-Slug"),
    db: AsyncSession = Depends(get_db),
):
    # ── 1. Resolve organisation ───────────────────────────────────────────────
    org = await service.get_org_by_slug(x_org_slug, db)
    if not org:
        raise NotFoundException("Organisation not found")

    # ── 2. IP whitelist check ─────────────────────────────────────────────────
    if org["webhook_ips"]:
        client_ip = request.client.host
        if client_ip not in org["webhook_ips"]:
            raise ForbiddenException("IP not whitelisted")

    # ── 3. HMAC signature verification ───────────────────────────────────────
    body = await verify_webhook_signature(request, org["webhook_secret"])

    # ── 4. Parse payload (supports flat list OR {"transactions": [...]}) ──────
    raw = json.loads(body)
    if isinstance(raw, list):
        rows_raw = raw
    elif isinstance(raw, dict) and "transactions" in raw:
        rows_raw = raw["transactions"]
    else:
        rows_raw = raw if isinstance(raw, list) else [raw]

    rows = [TransactionRow(**r) for r in rows_raw]

    # ── 5. Compute batch hash for deduplication ───────────────────────────────
    #    Hash is built from sorted reference IDs — same batch = same hash
    batch_hash = hashlib.sha256(
        json.dumps(
            sorted(r.reference for r in rows)
        ).encode()
    ).hexdigest()

    # ── 6. Reject duplicate batches (bank accidentally resent) ───────────────
    if await service.check_duplicate_batch(batch_hash, str(org["id"]), db):
        return WebhookIngestResponse(
            session_id="duplicate",
            batch_id="duplicate",
            accepted=0,
            rejected=0,
            status="DUPLICATE_BATCH",
        )

    # ── 7. Bulk ingest — 3 DB queries total, 1 commit ─────────────────────────
    session_id, batch_id, accepted, rejected = await service.ingest_batch(
        rows=rows,
        org_id=str(org["id"]),
        batch_hash=batch_hash,
        db=db,
    )

    return WebhookIngestResponse(
        session_id=session_id,
        batch_id=batch_id,
        accepted=accepted,
        rejected=rejected,
        status="PROCESSING",
    )


@router.get("/sessions")
async def list_sessions(
    pagination: PaginationParams = Depends(),
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import text

    result = await db.execute(
        text("""
            SELECT *, COUNT(*) OVER() AS total
            FROM ingestion_sessions
            WHERE org_id = :org_id
            ORDER BY started_at DESC
            LIMIT :limit OFFSET :offset
        """),
        {"org_id": str(user["org_id"]), "limit": pagination.limit, "offset": pagination.offset},
    )
    rows = result.mappings().all()
    total = rows[0]["total"] if rows else 0
    return {
        "items": [dict(r) for r in rows],
        "total": total,
        "page": pagination.page,
        "limit": pagination.limit,
    }


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: str,
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import text

    result = await db.execute(
        text("SELECT * FROM ingestion_sessions WHERE id = :id AND org_id = :org_id"),
        {"id": session_id, "org_id": str(user["org_id"])},
    )
    row = result.mappings().first()
    if not row:
        raise NotFoundException("Session not found")
    return dict(row)


@router.get("/batches")
async def list_batches(
    pagination: PaginationParams = Depends(),
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """List all ingestion batches — includes failed/retrying batches for monitoring."""
    from sqlalchemy import text

    result = await db.execute(
        text("""
            SELECT *, COUNT(*) OVER() AS total
            FROM ingestion_batches
            WHERE org_id = :org_id
            ORDER BY received_at DESC
            LIMIT :limit OFFSET :offset
        """),
        {"org_id": str(user["org_id"]), "limit": pagination.limit, "offset": pagination.offset},
    )
    rows = result.mappings().all()
    total = rows[0]["total"] if rows else 0
    return {
        "items": [dict(r) for r in rows],
        "total": total,
        "page": pagination.page,
        "limit": pagination.limit,
    }


@router.get("/batches/dead")
async def list_dead_batches(
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Dead Letter Queue — batches that failed all 3 retries. Ops team endpoint."""
    from sqlalchemy import text

    result = await db.execute(
        text("""
            SELECT id, total_rows, last_error, attempt_count, received_at, completed_at
            FROM ingestion_batches
            WHERE org_id = :org_id AND status = 'DEAD'
            ORDER BY received_at DESC
        """),
        {"org_id": str(user["org_id"])},
    )
    return {"items": [dict(r) for r in result.mappings().all()]}


@router.get("/failed-rows")
async def list_failed_rows(
    batch_id: str = None,
    pagination: PaginationParams = Depends(),
    user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Individual failed rows — for ops investigation and manual reprocessing."""
    from sqlalchemy import text

    filters = "org_id = :org_id AND resolved = FALSE"
    params = {"org_id": str(user["org_id"]), "limit": pagination.limit, "offset": pagination.offset}

    if batch_id:
        filters += " AND batch_id = :batch_id"
        params["batch_id"] = batch_id

    result = await db.execute(
        text(f"""
            SELECT *, COUNT(*) OVER() AS total
            FROM failed_rows
            WHERE {filters}
            ORDER BY created_at DESC
            LIMIT :limit OFFSET :offset
        """),
        params,
    )
    rows = result.mappings().all()
    total = rows[0]["total"] if rows else 0
    return {
        "items": [dict(r) for r in rows],
        "total": total,
        "page": pagination.page,
        "limit": pagination.limit,
    }
