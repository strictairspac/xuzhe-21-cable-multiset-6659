from src.encoding import canonical


def make_export(profile: dict, run: dict) -> str:
    return canonical({
        "project": profile["project"], "direction": profile["direction"],
        "run_id": run["id"], "input_id": run["input_id"], "checksum": run["checksum"],
        "evidence": run["evidence"],
    })


def make_handoff_export(profile: dict, handoff: dict) -> str:
    return canonical({
        "project": profile["project"], "direction": profile["direction"],
        "handoff_id": handoff["id"], "label": handoff["label"], "checksum": handoff["checksum"],
        "evidence": handoff["evidence"],
    })
