"""Immutable run settings. No environment, credentials or dotenv lookup."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from maoe.models.routing import ModelTier


class RunConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    strategy: Literal["serial", "ready", "critical"] = "ready"
    max_concurrent: int = Field(4, ge=1, le=32)
    max_attempts: int = Field(3, ge=1, le=8)
    token_budget: int = Field(32_000, ge=0)
    call_budget: int = Field(64, ge=0, le=512)
    deadline_seconds: float = Field(300, gt=0)
    timeout_seconds: float = Field(90, gt=0)
    context_bytes: int = Field(16_384, ge=1, le=262_144)
    max_output_tokens: int = Field(1024, ge=1, le=8192)
    model: str | None = Field(None, min_length=1, max_length=128)
    strong_model: str | None = Field(None, min_length=1, max_length=128)
    quality_model: str | None = Field(None, min_length=1, max_length=128)
    port: int = Field(11434, ge=1, le=65535)
    force_tier: ModelTier | None = None
    enable_quality_gate: bool = True
    enable_escalation: bool = True
    minimum_score: float = Field(0.7, ge=0, le=1)

    @model_validator(mode="after")
    def validate_models(self) -> RunConfig:
        for label in (self.model, self.quality_model, self.strong_model):
            if label and (
                label.startswith("sk-") or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]*", label)
            ):
                raise ValueError("invalid model name")
        if self.strong_model and not self.model:
            raise ValueError("strong_model requires a primary local model")
        return self
