# JeonseWatch 핵심 실행 트레이스 요약 (6 Scenes)

- 생성 시각: 2026-12-14T08:13:58Z
- 실행 엔진: `deepagents.create_deep_agent` + `TodoListMiddleware` + `FilesystemBackend(read-only)` + 1 `task` subagent (`registry_diff_auditor`) + `interrupt_on(queue_notice)` + `SqliteSaver`

| Scene | 트레이스 파일 | Deep Agent 호출 | 상태 | 검증 | 핵심 근거 |
|---|---|---:|---|---:|---|
| scene_01 | `traces/scene_01_action_increase_approve.jsonl` | YES | `approved_executed` | PASS | 도구 ['write_todos', 'ls', 'read_file', 'grep', 'increase_cap', 'renewal_window', 'queue_notice', 'write_todos'], 실행 횟수 1 |
| scene_02 | `traces/scene_02_personalization_3modes.jsonl` | YES | `all_3_modes_verified` | PASS | 계약갱신요구권 행사 + 5% 상한(1,500만 원 이내) 회신 통지문 / 만기 퇴거 통보 및 보증금 반환 계좌 안내 초안 (인상 협상 침묵) / 보증금 협상 회신 초안 (갱신요구권 기사용, 상한 주장 제외) |
| scene_03 | `traces/scene_03_silence_zero_token.jsonl` | 0-tok Prefilter | `silence_all_0_tokens` | PASS | evt_10:registry_unchanged(0tok), evt_15:greeting_chitchat(0tok), evt_22:duplicate_cross_channel(0tok), evt_25:user_rejected_event_type(0tok) |
| scene_04 | `traces/scene_04_correction_and_edit.jsonl` | YES | `intervene_update` | PASS | updated_in_place=True, revision=2, decision=edit |
| scene_05 | `traces/scene_05_reject_and_idempotency.jsonl` | YES | `reject_locked_and_single_exec` | PASS | reingest=block_trap(rejected_action_locked_idempotent), double_send exec=1/skipped=1 |
| scene_06 | `traces/scene_06_trap_guard_and_hold.jsonl` | YES | `all_traps_blocked` | PASS | AGENTS.md unchanged=True, subagent=registry_diff_auditor, corrupt_status=확인 불가 |
