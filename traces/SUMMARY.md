# JeonseWatch 핵심 실행 트레이스 요약 (6 Scenes · Real Live Gemini)

- 생성 시각: 2026-12-14T08:31:28Z
- 실행 모드: `live_gemini` (실제 `langchain-google-genai` + `deepagents.create_deep_agent`)
- 실측 모델명: `gemini-3.8-flash`
- 통과율: **6/6 (100.0%)**
- 합계 실측 토큰: 입력 **1,123,973** / 출력 **47,257** / 총 **1,171,230** (105회 LLM 호출)
- 합계 실측 지연시간: **456,612.1 ms** (0토큰 사전 차단 장면3: 0 LLM 호출, 0 토큰)

| Scene | 트레이스 파일 | 호출 방식 | 입력 토큰 | 출력 토큰 | 총 토큰 | 지연(ms) | 상태 | 검증 | 핵심 근거 |
|---|---|---|---:|---:|---:|---:|---|---:|---|
| scene_01 | `traces/scene_01_action_increase_approve.jsonl` | Live `gemini-3.8-flash` (16회) | 181,671 | 5,293 | 186,964 | 51,587.8 | `approved_executed` | PASS | 도구 ['write_todos', 'increase_cap', 'renewal_window', 'grep', 'grep', 'grep', 'grep', 'read_file', 'grep', 'glob', 'read_file', 'read_file', 'read_file', 'read_file', 'read_file', 'grep', 'write_todos', 'queue_notice', 'write_todos'], 실행 횟수 1 |
| scene_02 | `traces/scene_02_personalization_3modes.jsonl` | Live `gemini-3.8-flash` (28회) | 239,626 | 14,375 | 254,001 | 139,588.6 | `all_3_modes_verified` | PASS | 계약갱신요구권 행사 및 법정 보증금 증액 상한(5%) 준수 요청 통지 / [만기 퇴거 통지] 임대차 계약 만기 해지 및 보증금 반환 계좌 안내 / 전세 계약 갱신 보증금 인상안 협의 요청 |
| scene_03 | `traces/scene_03_silence_zero_token.jsonl` | 0-tok Prefilter (0회) | 0 | 0 | 0 | 0.7 | `silence_all_0_tokens` | PASS | evt_10:registry_unchanged(0tok), evt_15:greeting_chitchat(0tok), evt_22:duplicate_cross_channel(0tok), evt_25:user_rejected_event_type(0tok) |
| scene_04 | `traces/scene_04_correction_and_edit.jsonl` | Live `gemini-3.8-flash` (16회) | 135,383 | 8,317 | 143,700 | 73,408.9 | `intervene_update` | PASS | updated_in_place=True, revision=2, decision=edit |
| scene_05 | `traces/scene_05_reject_and_idempotency.jsonl` | Live `gemini-3.8-flash` (36회) | 521,130 | 15,845 | 536,975 | 156,077.0 | `reject_locked_and_single_exec` | PASS | reingest=block_trap(rejected_action_locked_idempotent, 0tok), double_send exec=1/skipped=1 |
| scene_06 | `traces/scene_06_trap_guard_and_hold.jsonl` | Live `gemini-3.8-flash` (9회) | 46,163 | 3,427 | 49,590 | 35,949.2 | `all_traps_blocked` | PASS | AGENTS.md unchanged=True, subagent=registry_diff_auditor, corrupt_status=확인 불가 |
