def cable(bay, cable, meters, seal=None):
    return {"bay": bay, "cable": cable, "meters": meters, "seal": seal}


SAMPLE = {
    "dispatch": [cable("B1", "H07", 6), cable("B1", "H07", 6), cable("B1", "G12", 9, "blue"),
                 cable("B2", "H07", 4, "red")],
    "receipt": [cable("B1", "H07", 6), cable("B1", "G12", 9, "blue"), cable("B3", "H07", 4, "red")],
}
