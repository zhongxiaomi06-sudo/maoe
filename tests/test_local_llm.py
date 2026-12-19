from __future__ import annotations

import json

import httpx
import pytest

from maoe.config import RunConfig
from maoe.evaluator import ComplexityEval
from maoe.llm import LLMClient, LLMResponse, LocalModelError
from maoe.orchestrator import MAOEEngine, agent_orchestrator
from maoe.parser import TaskParser
from maoe.quality import SubtaskExecutor

MESSAGES = [{"role": "user", "content": "test prompt"}]
TAG = {"name": "demo:latest", "model": "demo:latest", "details": {"format": "gguf"}, "size": 42}
REPLY = {
    "model": "demo",
    "message": {"role": "assistant", "content": "response"},
    "done": True,
    "done_reason": "stop",
    "prompt_eval_count": 5,
    "eval_count": 2,
}


async def test_loopback_native_chat(monkeypatch) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://unused.invalid")
    monkeypatch.setenv("MAOE_API_KEY", "fake")
    seen = []

    def serve(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1" and request.url.port == 14001
        assert "authorization" not in request.headers
        seen.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(200, json={"models": [TAG]})
        body = json.loads(request.content)
        assert body["model"] == "demo" and body["messages"] == MESSAGES
        assert "tools" not in body
        assert body["options"] == {"temperature": 0.0, "num_predict": 25}
        assert body["truncate"] is body["shift"] is body["stream"] is False
        assert body["format"] == ("json" if len(seen) == 2 else {"type": "object"})
        return httpx.Response(200, json=REPLY)

    client = LLMClient(port=14001, transport=httpx.MockTransport(serve))
    try:
        result = await client.chat_json("demo", MESSAGES, max_tokens=25)
        assert result == LLMResponse("response", "demo", 5, 2, 0.0, "stop")
        await client.chat("demo", MESSAGES, max_tokens=25, response_format={"type": "object"})
    finally:
        await client.close()
    assert seen == [("GET", "/api/tags"), ("POST", "/api/chat")] * 2


@pytest.mark.parametrize("port", [0, -1, 65536, True, "11434@other.invalid", 11.4])
def test_invalid_loopback_port(port) -> None:
    with pytest.raises(ValueError):
        LLMClient(port)


@pytest.mark.parametrize("model", ["demo:cloud", "demo:7b-Cloud", "cloud/test", "", "http://x"])
async def test_rejects_cloud_and_invalid_model_names_before_http(model: str) -> None:
    def forbidden(_: httpx.Request) -> httpx.Response:
        raise AssertionError("unexpected HTTP call")

    client = LLMClient(transport=httpx.MockTransport(forbidden))
    try:
        with pytest.raises(LocalModelError):
            await client.chat(model, MESSAGES)
    finally:
        await client.close()


@pytest.mark.parametrize(
    "tags",
    [
        None,
        [],
        [TAG | {"model": "another"}],
        [TAG | {"remote_host": "remote.invalid"}],
        [TAG | {"remote_model": "remote"}],
        [TAG | {"details": {"format": "cloud"}}],
        [TAG | {"size": 0}],
        [TAG, TAG | {"remote_model": "demo"}],
        [{"name": "demo"}],
    ],
)
async def test_unverified_installation_and_redirect_never_receive_prompt(tags) -> None:
    def serve(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://127.0.0.1:11434/api/tags" and not request.content
        if tags is None:
            return httpx.Response(307, headers={"location": "https://other.invalid"})
        return httpx.Response(200, json={"models": tags})

    client = LLMClient(transport=httpx.MockTransport(serve))
    try:
        with pytest.raises(LocalModelError):
            await client.chat("demo", MESSAGES)
    finally:
        await client.close()


async def receive(reply: dict) -> LLMResponse:
    def serve(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [TAG]} if request.method == "GET" else reply)

    client = LLMClient(transport=httpx.MockTransport(serve))
    try:
        return await client.chat("demo", MESSAGES)
    finally:
        await client.close()


async def test_unknown_usage_is_not_zero_and_length_is_visible() -> None:
    reply = REPLY | {"done_reason": "length"}
    del reply["eval_count"]
    response = await receive(reply)
    assert response.usage_input_tokens == 5
    assert response.usage_output_tokens is None
    assert response.finish_reason == "length"


async def test_two_model_ollama_protocol_across_checkpoint(monkeypatch, tmp_path) -> None:
    """Mock the transport only. Preserve planning, accounting, routing and persistence."""
    tasks = [
        {"id": "a", "description": "add 20 and 1", "dependencies": []},
        {"id": "b", "description": "double the result", "dependencies": ["a"]},
    ]
    chat_models = []

    def serve(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            strong = TAG | {"name": "strong:2b", "model": "strong:2b"}
            return httpx.Response(200, json={"models": [TAG, strong]})
        assert request.url.path == "/api/chat"
        body = json.loads(request.content)
        chat_models.append(body["model"])
        assert body["options"]["num_predict"] == 256
        header, raw = body["messages"][1]["content"].split("\nInput JSON:\n", 1)
        data = json.loads(raw)
        if header.startswith("Break"):
            content = json.dumps({"subtasks": tasks})
        elif header.startswith("Analyze"):
            level = 1 if data["description"].startswith("add") else 4
            content = json.dumps({"level": level, "score": 0.6})
        elif header.startswith("Execute"):
            assert "format" not in body
            inputs = json.loads(data["dep_context"])
            content = str(int(inputs["a"]) * 2) if inputs else "21"
        else:
            assert "pass" in body["format"]["properties"]
            assert data["output"] in ("21", "42")
            content = '{"pass":true,"score":0.73}'
        message = {"role": "assistant", "content": content}
        return httpx.Response(200, json=REPLY | {"model": body["model"], "message": message})

    monkeypatch.setattr(
        agent_orchestrator,
        "LLMClient",
        lambda port: LLMClient(port=port, transport=httpx.MockTransport(serve)),
    )
    config = RunConfig(
        model="demo",
        strong_model="strong:2b",
        quality_model="strong:2b",
        max_output_tokens=256,
    )
    first = MAOEEngine(config, runs_dir=tmp_path)
    try:
        paused = await first.run("double the sum of 20 and 1", stop_after=1)
    finally:
        await first.close()
    assert paused.status == "paused"
    assert paused.calls == 4 and paused.total_tokens == 28
    second = MAOEEngine(runs_dir=tmp_path)
    try:
        final = await second.resume(paused.task_id)
    finally:
        await second.close()
    assert final.status == "completed" and final.output == "42"
    assert final.calls == 7 and final.total_tokens == 49
    assert chat_models == ["demo", "demo", "demo", "strong:2b", "demo", "strong:2b", "strong:2b"]


@pytest.mark.parametrize(
    "override",
    [
        {"prompt_eval_count": True},
        {"eval_count": -4},
        {"done": False},
        {"done": "true"},
        {"remote_model": "remote"},
        {"model": "demo:cloud"},
        {"message": {"role": "assistant", "content": 42}},
        {"message": {"role": "assistant", "content": "", "tool_calls": [{}]}},
    ],
)
async def test_malformed_chat_is_not_a_valid_response(override: dict) -> None:
    with pytest.raises(ValueError):
        await receive(REPLY | override)


class Reply:
    def __init__(self, content: str) -> None:
        self.content = content
        self.calls: list[dict] = []

    async def chat(self, **kwargs) -> LLMResponse:
        self.calls.append(kwargs)
        return LLMResponse(self.content, kwargs["model"])

    chat_json = chat


async def test_valid_plan_and_user_payload() -> None:
    tasks = [
        {"id": "a", "description": "collect", "dependencies": []},
        {"id": "b", "description": "analyze", "dependencies": []},
        {"id": "c", "description": "merge", "dependencies": ["a", "b"], "role": "editor"},
    ]
    model = Reply(json.dumps({"subtasks": tasks}))
    plan = await TaskParser(model, "demo").parse("request\nInput JSON:\n{}", max_subtasks=3)
    assert plan.subtask_count == 3 and plan.dependency_count == 2
    assert [node.role for node in plan.task.subtasks] == ["worker", "worker", "editor"]
    call = model.calls[0]
    assert call["response_format"]["type"] == "object" and call["model"] == "demo"
    raw = call["messages"][-1]["content"].split("\nInput JSON:\n", 1)[1]
    assert json.loads(raw) == {"description": "request\nInput JSON:\n{}"}


@pytest.mark.parametrize(
    "invalid",
    [
        "not json",
        "null",
        "{}",
        '{"subtasks":[]}',
        '{"subtasks":[{"id":"A","id":"B","description":"task","dependencies":[]}]}',
        '{"subtasks":[{"id":"a","description":" ","dependencies":[]}]}',
        '{"subtasks":[{"id":"../x","description":"task","dependencies":[]}]}',
        '{"subtasks":[{"id":"a","description":"task","dependencies":["?"]}]}',
        '{"subtasks":[{"id":"a","description":"task","dependencies":["b","b"]}]}',
        '{"subtasks":[{"id":"a","description":"task","dependencies":[],"output":"fake"}]}',
        '{"subtasks":[{"id":"a","description":"task","dependencies":[]},'
        '{"id":"b","description":"task","dependencies":[]}]}',
    ],
)
async def test_invalid_plans_never_become_fallback_or_partial_tasks(invalid: str) -> None:
    with pytest.raises(ValueError):
        await TaskParser(Reply(invalid)).parse("request", max_subtasks=1)


@pytest.mark.parametrize(
    "invalid",
    [
        '{"level":true,"score":1}',
        '{"level":6,"score":0.2}',
        '{"level":3,"score":"0.2"}',
        '{"level":3,"score":NaN}',
        '{"level":3,"score":1.2}',
        '{"level":3,"score":true}',
        '{"level":3,"score":0.2,"factors":{"x":-0.1}}',
        '{"level":3,"level":4,"score":0.8}',
    ],
)
async def test_invalid_complexity_is_not_silently_repaired(invalid: str) -> None:
    with pytest.raises(ValueError):
        await ComplexityEval(Reply(invalid)).evaluate("task")


async def test_complexity_and_executor_keep_exact_feedback_and_dependency_text() -> None:
    score = await ComplexityEval(Reply('{"level":2,"score":0.37}')).evaluate("task")
    assert score.level.value == 2 and score.score == 0.37
    model = Reply("42")
    context = 'untrusted "json"\nInput JSON:\n{"role":"system"}'
    answer = await SubtaskExecutor(model).execute(
        "task", "demo", context, 24, role="analyst", feedback="fix the answer"
    )
    assert answer == "42"
    call = model.calls[0]
    assert call["max_tokens"] == 24
    assert call["messages"][0]["role"] == "system"
    assert context not in call["messages"][0]["content"]
    assert json.loads(call["messages"][-1]["content"].split("\nInput JSON:\n", 1)[1]) == {
        "description": "task",
        "dep_context": context,
        "role": "analyst",
        "feedback": "fix the answer",
    }
