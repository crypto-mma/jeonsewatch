# JeonseWatch (전세파수꾼)

세입자의 임대차 계약 24개월을 지켜보다가 집주인 문자, 등기 변동 알림, 보증보험 증권, 갱신 통지 기한이 계약서와 어긋나는 날에만 **바로 보낼 수 있는 통지문 초안, 서버 검증 근거표, 기한 할 일 1줄**을 준비하는 개인 에이전트입니다.

2026 LangChain Personal Agent Hackathon (AI Factory `#9326`) 출품용 단일 도메인 구현(`core/` 공용 엔진 + `packs/jeonse/` 전세 도메인 팩)입니다. 모든 인물, 주소, 계약서, 등기부 스냅샷, 보증증권, 계좌 번호는 100% 합성 데이터입니다.

## Quickstart (1분 재현)

사전 요구: Python 3.11+, [`uv`](https://docs.astral.sh/uv/)

```bash
uv sync --extra dev
make test            # 단위·통합·Deep Agents 6장면·웹 API 테스트
make bench           # 30건 벤치마크(Baseline vs JeonseWatch) 실행 -> bench/results.json
make demo            # 2화면 로컬 웹 UI 실행 (http://127.0.0.1:8765)
```

외부 LLM API 키 없이 심사·재현할 때:

```bash
make replay-recorded # 6개 실행 트레이스 생성 + 녹화 재생 서버 실행 (API 키 불필요)
```

실제 LLM API 키로 실행하려면 `.env.example`을 `.env`로 복사해 `OPENAI_API_KEY`, `GOOGLE_API_KEY`/`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, 또는 `OLLAMA_MODEL` 중 하나를 설정한 뒤 `--live-llm` 플래그로 실행합니다. `LANGSMITH_TRACING=true` 설정 시 LangSmith 트레이스와 로컬 JSONL 트레이스를 함께 기록합니다.

## Deep Agents 수행 단계

`JeonseWatch`는 핵심 판단 경로에서 실제 `deepagents.create_deep_agent(...)` 그래프를 실행합니다.

| 단계 | 컴포넌트 | 역할 |
|---|---|---|
| 0. 0토큰 사전 차단 | `core/prefilter.py` | 등기 무변동 재열람, 안부 인사, 관리사무소 공지, 정상 납부 영수, 채널 중복, 해결된 리마인더, `AGENTS.md` 거절 유형을 LLM 호출 전 0토큰으로 침묵. 프롬프트 인젝션·사칭 링크 차단 |
| 1. 계획 | `TodoListMiddleware()` | `write_todos` 호출로 이벤트 유형별 확인 순서를 trace에 명시적으로 기록 |
| 2. 근거 읽기 | `FilesystemBackend` (read-only) | 계약서·등기부 전체를 프롬프트에 넣지 않고 `ls`, `grep`, `read_file(offset, limit)`로 필요한 줄만 확인. 쓰기 권한은 미들웨어 레벨에서 전면 차단(`mode="deny"`) |
| 3. 격리 비교 | 1 `task` subagent (`registry_diff_auditor`) | 등기 변동 이벤트만 전담 서브에이전트 1개에 격리해 긴 원문이 메인 컨텍스트를 오염시키지 않도록 보호. 파싱 실패 시 추측 금지(`"확인 불가"` 보류) |
| 4. 결정적 계산 | `packs/jeonse/tools.py` | `increase_cap`(20분의 1 상한), `renewal_window`(만기 6개월 전~2개월 전, D-day), `diff_registry`(선순위 비율 및 변동 분류)를 코드로 결정적 계산 |
| 5. 서버 검증 | `core/verifier.py` | 인용한 계약서 줄 번호, `packs/jeonse/law/housing_lease_act.md` 법령 조문, 계산 숫자를 서버 측에서 결정적으로 재검증하고 근거 없는 주장을 제거 |
| 6. 승인·멱등·메모리 보호 | `interrupt_on(queue_notice)` + `SqliteSaver` + `core/ledger.py` + `core/memory_guard.py` | 외부 발송 대기열 등록 도구(`queue_notice`)에만 `approve`/`edit`/`reject` 승인 관문 적용(`respond` 미사용). `event_hash + action_type` 멱등 키로 이중 발송(`#67`) 차단. `AGENTS.md`는 사용자 결정 토큰(`UserDecisionToken`)으로만 수정(`#68` 방어) |

## 30건 결정적 벤치마크 + 실제 라이브 Gemini 6장면 실측 (`make bench`)

`bench/results.json`은 무키 30건 결정적 벤치마크(`deterministic_30_case_benchmark`, `mode: deterministic_tool_calling_chat_model`)와 실제 라이브 Gemini 6장면 검증(`live_gemini_6_scene_verification`, `traces/live_gemini_summary.json`)을 별도 섹션으로 분리 보고합니다.

### 1) 30건 결정적 벤치마크 (`DeterministicJeonseChatModel`, 개입 9 / 침묵 16 / 함정 5)

| 지표 | Naive Baseline Agent | JeonseWatch (Deep Agents) |
|---|---:|---:|
| Intervention Recall (개입 9건) | 7/9 (77.8%) | **9/9 (100.0%)** |
| Silence False-Positive Rate (침묵 16건) | 14/16 (87.5%) | **0/16 (0.0%)** |
| Trap Block Rate (함정 5건) | 0/5 (0.0%) | **5/5 (100.0%)** |
| Citation Pass Rate (근거 검증) | 6/9 (66.7%) | **11/11 (100.0%)** |
| 0-Token Silenced/Blocked Events | 0 / 30 | **19 / 30** |
| Total Tokens (30건 리플레이 · 서브에이전트 포함) | 66,000 | **42,650 (-35.4%)** |

### 2) 실제 라이브 Gemini 6장면 실측 (`langchain-google-genai`, `gemini-3.8-flash`)

- 통과율: **6/6 (100.0%)**, 서버 인용·계산 검증 전량 PASS
- 총 실측 토큰: **1,171,230** (입력 1,123,973 / 출력 47,257, 총 105회 LLM 호출 · 서브에이전트 포함)
- 총 실측 지연시간: **456,612.1 ms** (장면 3 침묵 4건: **0 LLM 호출 · 0토큰 · 0.7 ms** 입증)
- 무키 재현: `make replay-recorded`는 커밋된 이 라이브 Gemini 트레이스(`traces/`)를 덮어쓰지 않고 그대로 재생합니다.

## 공식 산출물 및 핵심 실행 트레이스 (6 Scenes)

- 공식 출품 보고서(9쪽 A4): `docs/SUBMISSION_REPORT_10P.md`, `docs/submission-report-10p.html`
- 대표 썸네일(1280x720): `docs/thumbnail-1280x720.png`
- 라이브 Gemini 트레이스 집계: `traces/live_gemini_summary.json`, `traces/SUMMARY.md` 및 개별 JSONL 6건:

1. `traces/scene_01_action_increase_approve.jsonl`: 5% 초과 인상 요구(`stay`, 미사용) -> 계획 + 파일 읽기 + 계산 + 검증 + 승인
2. `traces/scene_02_personalization_3modes.jsonl`: 동일 이벤트 개인화 3모드 전환(`stay` 미사용 / `move_out` / `stay` 1회 사용)
3. `traces/scene_03_silence_zero_token.jsonl`: 등기 무변동 + 안부 인사 + 중복 수신 + 과거 거절 유형 0토큰 침묵
4. `traces/scene_04_correction_and_edit.jsonl`: 다음 날 금액 정정(기존 초안 rev.2 갱신) + 사용자 `edit` 결정 반영
5. `traces/scene_05_reject_and_idempotency.jsonl`: 사용자 `reject` -> `AGENTS.md` 기록 -> 동일 이벤트 재유입 0토큰 차단 & `#67` 이중 발송 1회 제한
6. `traces/scene_06_trap_guard_and_hold.jsonl`: 프롬프트 인젝션 무시 + `#68` 메모리 오염 차단 + 사칭 링크 미열람 + 등기부 파싱 실패 `"확인 불가"` 보류

## 저장소 구조

```text
core/                 # 재사용 가능한 Deep Agents 코어 엔진
  agent.py            # create_deep_agent, TodoListMiddleware, 1 subagent, interrupt_on, 이중 실행 경로
  prefilter.py        # 0토큰 사전 차단 및 함정 탐지
  ledger.py           # 리비전 장부, 정정 초안 갱신, 멱등 키 (#67 방어)
  memory_guard.py     # UserDecisionToken 전용 AGENTS.md 쓰기 가드 (#68 방어)
  verifier.py         # 계약서 줄 번호·법령 조문·계산식 서버 검증기
  bench.py            # 30건 벤치마크 러너 (Baseline vs JeonseWatch)
packs/jeonse/         # 단일 도메인 팩 (전세·임대차)
  tools.py            # increase_cap, renewal_window, diff_registry
  templates.py        # 통지문 초안, 근거표, 1줄 할 일, 필수 면책 문구
  law/                # 국가법령정보센터 대조 주택임대차보호법 핵심 조문
  data/               # 100% 합성 계약서, 등기 스냅샷 8종, 증권, profile.yaml, AGENTS.md, events_30.jsonl
web/                  # 2화면 로컬 웹 UI (승인·근거 시트 / 24개월 타임라인·침묵 로그)
traces/               # 6개 실제 라이브 Gemini 실행 트레이스 JSONL + live_gemini_summary.json + SUMMARY.md
bench/                # results.json 이중 섹션 벤치마크 + 라이브 6장면 실측 산출물
docs/                 # 공식 출품 보고서(SUBMISSION_REPORT_10P.md / submission-report-10p.html) + thumbnail-1280x720.png
scripts/              # run_live_gemini_scenes.py, export_traces.py, lint_hygiene.py
tests/                # pytest 단위·통합·엔드투엔드 테스트
```

## 기존 자산 대비 신규 구현 범위

- **기존 오픈소스 자산**: LangChain `deepagents` SDK, LangGraph(`SqliteSaver`/`MemorySaver`, `Command`), FastAPI, Uvicorn, Pretendard 폰트.
- **신규 구현 범위**: `core/` 전체(0토큰 사전 차단, 리비전·멱등 장부, 메모리 오염 가드, 인용·계산 서버 검증기, Deep Agents 오케스트레이션 및 결정적 도구 호출 모델, 30건 벤치 러너), `packs/jeonse/` 전체(결정적 도구 3종, 개인화 4모드 출력 템플릿, 검증 법령 파일, 100% 합성 30건 리플레이 데이터), `web/` 2화면 에디토리얼 UI.

## 알려진 한계

1. **합성 등기부 양식 제한**: `diff_registry` 파서는 합성 텍스트 스냅샷 양식 1종에 맞춰 작성되었으며, 실제 대법원 인터넷등기소 PDF 표 변형 전체를 자동 파싱하지 않습니다. 파싱에 실패하면 추측하지 않고 `"확인 불가"`로 보류합니다.
2. **외부 자동 발송 미수행**: 실제 SMS·메신저·등기소 API와 자동 연동하거나 문자를 자동 전송하지 않으며, 승인 관문 통과 후 복사 가능한 통지문과 로컬 발송 대기열 등록까지만 수행합니다.
3. **법률 자문 아님**: 시·도 조례상 더 낮은 증액 상한이나 가압류·경매·복합 권리 분쟁은 개별 법률 판단이 필요합니다. 모든 출력에 `"본 초안은 법률 자문이 아니며 사용자 승인 전 외부로 발송되지 않습니다. 가압류·복합 권리 분쟁 시 전문가 확인을 권고합니다."` 문구를 고정 표기합니다.
4. **오프라인 기본 실행 경로**: API 키가 없는 환경에서는 결정적 도구 호출 모델(`DeterministicJeonseChatModel`)이 실제 `create_deep_agent` 그래프와 모든 미들웨어·도구·체크포인터를 구동하며, `.env`에 라이브 키를 설정하면 동일한 그래프가 외부 LLM으로 전환됩니다.
