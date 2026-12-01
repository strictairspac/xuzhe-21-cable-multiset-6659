from sqlalchemy import and_, func, or_, select

from src.constants import Action, HandoffStatus, LEASE_MS, MAX_ATTEMPTS, Status
from src.database import engine
from src.domain.paged import SIDES, build_evidence, fold_lines
from src.encoding import checksum, new_id, now_ms
from src.models import handoff_jobs, handoff_pages, handoff_results, handoffs
from src.repositories.audit import record


class PageConflict(Exception):
    """The same page was already reported with different content."""


class PageOutOfRange(Exception):
    """The page number is outside the declared page count for its side."""


class HandoffClosed(Exception):
    """The handoff already collected every declared page and left collecting."""


class StaleClaim(Exception):
    """The worker lost the reconciliation lease while folding pages."""


def _received_counts(connection, handoff_id: str) -> dict:
    rows = connection.execute(
        select(handoff_pages.c.side, func.count())
        .where(handoff_pages.c.handoff_id == handoff_id)
        .group_by(handoff_pages.c.side)
    ).all()
    counts = {side: 0 for side in SIDES}
    for side, amount in rows:
        counts[side] = amount
    return counts


def _enqueue_if_complete(connection, handoff, actor: str) -> str:
    counts = _received_counts(connection, handoff["id"])
    complete = (
        counts["dispatch"] >= handoff["dispatch_pages"]
        and counts["receipt"] >= handoff["receipt_pages"]
    )
    if not complete or handoff["status"] != HandoffStatus.COLLECTING:
        return handoff["status"]
    connection.execute(handoff_jobs.insert().values(
        handoff_id=handoff["id"], status=Status.QUEUED, attempts=0, created_at_ms=now_ms(),
    ))
    connection.execute(handoffs.update().where(handoffs.c.id == handoff["id"]).values(
        status=HandoffStatus.RECONCILING,
    ))
    record(connection, actor, Action.HANDOFF_QUEUE, handoff["id"])
    return HandoffStatus.RECONCILING


def create_handoff(label: str, dispatch_pages: int, receipt_pages: int, owner: str):
    row = {
        "id": new_id(), "label": label, "owner": owner,
        "dispatch_pages": dispatch_pages, "receipt_pages": receipt_pages,
        "status": HandoffStatus.COLLECTING, "created_at_ms": now_ms(),
    }
    with engine.begin() as connection:
        connection.execute(handoffs.insert().values(**row))
        record(connection, owner, Action.NEW_HANDOFF, row["id"])
        row["status"] = _enqueue_if_complete(connection, row, owner)
    return read_handoff(row["id"])


def submit_page(handoff_id: str, side: str, page: int, lines: list, actor: str):
    fold = fold_lines(lines)
    page_checksum = checksum(fold)
    with engine.begin() as connection:
        handoff = connection.execute(
            select(handoffs).where(handoffs.c.id == handoff_id).with_for_update()
        ).mappings().first()
        if handoff is None:
            return None
        declared = handoff["dispatch_pages"] if side == "dispatch" else handoff["receipt_pages"]
        if not 1 <= page <= declared:
            raise PageOutOfRange(f"Page {page} is outside the declared {side} page count {declared}")
        existing = connection.execute(
            select(handoff_pages).where(
                handoff_pages.c.handoff_id == handoff_id,
                handoff_pages.c.side == side,
                handoff_pages.c.page == page,
            )
        ).mappings().first()
        duplicate = existing is not None
        if duplicate:
            if existing["checksum"] != page_checksum:
                raise PageConflict(f"Page {side} {page} was already reported with different content")
        else:
            if handoff["status"] != HandoffStatus.COLLECTING:
                raise HandoffClosed("Every declared page is already reported; reconciliation is underway")
            connection.execute(handoff_pages.insert().values(
                handoff_id=handoff_id, side=side, page=page, checksum=page_checksum,
                pieces=len(lines), lines=lines, created_at_ms=now_ms(),
            ))
            record(connection, actor, Action.HANDOFF_PAGE, handoff_id)
        status = _enqueue_if_complete(connection, handoff, actor)
        counts = _received_counts(connection, handoff_id)
    return {
        "handoff_id": handoff_id, "side": side, "page": page,
        "checksum": existing["checksum"] if duplicate else page_checksum,
        "pieces": existing["pieces"] if duplicate else len(lines),
        "duplicate": duplicate, "status": status,
        "dispatch_received": counts["dispatch"], "receipt_received": counts["receipt"],
    }


