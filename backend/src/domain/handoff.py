from collections import defaultdict


def relocation_candidates(missing, surplus):
    by_mark = defaultdict(list)
    for line in surplus:
        key = (line["cable"], line["meters"], line["seal"])
        by_mark[key].append([line["bay"], line["pieces"]])

    proposals = []
    for line in missing:
        key = (line["cable"], line["meters"], line["seal"])
        remaining = line["pieces"]
        for candidate in by_mark[key]:
            moved = min(remaining, candidate[1])
            if moved:
                proposals.append({"from_bay": candidate[0], "to_bay": line["bay"],
                                  "cable": key[0], "meters": key[1], "seal": key[2], "pieces": moved})
                remaining -= moved
                candidate[1] -= moved
    return proposals
