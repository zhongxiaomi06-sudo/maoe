"""Owner-only startup checks for connected projects, without inference or project opens."""

import collections
import concurrent.futures
import json
import sys

from lab import ID, REGISTRY, binding, check, launcher, linked, private
from lab_smoke import launch, request


def inspect_project(key):
    folder = binding(key)[0]
    entry = folder / "启动.command"
    check(entry.resolve() == entry and entry.read_text() == launcher(key), "Launcher mismatch")
    with launch(key) as (port, cookie):
        code, state = request(port, cookie)
        check(
            code == 200 and state.get("lab") == key and state["linked"] and state["models"],
            "Incorrect model context",
        )
        voice_code, voice = request(port, cookie, "speech", {"action": "status"})
        check(voice_code == 200, "Speech unavailable")
        return (
            tuple(sorted(p["id"] for p in state["profiles"] if p["ready"])),
            state["media"],
            len(voice["models"]) if voice["configured"] else 0,
        )


def main():
    keys = sorted(
        p.name
        for p in private(REGISTRY).iterdir()
        if ID.fullmatch(p.name) and p.name != "maoe" and linked(p.name)
    )
    check(keys, "No connected labs")
    ports = {binding(x)[3]["port"] for x in keys}
    check(len(ports) == len(keys), "Duplicate lab ports")
    results = collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for row in pool.map(inspect_project, keys):
            results[row] += 1
    print(
        json.dumps(
            [
                dict(count=n, ready=ready, media=media, voices=voices)
                for (ready, media, voices), n in results.items()
            ]
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(str(exc) if type(exc) is ValueError else type(exc).__name__)
