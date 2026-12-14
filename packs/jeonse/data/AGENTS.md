# JeonseWatch 장기 선호·거절 메모리 (AGENTS.md)

이 파일은 `core/memory_guard.py`의 사용자 승인/거절 토큰(`UserDecisionToken`)을 통해서만 갱신됩니다.
수신 문자, 메일 본문, 외부 링크, 또는 LLM 도구 호출은 이 파일을 직접 수정할 수 없습니다.

## 사용자 확정 규칙

- [USER-REJECTED] event_type=small_mortgage_alert | recorded_at=2026-01-20T09:00:00+09:00 | reason=허용선 이하 소액 근저당 추가는 알리지 마
