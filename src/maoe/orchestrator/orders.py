"""Closed, side-effect-free operations for a verifiable offline task."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from maoe.models.task import SubTask

DEMO = [
    {"id": "A1", "channel": "online", "cents": 1299},
    {"id": "B2", "channel": "store", "cents": 880},
    {"id": "C3", "channel": "online", "cents": -299},
    {"id": "D4", "channel": "store", "cents": 120},
]


class Order(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,48}$")
    channel: str = Field(pattern=r"^[\p{L}0-9_-]{1,40}$")
    cents: int = Field(ge=-(10**12), le=10**12)


ORDERS = TypeAdapter(Annotated[list[Order], Field(min_length=1, max_length=1000)])


def plan() -> list[SubTask]:
    return [
        SubTask(id="validate", role="validator", description="Validate unique transaction IDs"),
        SubTask(
            id="total", role="accountant", description="Sum signed cents", dependencies=["validate"]
        ),
        SubTask(
            id="groups",
            role="analyst",
            description="Aggregate by channel",
            dependencies=["validate"],
        ),
        SubTask(
            id="report",
            role="reviewer",
            description="Reconcile totals and publish",
            dependencies=["total", "groups"],
        ),
    ]


def _unique_fields(pairs: list[tuple]) -> dict:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate_order_field")
    return data


def compute(operation: str, inputs: dict[str, str], source: str) -> str:
    if operation == "validate":
        rows = ORDERS.validate_python(json.loads(source, object_pairs_hook=_unique_fields))
        if len({r.id for r in rows}) != len(rows):
            raise ValueError("duplicate_order_id")
        return ORDERS.dump_json(rows).decode()
    if operation in {"total", "groups"}:
        rows = ORDERS.validate_json(inputs["validate"])
        if operation == "total":
            return json.dumps({"count": len(rows), "cents": sum(r.cents for r in rows)})
        groups: dict[str, list[int]] = defaultdict(list)
        for row in rows:
            groups[row.channel].append(row.cents)
        return json.dumps(
            {key: [len(values), sum(values)] for key, values in groups.items()},
            sort_keys=True,
            ensure_ascii=False,
        )
    if operation != "report":
        raise ValueError("unsupported_operation")
    summary = json.loads(inputs["total"])
    breakdown = json.loads(inputs["groups"])
    if (
        sum(v[0] for v in breakdown.values()) != summary["count"]
        or sum(v[1] for v in breakdown.values()) != summary["cents"]
    ):
        raise ValueError("reconciliation_failed")
    lines = ["# 订单对账", "", "| 渠道 | 笔数 | 净额（分） |", "|---|---:|---:|"]
    for channel, (count, cents) in breakdown.items():
        lines.append(f"| {channel} | {count} | {cents} |")
    lines.append(f"| **合计** | {summary['count']} | {summary['cents']} |")
    return "\n".join(lines) + "\n"