def read_handoff(handoff_id: str):
    with engine.connect() as connection:
        handoff = connection.execute(
            select(handoffs).where(handoffs.c.id == handoff_id)
        ).mappings().first()
        if handoff is None:
            return None
        pages = connection.execute(
            select(handoff_pages.c.side, handoff_pages.c.page)
            .where(handoff_pages.c.handoff_id == handoff_id)
        ).all()
        evidence = connection.execute(
            select(handoff_results).where(handoff_results.c.handoff_id == handoff_id)
        ).mappings().first()
    received = {side: set() for side in SIDES}
    for row in pages:
        received[row.side].add(row.page)
    value = dict(handoff)
    value["dispatch_received"] = len(received["dispatch"])
    value["receipt_received"] = len(received["receipt"])
    value["dispatch_missing"] = sorted(set(range(1, handoff["dispatch_pages"] + 1)) - received["dispatch"])
    value["receipt_missing"] = sorted(set(range(1, handoff["receipt_pages"] + 1)) - received["receipt"])
    value["evidence"] = evidence["evidence"] if evidence else None
    value["checksum"] = evidence["checksum"] if evidence else None
    return value


def list_handoffs(limit: int, offset: int):
    query = select(handoffs).order_by(handoffs.c.created_at_ms.desc(), handoffs.c.id.desc())
    with engine.connect() as connection:
        rows = [dict(row) for row in connection.execute(query.limit(limit).offset(offset)).mappings()]
        if not rows:
            return rows
        counts = {}
        counted = connection.execute(
            select(handoff_pages.c.handoff_id, handoff_pages.c.side, func.count())
            .where(handoff_pages.c.handoff_id.in_([row["id"] for row in rows]))
            .group_by(handoff_pages.c.handoff_id, handoff_pages.c.side)
        ).all()
        for handoff_id, side, amount in counted:
            counts.setdefault(handoff_id, {side: 0 for side in SIDES})[side] = amount
    for row in rows:
        tally = counts.get(row["id"], {side: 0 for side in SIDES})
        row["dispatch_received"] = tally["dispatch"]
        row["receipt_received"] = tally["receipt"]
    return rows


def claim_next_job():
    with engine.begin() as connection:
        now = now_ms()
        claimable = or_(
            handoff_jobs.c.status == Status.QUEUED,
            and_(handoff_jobs.c.status == Status.RUNNING, handoff_jobs.c.lease_at_ms <= now),
        )
        query = select(handoff_jobs).where(claimable).order_by(
            handoff_jobs.c.created_at_ms, handoff_jobs.c.handoff_id
        )
        job = connection.execute(query.limit(1).with_for_update(skip_locked=True)).mappings().first()
        if job is None:
            return None
        handoff_id = job["handoff_id"]
        if job["attempts"] >= MAX_ATTEMPTS:
            connection.execute(handoff_jobs.update().where(handoff_jobs.c.handoff_id == handoff_id).values(
                status=Status.FAILED, finished_at_ms=now, claim=None, lease_at_ms=None,
                error="Reconciliation lease expired repeatedly",
            ))
            _finish_handoff(connection, handoff_id, HandoffStatus.FAILED)
            return None
        claim = new_id()
        connection.execute(handoff_jobs.update().where(handoff_jobs.c.handoff_id == handoff_id).values(
            status=Status.RUNNING, attempts=job["attempts"] + 1, claim=claim, lease_at_ms=now + LEASE_MS,
        ))
        return handoff_id, claim


