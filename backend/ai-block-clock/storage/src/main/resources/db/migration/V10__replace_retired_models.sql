-- Gemini 2.5 모델을 더 부를 수 없어 판매자가 고칠 수 있는 노드의 모델을 같은 자리의 새 모델로 옮긴다.
-- agent_version_node 는 옮기지 않는다. 등록한 버전의 모델 이름은 체인에 적은 해시의 재료라, 바꾸면 위변조로 보인다
-- (AgentVersionMetadata). 옛 이름은 AiModel 이 부를 때 새 모델로 바꿔 보낸다.
update node_definition set model = 'GEMINI_3_8_FLASH' where model = 'GEMINI_2_5_PRO';
update node_definition set model = 'GEMINI_3_5_FLASH_LITE' where model = 'GEMINI_2_5_FLASH';
