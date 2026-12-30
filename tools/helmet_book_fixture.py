"""Synthetic two-chapter request built entirely from the engine test fixtures."""

import base64
import hashlib

from helmet_collection_fixture import fixture as collection_fixture
from helmet_heating_test import fixture as heating_fixture

# A lossless 16x16 RGB (30,83,74) test swatch, independent of both original WebPs.
_BACKGROUND = "UklGRh4AAABXRUJQVlA4TBEAAAAvD8ADAAfQqXpUqf+BiOh/AAA="


def _chapters():
    first = collection_fixture(True)
    second = heating_fixture()
    drags = [[s for s in plan["steps"] if s["action"] == "drag"]
             for plan in first.pop("plans")]
    del first["input"], first["proofs"], second["plans"]

    # Keep each chapter's own aliases. Only the repeated stamp and paper share origins.
    stamp = first["chapter"]["repeat"]
    keys = [row["key"] for row in first["assets"]]
    for i, j in ((keys.index(stamp), 1), (9, 8)):
        row = first["assets"][i]
        second["images"][j] = first["images"][i]
        second["assets"][j].update(origin=row["origin"], sha256=row["sha256"],
                                    bytes=row["bytes"], width=16, height=16)

    blob = base64.b64decode(_BACKGROUND, validate=True)
    second["images"][0] = _BACKGROUND
    second["assets"][0].update(sha256=hashlib.sha256(blob).hexdigest(), bytes=len(blob),
                               width=16, height=16)
    return first, second, drags


_PROGRESS = """type State = { done: boolean[]; current: number; reward: boolean };
type Outcome = { status: string; progress: State };

function valid(index: number, total: number): boolean {
  return total === 4 && index >= 0 && index < total && index % 1 === 0;
}

export function recordChapter(state: State, index: number, total: number): Outcome {
  const done = state.done.slice();
  const copy = { done, current: state.current, reward: state.reward };
  if (!valid(index, total) || done.length !== total) return { status: "invalid", progress: copy };
  if (done[index]) return { status: "unchanged", progress: copy };
  if (index !== state.current) return { status: "locked", progress: copy };
  done[index] = true;
  const current = state.current + 1;
  return { status: "advanced", progress: { done, current, reward: current === total } };
}
"""


def fixture():
    from helmet_book_plan import plans

    first, second, drags = _chapters()
    second["words"][0] = "光影练习"
    progress = dict(source=_PROGRESS, sha256=hashlib.sha256(_PROGRESS.encode()).hexdigest(),
                    entry="recordChapter", fields=["done", "current", "reward", "status", "progress"],
                    advanced="advanced", unchanged="unchanged")
    return dict(first=first, second=second, progress=progress, plans=plans(drags))
