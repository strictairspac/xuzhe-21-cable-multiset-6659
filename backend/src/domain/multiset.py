from collections import Counter


def assert_differences(dispatch, receipt, missing, surplus):
    def counts(records):
        return Counter((record.bay, record.cable, record.meters, record.seal) for record in records)

    shipped, received = counts(dispatch), counts(receipt)
    assert Counter(map(tuple, missing)) == shipped - received, "SQL missing rows disagree with manifest"
    assert Counter(map(tuple, surplus)) == received - shipped, "SQL surplus rows disagree with manifest"


def summarize(rows):
    copies = Counter(map(tuple, rows))
    return [
        {"bay": bay, "cable": cable, "meters": meters, "seal": seal, "pieces": copies[bay, cable, meters, seal]}
        for bay, cable, meters, seal in sorted(copies, key=lambda row: (*row[:3], row[3] or ""))
    ]
