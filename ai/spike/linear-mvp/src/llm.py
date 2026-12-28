"""LLM 어댑터 — Gemini API 호출 · 한도와 일시 오류 재시도 · 토큰 기록 · mock 모드.

Google Gemini API 를 직접 부른다. 설정은 환경변수로 준다.

    LLM_API_KEY    Google AI Studio 키 (구 GEMINI_API_KEY 도 읽는다)
    LLM_BASE_URL   (선택) 프록시를 거칠 때만 준다. 비우면 Google 주소다
    LLM_MODEL      (선택) 워크플로우가 모델을 정하지 않았을 때 쓸 모델. 기본 gemini-3.8-flash

이 파일은 이후 ai/runtime/app/nodes/ 의 모델 어댑터 골격으로 재사용할 수 있게
외부 의존을 이 안에만 가둔다.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass

DEFAULT_MODEL = "gemini-3.8-flash"
# Google 이 2026-12-01 부터 옛 모델 요청을 이렇게 돌린다. 이름을 여기서 바꿔야 기록과 원가가 실제 모델과 맞는다
MODEL_ALIASES = {"gemini-2.5-pro": "gemini-3.8-flash", "gemini-2.5-flash": "gemini-3.5-flash-lite"}
TIMEOUT_MS = 120_000                  # 긴 문서를 쓰는 노드는 오래 걸린다. 옛 실측 최대 35s 의 3배 남짓
RETRY_STATUS = {408, 429, 500, 502, 503, 504}      # Google 이 다시 부르라고 한 일시 오류
MAX_RETRIES = 4                       # 1 · 2 · 4 · 8초로 늘려 가며 기다린다
RETRY_WITHIN_SEC = 60                 # 첫 호출부터 이만큼 지나면 다시 부르지 않는다. 느리게 온 실패의 시간도 센다. 더 길면 백엔드가 실행을 끊는다


@dataclass
class LLMResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    duration_ms: int
    retries: int = 0
    mock: bool = False
    # 구조화 출력을 어떤 방식으로 받았나. response_schema | instruction | None(자유 텍스트)
    schema_mode: str | None = None


class LLM:
    def __init__(self, mock: bool = False, model: str | None = None):
        self.mock = mock
        model = model or os.getenv("LLM_MODEL") or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL
        self.model = MODEL_ALIASES.get(model, model)
        self._client = None
        self._schema_mode: str | None = None
        if not mock:
            api_key = os.getenv("LLM_API_KEY") or os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise RuntimeError("LLM_API_KEY 가 없습니다. .env 를 만들거나 --mock 으로 실행하세요.")
            base_url = os.getenv("LLM_BASE_URL", "").strip() or None      # None 이면 SDK 가 Google 주소를 쓴다
            from google import genai
            from google.genai import types

            self._types = types
            self.base_url = base_url
            self._client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(base_url=base_url, timeout=TIMEOUT_MS),
            )

    def generate(self, system: str, user: str, label: str = "",
                 response_schema: dict | None = None,
                 mock_json: dict | None = None,
                 attachments: list[tuple[bytes, str, str]] | None = None) -> LLMResult:
        """한 번 호출한다.

        `attachments` 는 `(bytes, mime, 파일명)` 목록 — 판매자 참고 파일(PDF)을 inline 으로
        함께 보낸다(계약 §7.1 `ref_files`). 텍스트 계열은 호출자가 본문에 넣으므로 여기 오지 않는다.

        `response_schema` 를 주면 **JSON 만** 받는다(구조화 출력). 스키마는 카탈로그가
        만들어 준 OpenAPI 부분집합이다(`src/catalog.response_schema`).
        프록시나 모델이 스키마를 거부하면 지시문 방식으로 한 번 더 시도한다 — 받는 쪽
        검증은 어차피 코드가 하므로(EXE-009) 어느 방식이든 결과는 같게 취급된다.

        `mock_json` 은 mock 모드에서 돌려줄 payload 다. 카탈로그 샘플을 넣으면
        LLM 없이도 스키마를 만족하는 JSON 이 나온다.
        """
        if self.mock:
            return self._mock(system, user, label, mock_json, attachments)

        types = self._types
        config = self._config(system, response_schema)
        contents = user if not attachments else (
            [types.Part.from_bytes(data=data, mime_type=mime) for data, mime, _ in attachments] + [user])
        retries, began = 0, time.perf_counter()
        while True:
            start = time.perf_counter()
            try:
                resp = self._client.models.generate_content(model=self.model, contents=contents, config=config)
                usage = getattr(resp, "usage_metadata", None)
                return LLMResult(
                    text=resp.text or "",
                    model=self.model,
                    input_tokens=getattr(usage, "prompt_token_count", 0) or 0,
                    output_tokens=_output_tokens(usage),
                    duration_ms=int((time.perf_counter() - start) * 1000),
                    retries=retries,
                    schema_mode=self._schema_mode,
                )
            except Exception as e:  # google.genai.errors.APIError 등
                code = getattr(e, "code", None) or getattr(e, "status_code", None)
                if response_schema is not None and _rejects_schema(code, e):
                    # 스키마를 거부하는 경로(구형 프록시 등)에서는 지시문으로 낮춰 한 번 더
                    print(f"  ! {label} 구조화 출력 거부(HTTP {code}) — 지시문 방식으로 전환")
                    system = system + _json_instruction(response_schema)
                    config = self._config(system, None)
                    response_schema = None
                    self._schema_mode = "instruction"
                    continue
                wait = _retry_wait(e, code, retries)
                if wait is None or time.perf_counter() - began + wait > RETRY_WITHIN_SEC:
                    raise
                retries += 1
                print(f"  ! {label} HTTP {code} — {wait:g}s 대기 후 재시도 {retries}/{MAX_RETRIES}")
                time.sleep(wait)

    def _config(self, system: str, response_schema: dict | None):
        types = self._types
        kwargs = dict(
            system_instruction=system,
            # 도구를 안 쓰는데 SDK가 자동 함수 호출 경고를 찍는다. 명시적으로 끈다.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        if response_schema is not None:
            kwargs["response_mime_type"] = "application/json"
            kwargs["response_schema"] = response_schema
            self._schema_mode = "response_schema"
        return types.GenerateContentConfig(**kwargs)

    def _mock(self, system: str, user: str, label: str, mock_json: dict | None = None,
              attachments: list[tuple[bytes, str, str]] | None = None) -> LLMResult:
        if mock_json is not None:
            # 구조화 출력 자리. 카탈로그 샘플을 그대로 돌려줘 검증 · 봉투 조립까지 실제 코드가 돈다
            text = json.dumps(mock_json, ensure_ascii=False, indent=2)
            return LLMResult(text=text, model="mock", input_tokens=len(user) // 2,
                             output_tokens=len(text) // 2, duration_ms=1, mock=True,
                             schema_mode="response_schema")
        head = user.strip().replace("\n", " ")[:300]
        text = (
            f"## [MOCK {label or self.model}]\n\n"
            f"시스템 프롬프트 {len(system)}자, 입력 {len(user)}자를 받았습니다.\n\n"
            f"입력 앞부분: {head} …\n\n"
            + (f"첨부 {len(attachments)}개: {', '.join(n for _, _, n in attachments)}\n\n" if attachments else "")
            +
            "| 항목 | 값 |\n| --- | --- |\n| 모드 | mock |\n| 한글 | 정상 |\n"
        )
        return LLMResult(text=text, model="mock", input_tokens=len(user) // 2,
                         output_tokens=len(text) // 2, duration_ms=1, mock=True)


def _output_tokens(usage: object) -> int:
    """돈을 내는 출력 토큰. 사고(thinking) 토큰은 답 토큰과 따로 오지만 출력 단가로 청구된다."""
    return (getattr(usage, "candidates_token_count", 0) or 0) + (getattr(usage, "thoughts_token_count", 0) or 0)


def _retry_wait(exc: Exception, code: object, retries: int) -> float | None:
    """다시 부르기 전에 기다릴 초. 다시 불러도 소용없으면 None.

    하루 한도를 다 쓴 것은 몇 초 뒤에도 그대로이고, 다시 부른 것도 한도에 센다.
    Google 이 기다릴 시간(`RetryInfo.retryDelay`)을 알려 주면 그만큼은 기다린다.
    """
    if code not in RETRY_STATUS or retries >= MAX_RETRIES:
        return None
    details = _error_details(exc)
    if any("PerDay" in str(v.get("quotaId")) for d in details for v in d.get("violations") or []):
        return None
    asked = [_seconds(d.get("retryDelay")) for d in details]
    return max([2.0 ** retries, *asked])


def _error_details(exc: Exception) -> list[dict]:
    """오류 본문의 `error.details[]`. 모양이 다르면 빈 목록이다 — 못 읽어도 기본 대기로 다시 부른다."""
    body = getattr(exc, "details", None)
    body = body.get("error", body) if isinstance(body, dict) else None
    details = body.get("details") if isinstance(body, dict) else None
    return [d for d in details if isinstance(d, dict)] if isinstance(details, list) else []


def _seconds(value: object) -> float:
    """`"37.5s"` → 37.5. 없거나 못 읽으면 0."""
    try:
        return float(str(value).removesuffix("s"))
    except ValueError:
        return 0.0


def _rejects_schema(code: object, exc: Exception) -> bool:
    """구조화 출력 자체를 거부한 응답인가. 400 · INVALID_ARGUMENT 만 해당한다."""
    if code == 400:
        return True
    text = f"{exc}".lower()
    return "invalid_argument" in text or "response_schema" in text


_JSON_RULE = """

# 출력 형식
아래 JSON Schema 를 만족하는 **JSON 객체 하나만** 출력한다. 설명 · 인사말 · 코드블록 표시를 붙이지 않는다.
"""


def _json_instruction(schema: dict) -> str:
    return _JSON_RULE + json.dumps(schema, ensure_ascii=False)
