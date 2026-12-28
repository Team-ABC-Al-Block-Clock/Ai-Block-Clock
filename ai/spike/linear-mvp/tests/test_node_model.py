"""노드마다 고른 모델로 실행한다 — 계약 §5.2 `model`. 노드 → 워크플로우 → 서버 기본값 순서로 고른다."""
from __future__ import annotations

import pytest

from src import runner
from src.llm import DEFAULT_MODEL, LLM

LITE = "gemini-3.5-flash-lite"


@pytest.fixture
def used(monkeypatch) -> dict[str, str]:
    """노드 id → 그 노드를 부른 모델. 실제로 부르지 않고 어느 어댑터가 쓰였는지만 적는다."""
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    models: dict[str, str] = {}

    class Recorder(LLM):
        def generate(self, *, label="", **kw):
            models[label] = self.model
            return super().generate(label=label, **kw)

    monkeypatch.setattr(runner, "LLM", Recorder)
    return models


def _node(node_id: str, **extra) -> dict:
    return {"id": node_id, "prompt": "p", "output": {"kind": "text"}, **extra}


def _run(nodes: list[dict], **wf) -> None:
    run = runner.execute({"id": "wf", "name": "모델", "nodes": nodes, **wf}, comment="시작", mock=True)
    assert run["status"] == "succeeded", run["error"]


def test_노드마다_고른_모델로_돈다(used):
    _run([_node("n1", model=LITE), _node("n2", model="gemini-3.8-flash")])
    assert used == {"n1": LITE, "n2": "gemini-3.8-flash"}


def test_노드에_모델이_없으면_워크플로우_모델_그것도_없으면_기본_모델이다(used):
    _run([_node("n1"), _node("n2", model="gemini-3.8-flash")], model=LITE)
    assert used == {"n1": LITE, "n2": "gemini-3.8-flash"}
    used.clear()
    _run([_node("n1")])
    assert used == {"n1": DEFAULT_MODEL}


def test_에이전트_안의_노드도_제_모델로_돈다(used):
    agent = {"id": "a1", "type": "agent", "agent": {"agent_id": "ag", "nodes": [_node("n1", model=LITE), _node("n2")]}}
    _run([agent, _node("n1")])
    assert used == {"a1.n1": LITE, "a1.n2": DEFAULT_MODEL, "n1": DEFAULT_MODEL}
