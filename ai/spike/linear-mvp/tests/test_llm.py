"""LLM 어댑터 — 호출 주소 · 모델 · 요청 설정 · 토큰. 실제 모델은 부르지 않고 SDK 클라이언트만 가짜로 바꾼다."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from src import llm as llm_mod
from src import pricing
from src.llm import LLM


class FakeModels:
    """`client.models` 자리. 준 순서대로 응답하고, 예외를 주면 던진다."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[dict] = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _reply(text="답", prompt=10, candidates=20, thoughts=None):
    return SimpleNamespace(text=text, usage_metadata=SimpleNamespace(
        prompt_token_count=prompt, candidates_token_count=candidates, thoughts_token_count=thoughts))


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    """로컬 설정 파일의 값이 테스트에 섞이지 않게 한다."""
    for name in ("LLM_BASE_URL", "LLM_MODEL", "GEMINI_MODEL", "GEMINI_API_KEY", "LLM_PRICE_IN", "LLM_PRICE_OUT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_API_KEY", "test-placeholder")


def _llm(*replies, **kw) -> tuple[LLM, FakeModels]:
    llm = LLM(**kw)
    fake = FakeModels(*replies)
    llm._client = SimpleNamespace(models=fake)
    return llm, fake


# --- 주소 · 모델 -----------------------------------------------------------------

def test_설정이_없으면_Google_을_직접_부른다():
    llm = LLM()
    assert llm.base_url is None
    assert llm._client._api_client._http_options.base_url == "https://generativelanguage.googleapis.com/"
    assert llm.model == "gemini-3.8-flash"


def test_주소를_주면_그곳을_거친다(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://proxy.example.com")
    assert LLM().base_url == "https://proxy.example.com"


@pytest.mark.parametrize("old, new", [("gemini-2.5-pro", "gemini-3.8-flash"),
                                      ("gemini-2.5-flash", "gemini-3.5-flash-lite")])
def test_없어진_모델은_Google_이_돌리는_모델로_바꿔_부르고_그_이름을_남긴다(old, new):
    llm, fake = _llm(_reply(), model=old)
    result = llm.generate(system="s", user="u")
    assert fake.calls[0]["model"] == new and result.model == new


# --- 요청 설정 · 토큰 --------------------------------------------------------------

def test_새_모델이_쓰지_않는_temperature_를_보내지_않는다():
    llm, fake = _llm(_reply())
    llm.generate(system="s", user="u")
    assert fake.calls[0]["config"].temperature is None


def test_출력_토큰에_사고_토큰을_더한다():
    llm, _ = _llm(_reply(candidates=20, thoughts=300), _reply(candidates=20, thoughts=None))
    assert llm.generate(system="s", user="u").output_tokens == 320
    assert llm.generate(system="s", user="u").output_tokens == 20


def test_부를_수_있는_모델에는_모두_단가가_있다():
    assert set(llm_mod.MODEL_ALIASES.values()) | {llm_mod.DEFAULT_MODEL} == set(pricing.MODEL_PRICES)
