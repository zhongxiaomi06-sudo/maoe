"""Bounded work-conserving scheduling over a validated graph."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from maoe.models.task import SubTask, TaskStatus
from maoe.runtime.journal import Execution


async def dispatch(
    state: Execution,
    worker: Callable[[SubTask, dict[str, str]], Awaitable[None]],
    record: Callable,
    stop_after: int | None,
) -> None:
    order = [node for layer in state.layers() for node in layer]
    nodes = {n.id: n for n in order}
    depth = dict.fromkeys(nodes, 1)
    for node in reversed(order):
        for parent in node.dependencies:
            depth[parent] = max(depth[parent], depth[node.id] + 1)
    config = state.config
    limit = 1 if config.strategy == "serial" else config.max_concurrent
    active: set[asyncio.Task] = set()
    started = 0
    try:
        while True:
            ready = []
            for node in order:
                if node.status != TaskStatus.PENDING:
                    continue
                deps = [nodes[d] for d in node.dependencies]
                broken = [d for d in deps if d.status in (TaskStatus.BLOCKED, TaskStatus.FAILED)]
                if broken:
                    node.status = TaskStatus.BLOCKED
                    node.blocked_by = list(
                        dict.fromkeys(origin for d in broken for origin in (d.blocked_by or [d.id]))
                    )
                    node.error = "dependency_failed"
                    record("blocked", node_id=node.id, blocked_by=node.blocked_by)
                elif all(d.status == TaskStatus.COMPLETED for d in deps):
                    ready.append(node)
            if config.strategy == "critical":
                ready.sort(key=lambda n: -depth[n.id])
            for node in ready:
                if len(active) >= limit or (stop_after is not None and started >= stop_after):
                    break
                deps_text = {d: nodes[d].output or "" for d in node.dependencies}
                node.status = TaskStatus.RUNNING
                record("node_started", node_id=node.id, depth=depth[node.id])
                active.add(asyncio.create_task(worker(node, deps_text), name=node.id))
                started += 1
            if not active:
                break
            done, active = await asyncio.wait(active, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
    finally:
        for task in active:
            task.cancel()
        await asyncio.gather(*active, return_exceptions=True)
    if any(n.status == TaskStatus.PENDING for n in order):
        state.status = "paused"
    elif all(n.status == TaskStatus.COMPLETED for n in order):
        state.status = "completed"
    else:
        state.status = "failed"
        state.error = next((n.error for n in order if n.status == TaskStatus.FAILED), "failed")
