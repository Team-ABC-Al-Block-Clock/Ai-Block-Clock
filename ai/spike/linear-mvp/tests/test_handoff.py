"""앞 결과 전달 — 모델이 받는 글에 상위 노드의 결과가 빠짐없이 들어 있는가. 계약 §5.4.

실행이 성공으로 끝나도 다음 노드가 앞 결과를 못 받으면 모델은 없는 내용을 지어낸다. 그래서
상태가 아니라 노드가 모델에 보낸 글(`nodes/<id>.request.md`)을 본다. mock 은 출력 예시를 그대로
내므로, 예시마다 다른 표식을 넣어 두면 어느 노드의 결과가 도착했는지 가릴 수 있다.
"""
from __future__ import annotations

from pathlib import Path

from src import runner


def _json_node(node_id: str, mark: str, **extra) -> dict:
    return {"id": node_id, "name": f"{node_id} 이름", "prompt": "앞 결과를 읽는다",
            "output": {"kind": "json", "example": {"표식": mark, "level": "high"}}, **extra}


def _text_node(node_id: str) -> dict:
    return {"id": node_id, "name": f"{node_id} 이름", "prompt": "앞 결과를 읽는다", "output": {"kind": "text"}}


def _agent(node_id: str, nodes: list[dict], edges: list[dict] | None = None) -> dict:
    return {"id": node_id, "type": "agent",
            "agent": {"agent_id": f"ag_{node_id}", "owner_id": "u1", "nodes": nodes, "edges": edges or []}}


def _branch(node_id: str, left: str) -> dict:
    return {"id": node_id, "type": "branch", "condition": {"left": left, "op": "==", "right": "high"}}


def _message(run: dict, node_id: str) -> str:
    """노드가 모델에 보낸 글."""
    assert run["status"] == "succeeded", run["error"]
    text = (Path(run["out_dir"]) / "nodes" / f"{node_id}.request.md").read_text(encoding="utf-8")
    return text.split("# user\n", 1)[1]


def _run(nodes: list[dict], edges: list[dict]) -> dict:
    return runner.execute({"id": "wf", "name": "전달", "nodes": nodes, "edges": edges}, comment="시작", mock=True)


# --- 에이전트 뒤 ----------------------------------------------------------------

def test_에이전트_뒤_노드는_에이전트의_결과를_받는다():
    run = _run([_agent("a1", [_json_node("n1", "에이전트 결과")]), _text_node("n1")],
               [{"from": "a1", "to": "n1"}])
    message = _message(run, "n1")
    assert "에이전트 결과" in message and "null" not in message


def test_에이전트_뒤_에이전트도_앞_에이전트의_결과를_받는다():
    run = _run([_agent("a1", [_json_node("n1", "첫 에이전트")]), _agent("a2", [_text_node("n1")])],
               [{"from": "a1", "to": "a2"}])
    message = _message(run, "a2.n1")
    assert "첫 에이전트" in message and "null" not in message


def test_에이전트_뒤_분기를_지나도_결과가_이어진다():
    run = _run([_agent("a1", [_json_node("n1", "분기 앞 결과")]), _branch("b1", "a1.n1.level"),
                _text_node("n1"), _text_node("n2")],
               [{"from": "a1", "to": "b1"}, {"from": "b1", "to": "n1", "when": True},
                {"from": "b1", "to": "n2", "when": False}])
    message = _message(run, "n1")
    assert "분기 앞 결과" in message and "null" not in message


# --- 합치기 ---------------------------------------------------------------------

def _merge_after_branch(**edge) -> dict:
    """n1 → b1(예) → m, n2 → m. m 은 분기를 지나온 결과와 바로 온 결과를 함께 받는다."""
    return _run([_json_node("n1", "분기를 지난 결과"), _json_node("n2", "바로 온 결과"),
                 _branch("b1", "n1.level"), _text_node("m"), _text_node("other")],
                [{"from": "n1", "to": "b1"}, {"from": "b1", "to": "m", "when": True, **edge},
                 {"from": "b1", "to": "other", "when": False}, {"from": "n2", "to": "m"}])


def test_분기를_지난_결과와_바로_온_결과를_합쳐_받는다():
    message = _message(_merge_after_branch(), "m")
    assert "분기를 지난 결과" in message and "바로 온 결과" in message and "null" not in message


def test_분기에서_나온_선에_이름을_붙이면_그_이름으로_받는다():
    message = _message(_merge_after_branch(port="market"), "m")
    assert "### market — n1 이름 (n1 · JSON)" in message
    assert "분기를 지난 결과" in message and "바로 온 결과" in message and "null" not in message
