"""Offline verification should retain a failed observation if teardown fails."""

import asyncio
import importlib.util
import io
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def runner(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "tools" / "engineering_ui.py"
    spec = importlib.util.spec_from_file_location("isolated_ui_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"{}")))
    return mod


@pytest.mark.parametrize("code", ["OK", "TARGET", "POLICY", "TIMEOUT", "DEPENDENCY", "TEXT"])
def test_teardown_never_authorizes_repair_or_success(monkeypatch, runner, code):
    async def synthetic(data, evidence):
        assert not data
        evidence["stage"] = "CONTEXT_CLOSE"
        result = {"code": code, "step": 1, "view": "desktop", "png": "private"}
        try:
            return runner.observed(result, evidence)
        finally:
            raise TimeoutError("private")

    monkeypatch.setattr(runner, "verify", synthetic)
    result = asyncio.run(runner.main())
    if code in ("OK", "DEPENDENCY"):
        assert result == {"code": "DEPENDENCY", "stage": "CONTEXT_CLOSE"}
    else:
        assert result == {"code": code, "step": 1, "view": "desktop", "cleanupFailed": True}


def test_cancel_takes_precedence(monkeypatch, runner):
    async def synthetic(data, evidence):
        runner.observed({"code": "POLICY", "step": 1, "view": "mobile"}, evidence)
        raise asyncio.CancelledError()

    monkeypatch.setattr(runner, "verify", synthetic)
    assert asyncio.run(runner.main()) == {"code": "CANCELLED", "step": 0, "view": "desktop"}
