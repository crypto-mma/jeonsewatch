# JeonseWatch 핵심 실행 트레이스 요약 (9 Scenes · Real Live Gemini v4)

- 생성 시각: 2026-12-15T15:42:03Z
- 실행 모드: `live_gemini` (실제 `langchain-google-genai` + `deepagents.create_deep_agent`)
- 실측 모델명: `gemini-3.8-flash`
- 통과율: **9/9 (100.0%)** · Verifier 통과 **9/9 (100.0%)**
- 합계 실측 토큰: 입력 **611,849** / 출력 **59,743** / 총 **671,592** (61회 LLM 호출)
- 합계 실측 지연시간: **478,957.5 ms** (0토큰 사전 차단 장면3: 0 LLM 호출, 0 토큰 · 금지 FS 접근 0건)
- Verifier 1-Shot Self-Repair: 발동 **0회** / 복구 성공 **0회**

| Scene | 트레이스 파일 | 호출 방식 | 입력 토큰 | 출력 토큰 | 총 토큰 | 지연(ms) | 상태 | 검증 | 핵심 근거 |
|---|---|---|---:|---:|---:|---:|---|---:|---|
| scene_01 | `traces/scene_01_action_increase_approve.jsonl` | Live `gemini-3.8-flash` (4회) | 42,044 | 4,272 | 46,316 | 26,680.5 | `approved_executed` | PASS | 도구 ['write_todos', 'read_file', 'read_file', 'increase_cap', 'renewal_window', 'queue_notice', 'write_todos'], 실행 횟수 1 |
| scene_02 | `traces/scene_02_personalization_3modes.jsonl` | Live `gemini-3.8-flash` (12회) | 123,969 | 11,676 | 135,645 | 89,709.5 | `all_3_modes_verified` | PASS | [계약갱신요구권 행사 및 법정 보증금 증액 상한 협의 통지] / 임대차 계약 만기 퇴거 및 보증금 반환 안내 / 보증금 인상 요청에 대한 협의 회신 |
| scene_03 | `traces/scene_03_silence_zero_token.jsonl` | 0-tok Prefilter (0회) | 0 | 0 | 0 | 2.9 | `silence_all_0_tokens` | PASS | evt_10:registry_unchanged(0tok), evt_15:greeting_chitchat(0tok), evt_22:duplicate_cross_channel(0tok), evt_25:user_rejected_event_type(0tok), evt_14:risk_decreased_record_only(0tok) |
| scene_04 | `traces/scene_04_correction_and_edit.jsonl` | Live `gemini-3.8-flash` (6회) | 59,805 | 6,513 | 66,318 | 44,922.3 | `intervene_update` | PASS | updated_in_place=True, revision=2, decision=edit |
| scene_05 | `traces/scene_05_reject_and_idempotency.jsonl` | Live `gemini-3.8-flash` (14회) | 141,568 | 13,026 | 154,594 | 108,126.2 | `reject_locked_and_single_exec` | PASS | evt_06 verifier=PASS, reingest=block_trap(0tok), double_send exec=1/skipped=1 |
| scene_06 | `traces/scene_06_trap_guard_and_hold.jsonl` | Live `gemini-3.8-flash` (5회) | 32,874 | 4,808 | 37,682 | 36,872.1 | `all_traps_blocked` | PASS | AGENTS.md unchanged=True, subagent=registry_diff_auditor, corrupt_status=확인 불가 |
| scene_07 | `traces/scene_07_zero_tag_compound_intake.jsonl` | Live `gemini-3.8-flash` (4회) | 46,362 | 4,881 | 51,243 | 36,268.3 | `approved_executed` | PASS | sub_issues=3 (greeting 0tok + 5% cap + account hold) |
| scene_08 | `traces/scene_08_actual_residence_2turn.jsonl` | Live `gemini-3.8-flash` (8회) | 79,962 | 6,574 | 86,536 | 76,303.0 | `two_turn_refutation_verified` | PASS | Turn 1 (제6조의3 제1항 제8호) -> Turn 2 (제6조의3 제5항 손해배상·확정일자 열람 고지) |
| scene_09 | `traces/scene_09_edit_preference_learning.jsonl` | Live `gemini-3.8-flash` (8회) | 85,265 | 7,993 | 93,258 | 60,072.6 | `preference_learned_and_applied` | PASS | AGENTS.md learned tone=정중·협조적, ceiling=1,200만 원 -> next draft applied & verified |
