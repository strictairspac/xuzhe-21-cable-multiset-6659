from sqlalchemy import Engine

from .handoff import relocation_candidates
from .inputs import Payload
from .multiset import assert_differences, summarize
from .sql import sql_differences


def compute(payload: Payload, db: Engine) -> dict:
    with db.begin() as connection:
        missing_rows, surplus_rows = sql_differences(connection, payload)
    assert_differences(payload.dispatch, payload.receipt, missing_rows, surplus_rows)
    missing, surplus = summarize(missing_rows), summarize(surplus_rows)
    return {
        "dispatch_pieces": len(payload.dispatch), "receipt_pieces": len(payload.receipt),
        "missing": missing, "surplus": surplus, "relocations": relocation_candidates(missing, surplus),
        "action": "inspect" if missing or surplus else "sign_off",
    }
