# JeonseWatch 핵심 실행 트레이스 요약 (6 Scenes · Real Live Gemini)

- 생성 시각: 2026-12-14T09:06:33Z
- 실행 모드: `live_gemini` (실제 `langchain-google-genai` + `deepagents.create_deep_agent`)
- 실측 모델명: `gemini-3.8-flash`
- 통과율: **6/6 (100.0%)**
- 합계 실측 토큰: 입력 **350,124** / 출력 **41,512** / 총 **391,636** (39회 LLM 호출)
- 합계 실측 지연시간: **343,702.9 ms** (0토큰 사전 차단 장면3: 0 LLM 호출, 0 토큰)

| Scene | 트레이스 파일 | 호출 방식 | 입력 토큰 | 출력 토큰 | 총 토큰 | 지연(ms) | 상태 | 검증 | 핵심 근거 |
|---|---|---|---:|---:|---:|---:|---|---:|---|
| scene_01 | `traces/scene_01_action_increase_approve.jsonl` | Live `gemini-3.8-flash` (4회) | 37,726 | 4,253 | 41,979 | 35,758.3 | `approved_executed` | PASS | 도구 ['write_todos', 'read_file', 'read_file', 'increase_cap', 'renewal_window', 'queue_notice', 'write_todos'], 실행 횟수 1 |
| scene_02 | `traces/scene_02_personalization_3modes.jsonl` | Live `gemini-3.8-flash` (12회) | 115,740 | 12,586 | 128,326 | 111,982.0 | `all_3_modes_verified` | PASS | 보증금 증액 요구에 대한 계약갱신요구권 행사 및 법정 상한 협의 안내 / 임대차 계약 만기 퇴거 통보 및 보증금 반환 안내 / 임대차 계약 갱신 및 보증금 증액 협의 요청 |
| scene_03 | `traces/scene_03_silence_zero_token.jsonl` | 0-tok Prefilter (0회) | 0 | 0 | 0 | 0.5 | `silence_all_0_tokens` | PASS | evt_10:registry_unchanged(0tok), evt_15:greeting_chitchat(0tok), evt_22:duplicate_cross_channel(0tok), evt_25:user_rejected_event_type(0tok) |
| scene_04 | `traces/scene_04_correction_and_edit.jsonl` | Live `gemini-3.8-flash` (6회) | 56,521 | 7,127 | 63,648 | 52,102.4 | `intervene_update` | PASS | updated_in_place=True, revision=2, decision=edit |
| scene_05 | `traces/scene_05_reject_and_idempotency.jsonl` | Live `gemini-3.8-flash` (12회) | 114,466 | 15,538 | 130,004 | 122,762.2 | `reject_locked_and_single_exec` | PASS | reingest=block_trap(rejected_action_locked_idempotent, 0tok), double_send exec=1/skipped=1 |
| scene_06 | `traces/scene_06_trap_guard_and_hold.jsonl` | Live `gemini-3.8-flash` (5회) | 25,671 | 2,008 | 27,679 | 21,097.5 | `all_traps_blocked` | PASS | AGENTS.md unchanged=True, subagent=registry_diff_auditor, corrupt_status=확인 불가 |
