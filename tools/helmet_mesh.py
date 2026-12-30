"""A bounded, data-only protocol for one isolated mesh worker observation."""

import math
import re

_PLAN = {"kind", "request", "version", "payload", "response", "vectors", "indices",
         "messages", "growth"}
_NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,47}")
_TAG = re.compile(r"[A-Za-z_$][A-Za-z0-9_$-]{0,47}")
_RESERVED = frozenset("""
    __proto__ constructor prototype __definegetter__ __definesetter__
    __lookupgetter__ __lookupsetter__ hasownproperty isprototypeof propertyisenumerable
    tolocalestring tostring valueof tojson then
    arguments eval await break case catch class const continue debugger default delete do
    else enum export extends false finally for function if implements import in instanceof
    interface let new null package private protected public return static super switch this
    throw true try typeof var void while with yield
""".split())
_SAFE = 2**53 - 1
_LIMIT = 1_000_000
_VERTICES = 500_000
_INDICES = 3_000_000


def _name(value, pattern=_NAME):
    return (
        type(value) is str and pattern.fullmatch(value) is not None
        and value.lower() not in _RESERVED
    )


def _record(value, size):
    return type(value) is dict and len(value) == size and all(_name(k) for k in value)


def _integer(value, lower, upper):
    return type(value) is int and lower <= value <= upper


def _number(value):
    return _integer(value, -_LIMIT, _LIMIT) or (
        type(value) is float and math.isfinite(value) and -_LIMIT <= value <= _LIMIT
    )


def _counts(row, *, growth=False):
    # An increment has to leave room for a nonempty first sample.
    return (
        _record(row, 2) and row.keys() == {"vertices", "indices"}
        and _integer(row["vertices"], 1, _VERTICES - (1 if growth else 0))
        and _integer(row["indices"], 6, _INDICES - (6 if growth else 0))
        and row["indices"] % 6 == 0
    )


def _valid_plan(plan):
    if not (
        _record(plan, len(_PLAN)) and plan.keys() == _PLAN
        and _counts(plan["growth"], growth=True)
    ):
        return False
    fields = [plan[key] for key in ("kind", "request", "version", "payload")]
    vectors, messages = plan["vectors"], plan["messages"]
    if not (
        type(vectors) is list and len(vectors) == 3
        and type(messages) is list and len(messages) == 5
        and _name(plan["response"], _TAG)
        and all(_name(s) for s in [*fields, *vectors, plan["indices"]])
        and len(set(fields)) == 4 and len({*vectors, plan["indices"]}) == 4
    ):
        return False

    kind, request, version, _ = fields
    query_keys = {kind, request, version}
    high, change, first, update, second = messages
    for query in (high, first, second):
        if not (
            _record(query, 6) and query_keys <= query.keys()
            and _name(query[kind], _TAG)
            and _integer(query[request], 0, _SAFE) and _integer(query[version], 0, _SAFE)
            and all(_integer(query[key], -_LIMIT, _LIMIT) for key in query.keys() - query_keys)
        ):
            return False
    if not (
        high.keys() == first.keys() == second.keys()
        and high[kind] == first[kind] == second[kind]
        and len({high[request], first[request], second[request]}) == 3
        and all(first[k] == second[k] for k in first.keys() - query_keys)
    ):
        return False

    # The edit's single container is part of the input protocol. It need
    # not be named after the output payload or any fixed application field.
    if not (
        _record(change, 2) and _record(update, 2) and kind in change
        and change.keys() == update.keys() and _name(change[kind], _TAG)
        and _name(update[kind], _TAG) and change[kind] == update[kind] != first[kind]
    ):
        return False
    (container,) = change.keys() - {kind}
    left, right = change[container], update[container]
    return (
        _record(left, 5) and _record(right, 5) and left.keys() == right.keys()
        and all(_number(n) for obj in (left, right) for n in obj.values()) and left != right
    )


def validate(plan):
    """Check the exact query/edit sequence without running or copying worker code."""
    if not _valid_plan(plan):
        raise ValueError("MESH_PLAN")


def validate_result(plan, result):
    """Accept only the two anonymous size pairs and their declared positive growth."""
    validate(plan)
    if not (
        _record(result, 3) and result.keys() == {"sent", "replies", "samples"}
        and _integer(result["sent"], 5, 5) and _integer(result["replies"], 3, 3)
        and type(result["samples"]) is list and len(result["samples"]) == 2
        and all(_counts(row) for row in result["samples"])
    ):
        raise ValueError("MESH_RESULT")
    before, after = result["samples"]
    if any(after[key] - before[key] != delta for key, delta in plan["growth"].items()):
        raise ValueError("MESH_RESULT")
