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


# --- 한도 · 일시 오류 ----------------------------------------------------------------

class ApiError(Exception):
    """google.genai.errors.APIError 처럼 `code` 와 응답 본문(`details`)을 든다."""

    def __init__(self, code: int, *details: dict):
        super().__init__(f"{code}")
        self.code = code
        self.details = {"error": {"code": code, "details": list(details)}}


def _retry_info(delay: str) -> dict:
    return {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}


def _quota(quota_id: str) -> dict:
    return {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]}


class Waits(list):
    """기다린 시간을 적고 가짜 시계만 돌린다. 실제로 기다리지 않는다."""

    now = 0.0

    def sleep(self, seconds: float) -> None:
        self.append(seconds)
        self.now += seconds


@pytest.fixture
def waits(monkeypatch) -> Waits:
    slept = Waits()
    monkeypatch.setattr(llm_mod, "time", SimpleNamespace(sleep=slept.sleep, perf_counter=lambda: slept.now))
    return slept


@pytest.mark.parametrize("code", [408, 429, 500, 502, 503, 504])
def test_한도와_일시_오류는_늘려_가며_네_번까지_다시_부른다(waits, code):
    llm, fake = _llm(*[ApiError(code)] * 4, _reply("다섯 번째에 성공"))
    result = llm.generate(system="s", user="u")
    assert result.text == "다섯 번째에 성공" and result.retries == 4
    assert waits == [1, 2, 4, 8] and len(fake.calls) == 5


def test_네_번_다시_불러도_안_되면_그_오류를_낸다(waits):
    llm, fake = _llm(*[ApiError(503)] * 5)
    with pytest.raises(ApiError):
        llm.generate(system="s", user="u")
    assert len(fake.calls) == 5


def test_Google_이_기다릴_시간을_알려_주면_그만큼_기다린다(waits):
    llm, _ = _llm(ApiError(429, _quota("GenerateRequestsPerMinutePerProjectPerModel-FreeTier"), _retry_info("37.5s")),
                  _reply())
    assert llm.generate(system="s", user="u").retries == 1
    assert waits == [37.5]


def test_너무_오래_기다리라고_하면_기다리지_않고_실패한다(waits):
    llm, fake = _llm(ApiError(429, _retry_info("3600s")))
    with pytest.raises(ApiError):
        llm.generate(system="s", user="u")
    assert waits == [] and len(fake.calls) == 1


def test_한_호출에서_기다리는_시간은_모두_합쳐_60초를_넘지_않는다(waits):
    """기다리는 동안은 진행 이벤트가 없다. 백엔드는 노드 하나짜리 실행을 이벤트 없이 120초까지만 기다린다."""
    llm, fake = _llm(ApiError(429, _retry_info("37s")), ApiError(429, _retry_info("37s")), _reply())
    with pytest.raises(ApiError):
        llm.generate(system="s", user="u")
    assert waits == [37] and len(fake.calls) == 2


def test_실패가_느리게_오면_그_시간도_60초에_넣는다(waits):
    """모델이 과부하면 503 도 몇십 초 뒤에 온다. 기다린 시간만 세면 노드 하나가 몇 분씩 붙잡힌다."""
    llm, fake = _llm(*[ApiError(503)] * 5)
    reply = fake.generate_content

    def slow(**kw):
        waits.now += 35
        return reply(**kw)

    fake.generate_content = slow
    with pytest.raises(ApiError):
        llm.generate(system="s", user="u")
    assert waits == [1] and len(fake.calls) == 2


def test_하루_한도를_다_쓰면_다시_부르지_않는다(waits):
    llm, fake = _llm(ApiError(429, _quota("GenerateRequestsPerDayPerProjectPerModel-FreeTier"), _retry_info("20s")))
    with pytest.raises(ApiError):
        llm.generate(system="s", user="u")
    assert waits == [] and len(fake.calls) == 1


def test_본문을_읽을_수_없는_오류도_기본_대기로_다시_부른다(waits):
    broken = ApiError(503)
    broken.details = "<html>Service Unavailable</html>"
    llm, _ = _llm(broken, _reply())
    assert llm.generate(system="s", user="u").retries == 1 and waits == [1]


def test_SDK_는_스스로_다시_부르지_않는다():
    """SDK 의 재시도가 켜지면 우리 재시도와 곱해져 한도를 몇 배로 쓴다."""
    assert LLM()._client._api_client._retry.stop.max_attempt_number == 1


@pytest.mark.parametrize("code", [401, 403, 404])
def test_다시_불러도_소용없는_오류는_바로_낸다(waits, code):
    llm, fake = _llm(ApiError(code))
    with pytest.raises(ApiError):
        llm.generate(system="s", user="u")
    assert waits == [] and len(fake.calls) == 1
