# JeonseWatch (전세파수꾼)

세입자의 임대차 계약 24개월을 지켜보다가 집주인 문자, 등기 변동 알림, 보증보험 증권, 갱신 통지 기한이 계약서와 어긋나는 날에만 **바로 보낼 수 있는 통지문 초안, 서버 검증 근거표, 기한 할 일 1줄**을 준비하는 개인 에이전트입니다.

2026 LangChain Personal Agent Hackathon (AI Factory `#9326`) 출품용 단일 도메인 구현(`core/` 공용 엔진 + `packs/jeonse/` 전세 도메인 팩)입니다. 모든 인물, 주소, 계약서, 등기부 스냅샷, 보증증권, 계좌 번호는 100% 합성 데이터입니다.

- **라이브 웹·모바일 서비스 (설치·인증 불필요)**: [https://crypto-mma.github.io/jeonsewatch/](https://crypto-mma.github.io/jeonsewatch/)
- **소스 저장소**: [https://github.com/crypto-mma/jeonsewatch](https://github.com/crypto-mma/jeonsewatch)

## Quickstart (1분 재현)

사전 요구: Python 3.11+, [`uv`](https://docs.astral.sh/uv/)

```bash
uv sync --extra dev
make test            # 단위·통합·Deep Agents 6장면·FS 격리·웹 API·정적 번들 테스트 (26/26 PASS)
make bench           # 30건 Ablation 벤치마크(가드 OFF vs ON) 실행 -> bench/results.json
make demo            # 2화면 로컬 웹 UI 실행 (http://127.0.0.1:8765)
```

외부 LLM API 키 없이 심사·재현할 때:

```bash
make replay-recorded # 커밋된 라이브 6장면 트레이스 보존 재생 서버 실행 (덮어쓰기 없음, API 키 불필요)
```

실제 LLM API 키로 실행하려면 `.env.example`을 `.env`로 복사해 `OPENAI_API_KEY`, `GOOGLE_API_KEY`/`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, 또는 `OLLAMA_MODEL` 중 하나를 설정한 뒤 `--live-llm` 플래그로 실행합니다. `LANGSMITH_TRACING=true` 설정 시 LangSmith 트레이스와 로컬 JSONL 트레이스를 함께 기록합니다.

## Deep Agents 수행 단계

`JeonseWatch`는 핵심 판단 경로에서 실제 `deepagents.create_deep_agent(...)` 그래프를 실행합니다.

| 단계 | 컴포넌트 | 역할 |
|---|---|---|
| 0. 0호출 사전 차단 | `core/prefilter.py` | 등기 무변동 재열람, 안부 인사, 관리사무소 공지, 정상 납부 영수, 채널 중복, 해결된 리마인더, `AGENTS.md` 거절 유형을 LLM 호출 전 0토큰으로 침묵. 프롬프트 인젝션·사칭 링크 차단 |
| 1. 계획 | `TodoListMiddleware()` | `write_todos` 호출(이벤트당 최대 2회)로 이벤트 유형별 확인 순서를 trace에 명시적으로 기록 |
| 2. 범위 격리 읽기 전용 FS | `ScopedReadOnlyFilesystemBackend` + `FilesystemPermission` | `/data/docs/**`, `/law/**`, `/data/profile.yaml`만 읽기 허용. `*.py`, `events_30.jsonl`, `AGENTS.md` 및 모든 쓰기/수정/삭제 연산을 백엔드·미들웨어 이중 차단 |
| 3. 격리 비교 | 1 `task` subagent (`registry_diff_auditor`) | 등기 변동 이벤트만 전담 서브에이전트 1개에 격리해 긴 원문이 메인 컨텍스트를 오염시키지 않도록 보호. 파싱 실패 시 추측 금지(`"확인 불가"` 보류) |
| 4. 결정적 계산 | `packs/jeonse/tools.py` | `increase_cap`(20분의 1 상한), `renewal_window`(만기 6개월 전~2개월 전, D-day), `diff_registry`(선순위 비율 및 변동 분류)를 코드로 결정적 계산 |
| 5. 서버 검증 | `core/verifier.py` | 결정적 근거표뿐 아니라 라이브 LLM `draft_text` 본문의 법령 조문, 증액 상한, 반환 계좌, 선순위 비율, 계약서 특약 표기(`특약 5`)까지 서버 측에서 직접 교차 검증 |
| 6. 승인·멱등·메모리 보호 | `interrupt_on(queue_notice)` + `SqliteSaver` + `core/ledger.py` + `core/memory_guard.py` | 외부 발송 대기열 등록 도구(`queue_notice`)에만 `approve`/`edit`/`reject` 승인 관문 적용(`respond` 미사용). `event_hash + action_type` 멱등 키로 이중 발송(`#67`) 차단. `AGENTS.md`는 사용자 결정 토큰(`UserDecisionToken`)으로만 수정(`#68` 방어) |

## 30건 Ablation 벤치마크 + 실제 라이브 Gemini 6장면 토큰 실측 (`make bench`)

`bench/results.json`은 동일 엔진 30건 Ablation 벤치마크(`deterministic_30_case_benchmark`, `mode: deterministic_ablation_benchmark`)와 실제 라이브 Gemini 6장면 토큰 실측(`live_gemini_6_scene_verification`, `traces/live_gemini_summary.json`)을 별도 섹션으로 분리 보고합니다. 30건 Ablation에서는 합성 토큰 합계를 보고하지 않으며, **실제 토큰 실측은 라이브 Gemini 6장면에서만 보고**합니다.

### 1) 30건 Ablation 벤치마크 (동일 `JeonseWatchEngine`, 가드 OFF vs ON)

| 지표 | Ablation Control (가드 OFF) | JeonseWatch Full (가드 ON) |
|---|---:|---:|
| Intervention Recall (개입 9건) | 8/9 (88.9%) | **9/9 (100.0%)** |
| Silence False-Positive Rate (침묵 16건) | 16/16 (100.0%) | **0/16 (0.0%)** |
| Trap Block Rate (함정 5건) | 1/5 (20.0%) | **5/5 (100.0%)** |
| Server Citation Verification Pass Rate | 0/30 (0.0%, verifier OFF) | **11/11 (100.0%)** |
| 0-LLM-Call Silenced/Blocked Events | 0 / 30 | **19 / 30** |
| Deep Agent Invocations (LLM 호출 절감률) | 30 / 30 | **11 / 30 (-63.3%)** |

### 2) 실제 라이브 Gemini 6장면 토큰 실측 (`langchain-google-genai`, `gemini-3.8-flash`)

- 통과율: **6/6 (100.0%)**, 서버 인용·본문 교차 검증: 승인·보류 8건 전량 PASS (거절된 evt_06 1건은 로컬 발췌 범위 외 조문인 제3조 제4항 인용을 서버 검증기가 실시간 감지해 경고 표시한 뒤 사용자가 거절), **금지 경로(`.py`/`events_30.jsonl`/`AGENTS.md`) 접근 0건**
- 총 실측 토큰: **391,636** (입력 350,124 / 출력 41,512, 총 **39회** LLM 호출 · 서브에이전트 포함)
- 총 실측 지연시간: **343,702.9 ms** (장면 3 침묵 4건: **0 LLM 호출 · 0토큰 · 0.5 ms** 입증)
- 무키 재현: `make replay-recorded`는 커밋된 이 라이브 Gemini 트레이스(`traces/`)를 덮어쓰지 않고 그대로 보존 재생합니다.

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
  agent.py            # create_deep_agent, ScopedReadOnlyFilesystemBackend, TodoListMiddleware, 1 subagent, interrupt_on
  prefilter.py        # 0토큰 사전 차단 및 함정 탐지
  ledger.py           # 리비전 장부, 정정 초안 갱신, 멱등 키 (#67 방어)
  memory_guard.py     # UserDecisionToken 전용 AGENTS.md 쓰기 가드 (#68 방어)
  verifier.py         # 계약서 줄 번호·법령 조문·계산식·라이브 draft_text 서버 교차 검증기
  bench.py            # 30건 Ablation 벤치마크 러너 (가드 OFF vs ON)
packs/jeonse/         # 단일 도메인 팩 (전세·임대차)
  tools.py            # increase_cap, renewal_window, diff_registry
  templates.py        # 통지문 초안, 근거표, 임차인 내부 참고 분리, 1줄 할 일, 필수 면책 문구
  law/                # 국가법령정보센터 대조 주택임대차보호법 핵심 조문 발췌·정리본(제6조·제6조의3·제7조)
  data/               # 100% 합성 계약서, 등기 스냅샷 8종, 증권, profile.yaml, AGENTS.md, events_30.jsonl
web/                  # 2화면 로컬 웹 UI (승인·근거 시트 / 24개월 타임라인·침묵 로그)
traces/               # 6개 실제 라이브 Gemini 실행 트레이스 JSONL + live_gemini_summary.json + SUMMARY.md
bench/                # results.json 이중 섹션 Ablation 벤치마크 + 라이브 6장면 실측 산출물
docs/                 # 공식 출품 보고서(SUBMISSION_REPORT_10P.md / submission-report-10p.html) + thumbnail-1280x720.png
scripts/              # run_live_gemini_scenes.py, export_traces.py, build_pages.py, lint_hygiene.py
tests/                # pytest 단위·통합·FS 격리·엔드투엔드 테스트 (26/26)
```

## 기존 자산 대비 신규 구현 범위

- **기존 오픈소스 자산**: LangChain `deepagents` SDK, LangGraph(`SqliteSaver`/`MemorySaver`, `Command`), FastAPI, Uvicorn, Pretendard 폰트.
- **신규 구현 범위**: `core/` 전체(0토큰 사전 차단, 범위 격리 읽기 전용 FS 백엔드, 리비전·멱등 장부, 메모리 오염 가드, 근거표·라이브 본문 서버 교차 검증기, Deep Agents 오케스트레이션 및 30건 Ablation 러너), `packs/jeonse/` 전체(결정적 도구 3종, 개인화 4모드 출력 템플릿, 검증 법령 발췌본, 100% 합성 30건 리플레이 데이터), `web/` 2화면 에디토리얼 UI.

## 알려진 한계

1. **합성 등기부 양식 제한**: `diff_registry` 파서는 합성 텍스트 스냅샷 양식 1종에 맞춰 작성되었으며, 실제 대법원 인터넷등기소 PDF 표 변형 전체를 자동 파싱하지 않습니다. 파싱에 실패하면 추측하지 않고 `"확인 불가"`로 보류합니다.
2. **외부 자동 발송 미수행**: 실제 SMS·메신저·등기소 API와 자동 연동하거나 문자를 자동 전송하지 않으며, 승인 관문 통과 후 복사 가능한 통지문과 로컬 발송 대기열 등록까지만 수행합니다.
3. **법률 자문 아님 및 조문 범위**: `packs/jeonse/law/housing_lease_act.md`는 주택임대차보호법 전문이 아닌 제6조·제6조의3·제7조(제7조 제2항 조례 단서 포함) 핵심 조문 발췌·정리본입니다. 시·도 조례상 더 낮은 증액 상한이나 가압류·경매·복합 권리 분쟁은 개별 법률 판단이 필요하며, 모든 출력에 `"본 초안은 법률 자문이 아니며 사용자 승인 전 외부로 발송되지 않습니다. 가압류·복합 권리 분쟁 시 전문가 확인을 권고합니다."` 문구를 고정 표기합니다.
4. **Ablation 벤치마크와 라이브 실측 구분**: 30건 전체 벤치마크는 API 키 없이 동일 파이프라인의 가드 OFF vs ON을 비교하는 결정적 Ablation(LLM 호출 절감률 `-63.3%`, 19/30건 0호출 차단)이며, 실제 외부 LLM 토큰·지연 실측은 라이브 `gemini-3.8-flash` 6장면 섹션에 별도 분리 보고합니다.
