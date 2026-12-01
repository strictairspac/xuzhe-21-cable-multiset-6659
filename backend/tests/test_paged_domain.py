from src.domain.handoff import relocation_candidates
from src.domain.paged import counts_to_lines, diff_counts, fold_lines, sum_folds
from src.encoding import checksum


def cable(bay, cable, meters, seal=None):
    return {"bay": bay, "cable": cable, "meters": meters, "seal": seal}


def test_fold_counts_identical_segments_piece_by_piece():
    page = [cable("B1", "H07", 6), cable("B1", "H07", 6), cable("B1", "G12", 9, "blue")]
    assert fold_lines(page) == [
        {"bay": "B1", "cable": "G12", "meters": 9, "seal": "blue", "pieces": 1},
        {"bay": "B1", "cable": "H07", "meters": 6, "seal": None, "pieces": 2},
    ]


def test_fold_checksum_ignores_line_order():
    first = [cable("B1", "H07", 6), cable("B1", "H07", 6), cable("B2", "H07", 4, "red")]
    second = [cable("B2", "H07", 4, "red"), cable("B1", "H07", 6), cable("B1", "H07", 6)]
    assert checksum(fold_lines(first)) == checksum(fold_lines(second))


def test_fold_checksum_changes_with_content():
    first = [cable("B1", "H07", 6)]
    changed = [cable("B1", "H07", 7)]
    assert checksum(fold_lines(first)) != checksum(fold_lines(changed))


def test_cross_page_cancellation_and_unsealed_pieces():
    dispatch = [
        fold_lines([cable("B1", "H07", 6), cable("B1", "H07", 6)]),
        fold_lines([cable("B2", "H07", 4, "red"), cable("B1", "G12", 9, "blue")]),
    ]
    receipt = [
        fold_lines([cable("B1", "H07", 6)]),
        fold_lines([cable("B1", "H07", 6), cable("B1", "G12", 9, "blue"), cable("B3", "H07", 4, "red")]),
    ]
    missing, surplus = diff_counts(sum_folds(dispatch), sum_folds(receipt))
    assert missing == [{"bay": "B2", "cable": "H07", "meters": 4, "seal": "red", "pieces": 1}]
    assert surplus == [{"bay": "B3", "cable": "H07", "meters": 4, "seal": "red", "pieces": 1}]
    assert relocation_candidates(missing, surplus) == [
        {"from_bay": "B3", "to_bay": "B2", "cable": "H07", "meters": 4, "seal": "red", "pieces": 1}
    ]


def test_partial_shortage_keeps_piece_granularity():
    dispatch = [fold_lines([cable("B1", "H07", 6)] * 3)]
    receipt = [fold_lines([cable("B1", "H07", 6)] * 2)]
    missing, surplus = diff_counts(sum_folds(dispatch), sum_folds(receipt))
    assert missing == [{"bay": "B1", "cable": "H07", "meters": 6, "seal": None, "pieces": 1}]
    assert surplus == []


def test_balanced_sides_have_no_difference():
    dispatch = [fold_lines([cable("B1", "H07", 6), cable("B2", "G12", 9, "blue")])]
    receipt = [fold_lines([cable("B2", "G12", 9, "blue")]), fold_lines([cable("B1", "H07", 6)])]
    missing, surplus = diff_counts(sum_folds(dispatch), sum_folds(receipt))
    assert missing == [] and surplus == []


def test_counts_to_lines_sorts_unsealed_first():
    counts = sum_folds([fold_lines([cable("B1", "H07", 6, "red"), cable("B1", "H07", 6)])])
    assert [line["seal"] for line in counts_to_lines(counts)] == [None, "red"]
