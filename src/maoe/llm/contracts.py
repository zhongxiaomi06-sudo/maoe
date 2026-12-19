"""The common JSON and prompt boundary for model-driven stages."""

from __future__ import annotations

import json
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field

Score = Annotated[float, Field(ge=0, le=1)]


def _unique_object(pairs: list[tuple[str, Any]]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate_json_key")
    return obj


def _reject_nonfinite(_: str) -> None:
    raise ValueError("nonfinite_number")


def read_object(text: str | bytes) -> dict:
    """Use the same duplicate-key policy for the envelope and every nested field."""
    try:
        obj = json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_nonfinite)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("invalid_model_json") from None
    if not isinstance(obj, dict):
        raise ValueError("expected_model_object")
    return obj


class StrictReply(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)

    @classmethod
    def parse(cls, text: str) -> Self:
        try:
            return cls.model_validate(read_object(text))
        except ValueError:
            # Do not expose raw model content through Pydantic exceptions.
            raise ValueError("invalid_model_response") from None


def messages(system: str, instruction: str, **inputs: str) -> list[dict[str, str]]:
    """Keep all model-provided data out of the privileged system message."""
    data = json.dumps(inputs, ensure_ascii=False, separators=(",", ":"))
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"{instruction}\nInput JSON:\n{data}"},
    ]
