"""앞 결과 전달 — 모델이 받는 글에 상위 노드의 결과가 빠짐없이 들어 있는가. 계약 §5.4.

실행이 성공으로 끝나도 다음 노드가 앞 결과를 못 받으면 모델은 없는 내용을 지어낸다. 그래서
상태가 아니라 노드가 모델에 보낸 글(`nodes/<id>.request.md`)을 본다. mock 은 출력 예시를 그대로
내므로, 예시마다 다른 표식을 넣어 두면 어느 노드의 결과가 도착했는지 가릴 수 있다.
"""
from __future__ import annotations

from pathlib import Path

from src import graph, runner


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


# --- 이름이 겹치는 합치기 ---------------------------------------------------------

_INPUT_PROMPT = """<!-- prompt:system -->
```
합친다
```

<!-- prompt:user -->
```
{input}
```
"""


def _merge_same_name(prompt: str) -> str:
    """세 결과가 m 으로 모인다. 둘은 선 이름이 `copy` 로 같다."""
    run = _run([_json_node("n1", "첫째 결과"), _json_node("n2", "둘째 결과"), _json_node("n3", "셋째 결과"),
                {**_text_node("m"), "prompt": prompt}],
               [{"from": "n1", "to": "m", "port": "copy"}, {"from": "n2", "to": "m", "port": "copy"},
                {"from": "n3", "to": "m", "port": "plan"}])
    return _message(run, "m")


def test_이름이_겹쳐도_합친_결과가_모두_남는다():
    message = _merge_same_name(_INPUT_PROMPT)
    for mark in ("첫째 결과", "둘째 결과", "셋째 결과"):
        assert mark in message
    assert '"n1":' in message and '"n2":' in message       # 겹친 둘은 노드 id 로
    assert '"plan":' in message and '"copy":' not in message  # 겹치지 않은 이름은 그대로


def test_절_제목도_겹친_이름_대신_노드_id_를_쓴다():
    message = _merge_same_name("앞 결과를 읽는다")
    assert "### n1 — " in message and "### n2 — " in message and "### plan — " in message


def test_끝이_둘인_에이전트의_결과가_모두_남는다():
    run = _run([_agent("a1", [_json_node("n1", "공통"), _json_node("n2", "왼쪽 끝"), _json_node("n3", "오른쪽 끝")],
                       [{"from": "n1", "to": "n2"}, {"from": "n1", "to": "n3"}]),
                {**_text_node("m"), "prompt": _INPUT_PROMPT}],
               [{"from": "a1", "to": "m"}])
    message = _message(run, "m")
    assert "왼쪽 끝" in message and "오른쪽 끝" in message


def test_다른_선의_이름이_노드_id_와_같아도_결과가_사라지지_않는다():
    nodes = [_text_node("n1"), _text_node("n2"), _text_node("n3"), _text_node("m")]
    edges = [{"from": "n1", "to": "m", "port": "x"}, {"from": "n2", "to": "m", "port": "x"},
             {"from": "n3", "to": "m", "port": "n1"}]
    received = graph.fan_in(graph.build({"nodes": nodes, "edges": edges}), "m", {"n1": 1, "n2": 2, "n3": 3})
    assert received == {"n1": 1, "n2": 2, "n3": 3}
