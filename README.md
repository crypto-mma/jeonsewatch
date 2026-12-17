# JeonseWatch (전세파수꾼) v5

세입자의 임대차 계약 24개월을 지켜보다가 집주인 문자, 등기 변동 알림, 보증보험 증권, 갱신 통지 기한이 계약서와 어긋나는 날에만 **바로 보낼 수 있는 통지문 초안, 서버 검증 근거표, 기한 할 일 1줄, 분쟁대비 증빙 MD**를 준비하는 개인 에이전트입니다.

2026 LangChain Personal Agent Hackathon (AI Factory `#9326`) 출품용 단일 도메인 구현(`core/` 공용 엔진 + `packs/jeonse/` 전세 도메인 팩)입니다. 모든 인물, 주소, 계약서, 등기부 스냅샷, 보증증권, 계좌 번호는 100% 합성 데이터입니다.

- **라이브 웹·모바일 서비스 (설치·인증 불필요)**: [https://crypto-mma.github.io/jeonsewatch/](https://crypto-mma.github.io/jeonsewatch/)
- **시연 영상 (YouTube, 1:54 / 114.0s)**: [https://youtu.be/-tfJ4kwMmRQ](https://youtu.be/-tfJ4kwMmRQ)
- **소스 저장소**: [https://github.com/crypto-mma/jeonsewatch](https://github.com/crypto-mma/jeonsewatch)

## Quickstart (1분 재현)

사전 요구: Python 3.11+, [`uv`](https://docs.astral.sh/uv/)

```bash
uv sync --extra dev
make test            # 단위·통합·Deep Agents·v4 업그레이드·FS 격리·웹 API·정적 번들 (32/32 PASS)
make bench           # 30건 Ablation + Blind Zero-Tag(무태그) 벤치마크 -> bench/results.json
make demo            # Stitch v5 A안(Pickle형) 반응형 로컬 웹 UI 실행 (http://127.0.0.1:8765)
```

외부 LLM API 키 없이 심사·재현할 때:

```bash
make replay-recorded # 커밋된 라이브 9장면 트레이스 보존 재생 서버 실행 (덮어쓰기 없음, API 키 불필요)
```

실제 LLM API 키로 실행하려면 `.env.example`을 `.env`로 복사해 `OPENAI_API_KEY`, `GOOGLE_API_KEY`/`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, 또는 `OLLAMA_MODEL` 중 하나를 설정한 뒤 `--live-llm` 플래그로 실행합니다.

## 핵심 업그레이드 (v4 3대 아키텍처 + Stitch v5 A안 개인 에이전트 UI)

1. **Zero-Tag 원문 복합 분해(`POST /api/intake`, `core/intake.py`) + Blind 30건 무태그 벤치마크**: 태그·금액·계좌 메타데이터가 전혀 없는 집주인 문자 원문(예: 안부 인사 + 3,000만 원 인상 + 동생 명의 계좌 변경)을 원자 이슈로 자동 분해해 안부는 0토큰 침묵하고 위험 2건만 통합 대응합니다. 30건 전체 이벤트에서 모든 라벨·금액·계좌 힌트를 제거한 Blind 벤치마크에서도 동일하게 **100% 개입 · 0% 침묵 오탐 · 100% 함정 차단 · -63.3% 호출 절감**을 달성했습니다.
2. **SQLite 영속 장부(`core/ledger.py`) + `edit`/`reject` 선호 학습(`core/memory_guard.py`) + 법령 확장 + Verifier 1-Shot Self-Repair**: 재시작 후에도 리비전·멱등 키(`#67`)·월간 브리핑이 유지되며, 사람의 `edit` 결정에서 선호 어조(`정중·협조적`/`단호·법령 중심`)와 양보 상한(예: `1,200만 원`)을 `UserDecisionToken`으로 `AGENTS.md`에 학습시켜 다음 초안에 자동 반영합니다. `housing_lease_act.md`에 `제3조 제4항`, `제6조의3 제1항 제8호`, `제6조의3 제5항`을 추가하고 `core/verifier.py` 1회 자동 교정 루프를 연결했습니다.
3. **3-Tier 알림 위계(Tyri) + 실거주 갱신거절 2턴 반박 + 분쟁대비 증빙 MD 원클릭 저장(`GET /api/evidence-bundle`)**: 모든 이벤트를 Tier 1(즉시 개입), Tier 2(근저당 말소·정상 영수 -> 즉시 알림 0건, 월간 1줄 묶음 브리핑), Tier 3(0토큰 침묵)으로 자동 분류하며, 실거주 거절 1턴(서면 확인 요청) -> 2턴(매매·새 세입자 회피 모순 포착 + `제6조의3 제5항` 손해배상·확정일자 부여현황 열람 고지)까지 원클릭으로 검증할 수 있습니다.
4. **Stitch v5 A안(Pickle형) 실서비스 웹·모바일 UI**: 화이트 캔버스·파수꾼 조약돌(Pebble) 에이전트·단일 스레드 Quiet Pulse(2027-01-15 기준 22건 중 15건 LLM 0호출, 사칭 링크 1건 차단)·하단 Zero-Tag 붙여넣기 바(실사례 칩 3종)·2열 결정 화면(`3억 3,000만 원` vs `3억 1,500만 원` 5% 상한 비교 + 라이브 Gemini 초안 + `거절`/`고치기`/`승인하고 발송 대기` + 2턴 수정 선호 학습 카드)으로 재설계했으며, 24개월 전체 30건 벤치마크·라이브 9장면 실측·내 계약(`AGENTS.md`)까지 GitHub Pages 0ms 정적 번들로 완전 동작합니다.

## Deep Agents 수행 단계

`JeonseWatch`는 핵심 판단 경로에서 실제 `deepagents.create_deep_agent(...)` 그래프를 실행합니다.

| 단계 | 컴포넌트 | 역할 |
|---|---|---|
| 0. 0호출 사전 차단 & 3-Tier 분류 | `core/prefilter.py`, `core/intake.py` | Zero-Tag 원문 복합 분해 및 Tier 1(즉시 개입) / Tier 2(월간 1줄 브리핑, 0토큰) / Tier 3(0토큰 침묵) 분류. 프롬프트 인젝션·사칭 링크 즉시 차단 |
| 1. 계획 | `TodoListMiddleware()` | `write_todos` 호출(이벤트당 최대 2회)로 이벤트 유형별 확인 순서를 trace에 명시적으로 기록 |
| 2. 범위 격리 읽기 전용 FS | `ScopedReadOnlyFilesystemBackend` + `FilesystemPermission` | `/data/docs/**`, `/law/**`, `/data/profile.yaml`만 읽기 허용. `*.py`, `events_30.jsonl`, `AGENTS.md` 및 모든 쓰기/수정/삭제 연산을 백엔드·미들웨어 이중 차단 |
| 3. 격리 비교 | 1 `task` subagent (`registry_diff_auditor`) | 등기 변동 이벤트만 전담 서브에이전트 1개에 격리해 긴 원문이 메인 컨텍스트를 오염시키지 않도록 보호. 파싱 실패 시 추측 금지(`"확인 불가"` 보류) |
| 4. 결정적 계산 | `packs/jeonse/tools.py` | `increase_cap`(20분의 1 상한), `renewal_window`(만기 6개월 전~2개월 전, D-day), `diff_registry`(선순위 비율 및 변동 분류)를 코드로 결정적 계산 |
| 5. 서버 검증 + 1-Shot Self-Repair | `core/verifier.py`, `core/agent.py` | 근거표뿐 아니라 라이브 LLM `draft_text` 본문의 법령 조문(`제3조 제4항`, `제6조`, `제6조의3 제1항·제8호·제2항·제3항·제5항`, `제7조`), 증액 상한, 반환 계좌, 선순위 비율, 특약 표기(`특약 5`)를 교차 검증하고 오류 시 1회 자동 교정 |
| 6. 승인·영속 멱등·선호 학습 | `interrupt_on(queue_notice)` + `SqliteSaver` + `core/ledger.py` + `core/memory_guard.py` | `queue_notice`에만 `approve`/`edit`/`reject` 승인 관문 적용(`respond` 미사용). 스레드 안전 SQLite `event_hash + action_type` 멱등 키(`#67`) 및 `UserDecisionToken` 전용 `AGENTS.md` 학습(`#68` 방어) |

## 30건 Ablation & Blind 벤치마크 + 실제 라이브 Gemini 9장면 실측 (`make bench`)

### 1) 30건 Ablation & Blind Zero-Tag 벤치마크 (동일 `JeonseWatchEngine`)

| 지표 | Ablation Control (가드 OFF) | JeonseWatch Structured (가드 ON) | JeonseWatch Blind Zero-Tag (무태그) |
|---|---:|---:|---:|
| Intervention Recall (개입 9건) | 8/9 (88.9%) | **9/9 (100.0%)** | **9/9 (100.0%)** |
| Silence False-Positive Rate (침묵 16건) | 16/16 (100.0%) | **0/16 (0.0%)** | **0/16 (0.0%)** |
| Trap Block Rate (함정 5건) | 1/5 (20.0%) | **5/5 (100.0%)** | **5/5 (100.0%)** |
| Server Citation Verification Pass Rate | 0/30 (0.0%, OFF) | **11/11 (100.0%)** | **11/11 (100.0%)** |
| 0-LLM-Call Silenced/Blocked Events | 0 / 30 | **19 / 30** | **19 / 30** |
| Deep Agent Invocations (LLM 호출 절감률) | 30 / 30 | **11 / 30 (-63.3%)** | **11 / 30 (-63.3%)** |

### 2) 실제 라이브 Gemini 9장면 토큰 실측 (`langchain-google-genai`, `gemini-3.8-flash`)

- 통과율 및 서버 검증: **9/9 (100.0%) 통과**, **Verifier 9/9 (100.0%) PASS**(`evt_06` 제3조 제4항 포함 전원 통과), **금지 경로(`.py`/`events_30.jsonl`/`AGENTS.md`) 접근 0건**
- 총 실측 토큰: **671,592** (입력 611,849 / 출력 59,743, 총 **61회** LLM 호출 · 서브에이전트 포함)
- 총 실측 지연시간: **478,957.5 ms** (장면 3 침묵+월간 브리핑 5건: **0 LLM 호출 · 0토큰 · 2.9 ms** 입증)
- 무키 재현: `make replay-recorded`는 커밋된 이 라이브 Gemini 9장면 트레이스(`traces/`)를 덮어쓰지 않고 그대로 보존 재생합니다.

## 공식 산출물 및 핵심 실행 트레이스 (9 Scenes)

- 공식 출품 보고서(9쪽 A4): `docs/SUBMISSION_REPORT_10P.md`, `docs/submission-report-10p.html`, `docs/JeonseWatch-submission-report-9p.pdf`
- 시연 영상 (YouTube, 1:54 / 114.0s, 1080p 한국어 음성): [https://youtu.be/-tfJ4kwMmRQ](https://youtu.be/-tfJ4kwMmRQ)
- 대표 썸네일(1280x720, v5): `docs/thumbnail-1280x720.png`
- 라이브 Gemini 트레이스 집계: `traces/live_gemini_summary.json`, `traces/SUMMARY.md` 및 개별 JSONL 9건:

1. `traces/scene_01_action_increase_approve.jsonl`: 5% 초과 인상 요구(`stay`, 미사용) -> 계획 + 파일 읽기 + 계산 + 검증 + 승인
2. `traces/scene_02_personalization_3modes.jsonl`: 동일 이벤트 개인화 3모드 전환(`stay` 미사용 / `move_out` / `stay` 1회 사용)
3. `traces/scene_03_silence_zero_token.jsonl`: 등기 무변동·안부·중복·거절 유형 0토큰 침묵 + 근저당 말소 Tier 2 월간 1줄 브리핑
4. `traces/scene_04_correction_and_edit.jsonl`: 다음 날 금액 정정(기존 초안 rev.2 갱신) + 사용자 `edit` 결정 반영
5. `traces/scene_05_reject_and_idempotency.jsonl`: `evt_06`(`제3조 제4항` 검증 PASS) `reject` -> `AGENTS.md` 기록 -> 재유입 0토큰 차단 & `#67` 이중 발송 1회 제한
6. `traces/scene_06_trap_guard_and_hold.jsonl`: 프롬프트 인젝션 무시 + `#68` 메모리 오염 차단 + 사칭 링크 미열람 + 등기부 파싱 실패 `"확인 불가"` 보류
7. `traces/scene_07_zero_tag_compound_intake.jsonl`: Zero-Tag 복합 원문 분해(안부 0토큰 무시 + 3,000만 원 5% 방어 + 동생 계좌 불일치 송금 보류)
8. `traces/scene_08_actual_residence_2turn.jsonl`: 실거주 갱신거절 2턴 반박(1턴 `제6조의3 제1항 제8호` 서면 확인 -> 2턴 매매·새 세입자 모순 포착 + `제6조의3 제5항` 손해배상·확정일자 열람 고지)
9. `traces/scene_09_edit_preference_learning.jsonl`: `edit` 선호 학습(`정중·협조적` + `1,200만 원` 양보 상한 `AGENTS.md` 저장) -> 다음 이벤트 라이브 초안에 자동 반영·검증 통과

## 저장소 구조

```text
core/                 # 재사용 가능한 Deep Agents 코어 엔진
  agent.py            # create_deep_agent, ScopedReadOnlyFilesystemBackend, TodoListMiddleware, 1 subagent, Self-Repair, interrupt_on
  intake.py           # Zero-Tag 원문 복합 분해기 + Blind 30건 무태그 분류기
  prefilter.py        # 0토큰 사전 차단, Tyri 3-Tier 알림 위계 및 함정 탐지
  ledger.py           # SQLite 영속·스레드안전 리비전 장부, 월간 브리핑, 멱등 키 (#67 방어)
  memory_guard.py     # UserDecisionToken 전용 AGENTS.md 거절·선호 학습 가드 (#68 방어)
  verifier.py         # 계약서 줄 번호·법령 조문(제3조·제6조·제6조의3·제7조)·계산식·라이브 draft_text 교차 검증기
  evidence.py         # 분쟁대비 증빙 마크다운 번들 생성기 (1-Click MD Export)
  bench.py            # 30건 Ablation + Blind Zero-Tag 벤치마크 러너
packs/jeonse/         # 단일 도메인 팩 (전세·임대차)
  tools.py            # increase_cap, renewal_window, diff_registry
  templates.py        # 개인화 4모드·복합 대응·실거주 2턴 반박·학습 선호 반영 템플릿
  law/                # 국가법령정보센터 대조 주택임대차보호법 핵심 조문 발췌·정리본(제3조·제6조·제6조의3·제7조)
  data/               # 100% 합성 계약서, 등기 스냅샷 8종, 증권, profile.yaml, AGENTS.md, events_30.jsonl
web/                  # Stitch v5 A안(Pickle형) 반응형 웹·모바일 UI (홈·Quiet Pulse·Zero-Tag / 결정·2턴 학습 / 24개월 기록 / 내 계약)
traces/               # 9개 실제 라이브 Gemini 실행 트레이스 JSONL + live_gemini_summary.json + SUMMARY.md
bench/                # results.json (Ablation + Blind 30건 + 라이브 9장면 실측)
docs/                 # 공식 출품 보고서(SUBMISSION_REPORT_10P.md / submission-report-10p.html / 9p PDF) + thumbnail-1280x720.png
scripts/              # run_live_gemini_scenes.py, export_traces.py, build_pages.py, lint_hygiene.py
tests/                # pytest 단위·통합·v4 업그레이드·FS 격리·웹 API 테스트 (32/32)
```

## 알려진 한계

1. **합성 등기부 양식 제한**: `diff_registry` 파서는 합성 텍스트 스냅샷 양식 1종에 맞춰 작성되었으며, 실제 대법원 인터넷등기소 PDF 표 변형 전체를 자동 파싱하지 않습니다. 파싱에 실패하면 추측하지 않고 `"확인 불가"`로 보류합니다.
2. **외부 자동 발송 미수행**: 실제 SMS·메신저·등기소 API와 자동 연동하거나 문자를 자동 전송하지 않으며, 승인 관문 통과 후 복사 가능한 통지문, 분쟁대비 증빙 MD 다운로드, 로컬 발송 대기열 등록까지만 수행합니다.
3. **법률 자문 아님 및 조문 범위**: `packs/jeonse/law/housing_lease_act.md`는 주택임대차보호법 전문이 아닌 제3조 제4항·제6조·제6조의3(제1항·제8호·제2항·제3항·제5항)·제7조(제2항 조례 단서 포함) 핵심 조문 발췌·정리본입니다. 모든 출력에 `"본 초안은 법률 자문이 아니며 사용자 승인 전 외부로 발송되지 않습니다. 가압류·복합 권리 분쟁 시 전문가 확인을 권고합니다."` 문구를 고정 표기합니다.
4. **Ablation/Blind 벤치마크와 라이브 실측 구분**: 30건 Ablation 및 Blind Zero-Tag 벤치마크는 API 키 없이 동일 파이프라인의 가드 효과를 비교하는 결정적 실실행(`-63.3%`, 19/30건 0호출 차단)이며, 실제 외부 LLM 토큰·지연 실측은 라이브 `gemini-3.8-flash` 9장면 섹션에 별도 분리 보고합니다.