def _finish_handoff(connection, handoff_id: str, status: HandoffStatus) -> None:
    handoff = connection.execute(select(handoffs).where(handoffs.c.id == handoff_id)).mappings().one()
    connection.execute(handoffs.update().where(handoffs.c.id == handoff_id).values(
        status=status, finished_at_ms=now_ms(),
    ))
    record(connection, handoff["owner"], Action.HANDOFF_COMPLETE, handoff_id)


def _locked_job(connection, handoff_id: str, claim: str):
    return connection.execute(
        select(handoff_jobs.c.handoff_id).where(
            handoff_jobs.c.handoff_id == handoff_id,
            handoff_jobs.c.claim == claim,
            handoff_jobs.c.status == Status.RUNNING,
        ).with_for_update()
    ).first()


def fold_pending_pages(handoff_id: str, claim: str, batch_size: int) -> int:
    """Fold one batch of not-yet-computed pages. Pages that already have a fold
    are skipped without touching their original lines, so an interrupted run
    resumes from the checkpoint instead of re-reading reported records."""
    with engine.begin() as connection:
        if _locked_job(connection, handoff_id, claim) is None:
            raise StaleClaim(handoff_id)
        pending = connection.execute(
            select(handoff_pages.c.side, handoff_pages.c.page, handoff_pages.c.lines)
            .where(handoff_pages.c.handoff_id == handoff_id, handoff_pages.c.fold.is_(None))
            .order_by(handoff_pages.c.side, handoff_pages.c.page)
            .limit(batch_size)
        ).mappings().all()
        folded_at = now_ms()
        for row in pending:
            connection.execute(handoff_pages.update().where(
                handoff_pages.c.handoff_id == handoff_id,
                handoff_pages.c.side == row["side"],
                handoff_pages.c.page == row["page"],
            ).values(fold=fold_lines(row["lines"]), folded_at_ms=folded_at))
        return len(pending)


def complete_job(handoff_id: str, claim: str) -> bool:
    with engine.begin() as connection:
        if _locked_job(connection, handoff_id, claim) is None:
            return False
        pending = connection.execute(
            select(func.count()).select_from(handoff_pages).where(
                handoff_pages.c.handoff_id == handoff_id, handoff_pages.c.fold.is_(None)
            )
        ).scalar_one()
        if pending:
            raise RuntimeError(f"{pending} reported pages are not folded for handoff {handoff_id}")
        handoff = connection.execute(select(handoffs).where(handoffs.c.id == handoff_id)).mappings().one()
        folds = {side: [] for side in SIDES}
        rows = connection.execute(
            select(handoff_pages.c.side, handoff_pages.c.fold)
            .where(handoff_pages.c.handoff_id == handoff_id)
        ).all()
        for side, fold in rows:
            folds[side].append(fold)
        evidence = build_evidence(connection, handoff, folds["dispatch"], folds["receipt"])
        connection.execute(handoff_results.insert().values(
            handoff_id=handoff_id, checksum=checksum(evidence), evidence=evidence,
        ))
        connection.execute(handoff_jobs.update().where(handoff_jobs.c.handoff_id == handoff_id).values(
            status=Status.SUCCEEDED, finished_at_ms=now_ms(), claim=None, lease_at_ms=None,
        ))
        _finish_handoff(connection, handoff_id, HandoffStatus.SUCCEEDED)
        return True


def fail_job(handoff_id: str, claim: str, error: str) -> bool:
    with engine.begin() as connection:
        updated = connection.execute(handoff_jobs.update().where(
            handoff_jobs.c.handoff_id == handoff_id,
            handoff_jobs.c.claim == claim,
            handoff_jobs.c.status == Status.RUNNING,
        ).values(
            status=Status.FAILED, finished_at_ms=now_ms(), claim=None, lease_at_ms=None, error=error,
        )).rowcount
        if updated != 1:
            return False
        _finish_handoff(connection, handoff_id, HandoffStatus.FAILED)
        return True
