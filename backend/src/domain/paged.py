from collections import Counter

from sqlalchemy import text

from .handoff import relocation_candidates


SIDES = ("dispatch", "receipt")
COLUMNS = "bay, cable, meters, seal"


def _sort_key(key):
    return (key[0], key[1], key[2], key[3] or "")


def counts_to_lines(counts):
    return [
        {"bay": bay, "cable": cable, "meters": meters, "seal": seal, "pieces": pieces}
        for (bay, cable, meters, seal), pieces in sorted(counts.items(), key=lambda item: _sort_key(item[0]))
    ]


def fold_lines(lines):
    """Fold one page into a canonical multiset. Identical short segments on the
    same page stay individual pieces; the fold only groups them for storage."""
    counts = Counter((line["bay"], line["cable"], line["meters"], line["seal"]) for line in lines)
    return counts_to_lines(counts)


def sum_folds(folds):
    total = Counter()
    for fold in folds:
        for line in fold:
            total[(line["bay"], line["cable"], line["meters"], line["seal"])] += line["pieces"]
    return total


def diff_counts(dispatch_counts, receipt_counts):
    """Multiset difference across pages: same bay/cable/meters/seal pieces cancel
    each other no matter which page they were reported on, unsealed included."""
    missing = counts_to_lines(dispatch_counts - receipt_counts)
    surplus = counts_to_lines(receipt_counts - dispatch_counts)
    return missing, surplus


def _expand(folds):
    rows = []
    for fold in folds:
        for line in fold:
            rows.extend(
                {"bay": line["bay"], "cable": line["cable"], "meters": line["meters"], "seal": line["seal"]}
                for _ in range(line["pieces"])
            )
    return rows


def _lines_to_counter(lines):
    return Counter(
        (line["bay"], line["cable"], line["meters"], line["seal"])
        for line in lines
        for _ in range(line["pieces"])
    )


def _subtract(connection, left, right):
    return connection.exec_driver_sql(
        f"SELECT {COLUMNS} FROM {left} EXCEPT ALL SELECT {COLUMNS} FROM {right}"
    ).all()


def _assert_sql_matches(connection, dispatch_folds, receipt_folds, missing, surplus):
    for table, folds in (("recon_dispatch", dispatch_folds), ("recon_receipt", receipt_folds)):
        connection.exec_driver_sql(
            f"CREATE TEMP TABLE {table} (bay text, cable text, meters integer, seal text) ON COMMIT DROP"
        )
        rows = _expand(folds)
        if rows:
            connection.execute(
                text(f"INSERT INTO {table} ({COLUMNS}) VALUES (:bay, :cable, :meters, :seal)"), rows
            )
    sql_missing = _subtract(connection, "recon_dispatch", "recon_receipt")
    sql_surplus = _subtract(connection, "recon_receipt", "recon_dispatch")
    assert Counter(map(tuple, sql_missing)) == _lines_to_counter(missing), "SQL missing rows disagree with page folds"
    assert Counter(map(tuple, sql_surplus)) == _lines_to_counter(surplus), "SQL surplus rows disagree with page folds"


def build_evidence(connection, handoff, dispatch_folds, receipt_folds):
    dispatch_counts = sum_folds(dispatch_folds)
    receipt_counts = sum_folds(receipt_folds)
    missing, surplus = diff_counts(dispatch_counts, receipt_counts)
    _assert_sql_matches(connection, dispatch_folds, receipt_folds, missing, surplus)
    return {
        "dispatch_pages": handoff["dispatch_pages"],
        "receipt_pages": handoff["receipt_pages"],
        "dispatch_pieces": sum(dispatch_counts.values()),
        "receipt_pieces": sum(receipt_counts.values()),
        "missing": missing,
        "surplus": surplus,
        "relocations": relocation_candidates(missing, surplus),
        "action": "inspect" if missing or surplus else "sign_off",
    }
