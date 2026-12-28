package com.aiblockclock.enums.node;

// key 는 엔진에 보내는 모델 이름이다. 이름(상수)은 DB 에 저장되고, 등록한 에이전트 버전의 해시 재료이기도 하다(AgentVersionMetadata).
public enum AiModel {
    GEMINI_3_8_FLASH("gemini-3.8-flash"),
    GEMINI_3_5_FLASH_LITE("gemini-3.5-flash-lite"),

    // 더 부를 수 없는 옛 모델이다. 이미 등록한 에이전트 버전에만 남는다. 이름을 바꾸면 체인에 적은 해시와 어긋나 위변조로
    // 보이므로 이름은 그대로 두고, 부를 때만 같은 자리의 새 모델로 보낸다.
    GEMINI_2_5_PRO("gemini-3.8-flash"),
    GEMINI_2_5_FLASH("gemini-3.5-flash-lite");

    private final String key;

    AiModel(String key) {
        this.key = key;
    }

    public static AiModel defaultModel() {
        return GEMINI_3_8_FLASH;
    }

    public String key() {
        return key;
    }
}
