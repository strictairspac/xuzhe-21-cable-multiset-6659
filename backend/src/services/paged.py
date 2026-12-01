import logging

from src.config import HANDOFF_FOLD_BATCH
from src.repositories.handoffs import (
    StaleClaim, claim_next_job, complete_job, fail_job, fold_pending_pages,
)


logger = logging.getLogger(__name__)


def execute_next_handoff() -> bool:
    claimed = claim_next_job()
    if claimed is None:
        return False
    handoff_id, claim = claimed
    try:
        while fold_pending_pages(handoff_id, claim, HANDOFF_FOLD_BATCH):
            pass
        if not complete_job(handoff_id, claim):
            logger.warning("Ignoring reconciliation for expired claim on handoff %s", handoff_id)
    except StaleClaim:
        logger.warning("Lost reconciliation claim on handoff %s", handoff_id)
    except Exception:
        logger.exception("Reconciliation failed for handoff %s", handoff_id)
        fail_job(handoff_id, claim, "Reconciliation failed. See worker logs.")
    return True
