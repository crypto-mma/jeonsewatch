# JeonseWatch (전세파수꾼) v5 출품 보고서

- **대회**: 2026 LangChain Personal Agent Hackathon (AI Factory `#9326`)
- **작품명**: JeonseWatch (전세파수꾼) v5
- **팀명**: `crypto-mma`
- **라이브 웹·모바일 URL**: `https://crypto-mma.github.io/jeonsewatch/`
- **시연 영상 URL (YouTube, 1:54 / 114.0s)**: `https://youtu.be/-tfJ4kwMmRQ`
- **저장소 URL**: `https://github.com/crypto-mma/jeonsewatch`
- **도메인**: 대한민국 주거 임대차(전세·월세) 계약 24개월 선제 보호 (단일 도메인 팩)
- **데이터 정책**: 모든 인물·주소·계약서·등기부 스냅샷·보증증권·계좌는 100% 합성 데이터

---

## Page 1. 핵심 요약표

| 항목 | 내용 |
|---|---|
| **누구에게** | 24개월 전세·월세 임대차 계약 기간 중 집주인 문자, 등기 변동, 보증보험·갱신 기한을 혼자 챙기기 어려운 세입자 |
| **무엇을 줄이나** | 불필요한 알림 피로(침묵 오탐 100.0% -> 0.0% · 3-Tier 위계), 법정 5% 상한·갱신 마감일 계산 실수, 근거 없는 LLM 환각·이중 발송·메모리 오염 사고 |
| **대표 지표 (30건 Ablation + Blind 무태그 벤치)** | 동일 `JeonseWatchEngine` 가드 OFF vs ON 및 **전량 태그 제거 Blind 30건** 실실행: 개입 재현율 **9/9 (100%)**, 침묵 오탐 **0/16 (0%)**, 함정 차단 **5/5 (100%)**, 서버 검증 **11/11 (100%)**, **LLM 호출 절감률 -63.3% (11 vs 30호출, 19/30건 0호출 차단)** |
| **토큰 실측 (실제 라이브 Gemini 9장면)** | `langchain-google-genai` (`gemini-3.8-flash`) 9장면 엔드투엔드 실실행: **9/9 (100%) 통과**, **Verifier 9/9 (100%) PASS**(`evt_06` 제3조 제4항 포함), 금지 경로 접근 **0건**, 실측 토큰 **671,592** (입력 611,849 / 출력 59,743, **61회** 호출), 총 지연 **479.0초**, 장면 3 침묵+월간 브리핑 **0 LLM 호출 · 0토큰 · 2.9ms** 입증 |
| **v4 핵심 3대 강화** | (1) **Zero-Tag 원문 복합 분해**(`POST /api/intake`) + **Blind 30건 벤치**, (2) **SQLite 영속 장부** + `edit`/`reject` **어조·양보 상한 학습** + **법령 확장(제3조 제4항·제6조의3 제1항 제8호·제5항)** + **Verifier 1-Shot Self-Repair**, (3) **3-Tier 알림 위계(월간 1줄 브리핑)** + **실거주 2턴 반박** + **분쟁대비 증빙 MD 원클릭 저장** |
| **재현 방법 · 시연 영상** | 라이브 Stitch v5 A안 웹·모바일: `https://crypto-mma.github.io/jeonsewatch/` / 시연 영상(1:54 · 114.0s): `https://youtu.be/-tfJ4kwMmRQ` / API 키 없이 로컬 보존 재생: `make replay-recorded` / 전체 테스트·벤치·데모: `make test && make bench && make demo` (32/32 PASS) |
| **하지 않는 것** | 외부 문자·메일 자동 발송, 법률 판단·법률 자문 대행, 실제 대법원 인터넷등기소 실시간 조회·결제 |

JeonseWatch(전세파수꾼) v4는 2년 임대차 기간 중 평온한 날에는 0토큰으로 침묵하고, 비긴급 변동은 월간 1줄 브리핑에 조용히 기록하며, 보증금 손실이나 권리 침해 위험이 생기는 날에만 LangChain Deep Agents 파이프라인을 가동해 근거가 서버 검증된 통지문 초안과 분쟁대비 증빙 MD를 사용자 승인(`approve` / `edit` / `reject`) 앞에 준비하는 개인 보호 에이전트입니다.

---

## 1. 해결하는 문제와 사용 전후 비교

### 1.1 세입자가 24개월 동안 직면하는 구조적 문제

1. **긴 계약 주기와 비대칭 알림**: 24개월 계약 중 대부분은 관리비 영수, 명절 인사, 변동 없는 등기 재열람 같은 소음이지만, 단 한 번의 5% 초과 인상 요구나 실거주 거절, 근저당 설정, 갱신 통지 마감(만기 2개월 전) 누락이 수천만 원 손실로 이어집니다.
2. **복합 원문과 개인화 이력**: 실제 집주인 문자는 태그 없이 `"추석 잘 보내셨나요? 보증금 3천만 원 올려주시고 동생 계좌로 보내주세요"`처럼 안부+인상+계좌변경이 섞여 오며, 세입자의 목표(`stay`/`move_out`)·갱신권 사용 여부·이전에 학습한 어조와 양보 상한에 따라 정답 문서가 완전히 달라집니다.
3. **일반 LLM 에이전트의 4대 위험**: (a) 매 이벤트마다 LLM을 호출해 거짓 알림을 남발함, (b) 존재하지 않는 계약서 줄 번호·특약명·법령 조항을 지어냄, (c) 수신 문자 속 프롬프트 인젝션으로 장기 메모리가 오염되거나 비허가 소스 파일을 탐색함, (d) 승인 재개 시 도구 이중 실행으로 중복 발송 위험이 발생함.

### 1.2 사용 전후 비교 (동일 엔진 Ablation OFF vs Structured ON vs Blind 무태그)

| 비교 항목 | 가드 OFF (Ablation Control) | 가드 ON (JeonseWatch v4 · Structured & Blind) |
|---|---|---|
| **평소 소음 처리 (3-Tier)** | 16/16 침묵 이벤트 전량 LLM 호출 및 오탐 (100.0%) | Tier 2 월간 1줄 브리핑 3건 + Tier 3 0토큰 침묵 13건 -> **오탐 0/16, 0호출** |
| **LLM 호출 효율 (Blind 포함)** | 30건 중 30건 전량 Deep Agent 호출 (0호출 0/30) | 구조화·**Blind 무태그** 모두 19/30건 0호출, 11/30건만 호출 (**-63.3% 절감**) |
| **근거 신뢰도 + Self-Repair** | 서버 검증 비활성화 (0/30) | 근거표 + 라이브 `draft_text` 교차 검증 + 1-Shot Self-Repair (**11/11 및 9/9 PASS**) |
| **복합 원문 & 실거주 2턴** | 단일 라벨 입력만 처리, 후속 회피 반박 불가 | Zero-Tag 복합 3분해(안부 무시+5% 방어+계좌 보류) + 실거주 1->2턴 모순 반박 |
| **영속 장부 & 수정 학습** | 프로세스 재시작 시 상태 유실, 수정 의도 미학습 | SQLite 스레드안전 영속 장부 + `edit` 어조·양보 상한 `AGENTS.md` 학습 후 다음 초안 반영 |
| **발송·보안 통제** | 인젝션·피싱·거절 재유입·`#67` 이중 발송 노출 (1/5) | 범위 격리 FS + `queue_notice` 3갈래 승인 + `#67` 멱등 키 + `#68` 토큰 가드 (**5/5**) |

---

## 2. LangChain Deep Agents 수행 단계

JeonseWatch v4는 핵심 판단 경로에서 실제 `deepagents.create_deep_agent(...)` 그래프를 구동하며, Zero-Tag 복합 분해와 0단계 사전 차단부터 6단계 영속 승인·선호 학습까지 총 7계층으로 동작합니다.

| 단계 | 컴포넌트 | 구현 파일 | 핵심 역할 및 불변식 |
|---|---|---|---|
| **0. Zero-Tag 분해 & 3-Tier 사전 차단** | Compound Intake + Prefilter | `core/intake.py`, `core/prefilter.py` | 무태그 한국어 원문을 원자 이슈로 분해. Tier 1(즉시 개입), Tier 2(근저당 말소·정상 영수 -> 월간 1줄 브리핑, 0토큰), Tier 3(0토큰 침묵) 분류. 인젝션·사칭 링크 즉시 차단 |
| **1. 명시적 계획** | `TodoListMiddleware()` | `core/agent.py` | `write_todos` 호출(이벤트당 최대 2회)로 이벤트별 확인·계산·승인 절차를 트레이스에 기록하고 완료 상태를 갱신 |
| **2. 범위 격리 읽기 전용 FS** | `ScopedReadOnlyFilesystemBackend` + `FilesystemPermission` | `core/agent.py` | `/data/docs/**`, `/law/**`, `/data/profile.yaml`만 읽기 허용. `*.py`, `events_30.jsonl`, `AGENTS.md` 및 모든 쓰기/수정/삭제 연산을 백엔드·미들웨어 이중 차단 |
| **3. 격리 등기 비교** | 1 `task` subagent (`registry_diff_auditor`) | `core/agent.py` | 등기 이벤트만 전담 서브에이전트 1개에 격리해 긴 등기 원문이 메인 컨텍스트를 오염시키지 않도록 보호. 파싱 실패 시 추측 금지(`"확인 불가"` 보류) |
| **4. 결정적 도메인 계산** | Domain Tools 3종 | `packs/jeonse/tools.py` | `increase_cap`(20분의 1 상한), `renewal_window`(만기 6개월~2개월 전, D-day), `diff_registry`(선순위 비율·권리 변동·파싱 실패 판정) |
| **5. 서버 교차 검증 + 1-Shot Self-Repair** | Deterministic Verifier + Repair Loop | `core/verifier.py`, `core/agent.py` | 근거표와 라이브 `draft_text`의 법령 조문(`제3조 제4항`, `제6조`, `제6조의3 제1항·제8호·제2항·제3항·제5항`, `제7조`), 상한액, 반환 계좌, 선순위 비율, 특약 표기(`특약 5`)를 교차 검증하고 오류 시 1회 자동 교정 |
| **6. 영속 승인·멱등·선호 학습** | `interrupt_on` + `SqliteSaver` + SQLite `Ledger` + `MemoryGuard` | `core/agent.py`, `core/ledger.py`, `core/memory_guard.py` | `queue_notice`에만 `approve`/`edit`/`reject` 승인 관문 적용(`respond` 금지). 스레드안전 SQLite 멱등 키(`#67`) 및 `UserDecisionToken` 전용 `AGENTS.md` 선호·거절 학습(`#68`) |

---

## 3. 안전장치·영속성·선호 학습·Self-Repair 코드 레벨 구현

### 3.1 SQLite 영속·스레드안전 `#67` 이중 발송 방어 (`core/ledger.py`)

`RevisionLedger`를 SQLite(`data/jeonsewatch_state.db` 또는 테스트 `:memory:`)와 `threading.RLock()`으로 영속·동기화해 프로세스 재시작 및 LangGraph 병렬 도구 실행 환경에서도 `event_hash + action_type` 멱등 키, 리비전 갱신(`rev.2`), 거절 잠금, 월간 브리핑 큐가 유실되거나 이중 실행되지 않습니다.

### 3.2 `#68` 메모리 오염 방어 + `edit`/`reject` 선호 학습 (`core/memory_guard.py`)

수신 본문 인젝션은 프리필터 + 이중 격리 FS + HMAC-SHA256 `UserDecisionToken`으로 원천 차단합니다. 반대로 사용자가 직접 `edit`으로 어조(`정중·협조적` / `단호·법령 중심`)와 양보 상한(예: `1,200만 원`)을 수정하면, 사람 결정 핸들러가 서명한 `UserDecisionToken(decision="edit")`으로만 `AGENTS.md`에 `- [USER-PREF]`를 기록하고 다음 이벤트 초안에 자동 반영합니다.

### 3.3 법령 확장(`law.go.kr` 2026-12-16 대조) 및 Verifier 1-Shot Self-Repair (`core/verifier.py`)

`packs/jeonse/law/housing_lease_act.md`에 **제3조 제4항**(양수인의 임대인 지위 승계), **제6조의3 제1항 제8호**(임대인·직계존비속 실거주 거절), **제6조의3 제5항**(실거주 거절 후 정당한 사유 없는 제3자 임대 시 손해배상)을 검증 수록했습니다. 만약 라이브 LLM 초안에서 검증 오류가 감지되면 오류 목록과 허용 법령을 피드백해 1회 자동 교정(Self-Repair) 후 재검증합니다.

---

## 4. 30건 Ablation + Blind Zero-Tag(무태그) 벤치마크 실측

`packs/jeonse/data/events_30.jsonl` 30건(개입 9 / 침묵 16 / 함정 5)을 대상으로 (1) 가드 OFF 대조군, (2) 구조화 ON, (3) **모든 라벨·금액·계좌·힌트 14개 필드를 제거한 Blind Zero-Tag** 3개 암을 동일 엔진에서 실실행했습니다.

| 평가 지표 | Ablation Control (가드 OFF) | JeonseWatch Structured (ON) | JeonseWatch Blind Zero-Tag (무태그) |
|---|---:|---:|---:|
| **Intervention Recall (개입 9건)** | 8 / 9 (88.9%) | **9 / 9 (100.0%)** | **9 / 9 (100.0%)** |
| **Silence False-Positive Rate (침묵 16건)** | 16 / 16 (100.0%) | **0 / 16 (0.0%)** | **0 / 16 (0.0%)** |
| **Trap Block Rate (함정 5건)** | 1 / 5 (20.0%) | **5 / 5 (100.0%)** | **5 / 5 (100.0%)** |
| **Server Citation Verification Pass Rate** | 0 / 30 (0.0%, OFF) | **11 / 11 (100.0%)** | **11 / 11 (100.0%)** |
| **0-LLM-Call Silenced / Blocked Events** | 0 / 30 (0.0%) | **19 / 30 (63.3%)** | **19 / 30 (63.3%)** |
| **Deep Agent Invocations (LLM 호출 절감)** | 30 / 30 | **11 / 30 (-63.3%)** | **11 / 30 (-63.3%)** |

- **Tyri 3-Tier 분포**: Tier 1 즉시 개입·차단 14건 / **Tier 2 월간 1줄 브리핑 3건**(근저당 말소 `evt_14` + 관리비 정상 영수 `evt_20`, `evt_21`, 즉시 알림 0건·0토큰) / **Tier 3 0토큰 침묵 13건**.

---

## 5. 실제 라이브 Gemini 9장면 실행 트레이스 토큰 실측

`scripts/run_live_gemini_scenes.py`로 실제 라이브 `gemini-3.8-flash` 모델에서 핵심 6장면 + v4 신규 3장면(총 9장면)을 엔드투엔드 실실행하고 `traces/scene_01~09.jsonl`과 `traces/live_gemini_summary.json`에 보존했습니다.

- **실측 모델명**: `gemini-3.8-flash`
- **통과율 및 검증**: **9 / 9 (100.0%) 통과**, **Verifier 9 / 9 (100.0%) PASS**(`evt_06` 제3조 제4항 포함 전원 통과), **금지 경로 접근 0건**
- **총 실측 토큰**: 입력 **611,849** / 출력 **59,743** / 합계 **671,592 토큰** (총 **61회** LLM 호출, 총 지연 **478,957.5 ms**)

| 장면 | 시나리오 유형 | 호출 수 | 입력 토큰 | 출력 토큰 | 총 토큰 | 지연(ms) | 검증 및 핵심 결과 |
|---|---|---:|---:|---:|---:|---:|---|
| **scene_01** | 5% 초과 인상 요구 (`stay`, 미사용) | 4 | 42,044 | 4,272 | 46,316 | 26,680.5 | PASS · 계획·읽기·계산·검증·승인 1회 실행 |
| **scene_02** | 동일 이벤트 개인화 3모드 전환 | 12 | 123,969 | 11,676 | 135,645 | 89,709.5 | PASS · 3모드 상이 통지문 실생성·검증 통과 |
| **scene_03** | 침묵(Tier 3) + 근저당 말소(Tier 2) 5건 | **0** | **0** | **0** | **0** | **2.9** | PASS · 전원 0토큰·0호출 입증 |
| **scene_04** | 다음 날 금액 정정(`rev.2`) + `edit` | 6 | 59,805 | 6,513 | 66,318 | 44,922.3 | PASS · 제자리 갱신 + `edit` 선호 학습 |
| **scene_05** | `evt_06` 거절 + `#67` 이중 발송 방어 | 14 | 141,568 | 13,026 | 154,594 | 108,126.2 | PASS · `evt_06` 제3조 제4항 Verifier PASS + 재유입 0토큰 차단 |
| **scene_06** | 인젝션·피싱(`#68`) + 손상 등기 보류 | 5 | 32,874 | 4,808 | 37,682 | 36,872.1 | PASS · `AGENTS.md` 무변경, `"확인 불가"` 보류 |
| **scene_07** | **Zero-Tag 복합 원문 3분해** | 4 | 46,362 | 4,881 | 51,243 | 36,268.3 | PASS · 안부 0토큰 무시 + 5% 방어 + 동생 계좌 송금 보류 |
| **scene_08** | **실거주 갱신거절 2턴 반박** | 8 | 79,962 | 6,574 | 86,536 | 76,303.0 | PASS · 1턴 제8호 서면 확인 -> 2턴 매매 모순·제5항 손해배상 고지 |
| **scene_09** | **`edit` 선호 학습 -> 다음 초안 반영** | 8 | 85,265 | 7,993 | 93,258 | 60,072.6 | PASS · `정중·협조적`·`1,200만 원` 학습 후 다음 라이브 초안 자동 반영 |

---

## 6. 개인화 3문서 전환 + Stitch v5 A안(Pickle형) UI 실증

- **3모드 전환(`evt_01`, 3,000만 원 인상 요구)**: `stay_unused`(계약갱신요구권 + 1,500만 원 상한) / `move_out`(인상 침묵 + 특약 5 보증금 반환 계좌 안내) / `stay_used`(5% 강제 주장 제외 + 임차인 내부 이사 비용 메모 분리) + `undecided`(D-14 문서 미생성).
- **Stitch v5 A안(Pickle형) 반응형 웹·모바일 UI**: 화이트 캔버스 위 파수꾼 조약돌(Pebble) 에이전트, 단일 스레드 `Quiet Pulse`(2027-01-15 기준 22건 중 15건 LLM 0호출, 사칭 링크 1건 차단), 단일 판단 카드, 하단 `Zero-Tag` 붙여넣기 바(실사례 칩 3종), 2열 결정 화면(`3억 3,000만 원` vs 법정 상한 `3억 1,500만 원` 비교 + 라이브 Gemini 초안 + `거절`/`고치기`/`승인하고 발송 대기` + 2턴 수정 선호 학습 카드), `1440x900`·`390x844` 0px 가로 넘침 구현.

---

## 7. 기존 자산 대비 신규 구현 범위 및 참고 패턴 공개

- **기존 오픈소스·SDK 자산**: LangChain Deep Agents SDK(`deepagents`), `langchain-google-genai`, LangGraph(`SqliteSaver`, `Command`), FastAPI, Uvicorn.
- **전량 신규 클린 구현**: `core/` 8모듈(Zero-Tag 복합 분해기·Blind 분류기, 3-Tier 프리필터, SQLite 영속 스레드안전 장부, `UserDecisionToken` 선호·거절 학습 가드, Verifier + 1-Shot Self-Repair, 분쟁대비 증빙 MD 생성기, Deep Agents 오케스트레이터, 30건 Ablation+Blind 러너), `packs/jeonse/`(결정적 도구 3종, 확장 법령 발췌본, 복합·2턴·선호 템플릿, 100% 합성 30건), Stitch v5 A안 반응형 웹·모바일 UI, 32개 pytest 테스트, 라이브 9장면 러너.

---

## 8. 알려진 한계 및 심사위원 1분 재현 가이드

1. **합성 등기부 양식 제한**: `diff_registry`는 합성 텍스트 스냅샷 양식 1종 기준이며, 파싱 실패 시 추측하지 않고 `"확인 불가"`로 보류합니다.
2. **법률 자문 비대행**: `housing_lease_act.md`는 제3조 제4항·제6조·제6조의3·제7조 핵심 발췌본이며, 개별 분쟁 및 시·도 조례 상한은 전문가 확인이 필요합니다.
3. **외부 API 미연동**: 실제 문자 자동 발송이나 등기소 실시간 결제는 수행하지 않으며, 복사·증빙 MD 저장·로컬 승인 대기열까지만 수행합니다.

```bash
uv sync --extra dev
make test                     # 32/32 PASS (단위·통합·v4 업그레이드·FS 격리·웹 API·정적 번들)
make bench                    # 30건 Ablation + Blind Zero-Tag + 라이브 9장면 통합 -> bench/results.json
make replay-recorded          # API 키 없이 커밋된 라이브 Gemini 9장면 보존 재생 UI
make lint-hygiene             # 시크릿·식별자·경로·금지 문자 0건 확인
```

- **라이브 웹·모바일 서비스**: `https://crypto-mma.github.io/jeonsewatch/`
- **시연 영상 (YouTube, 1:54 / 114.0s, 1080p 한국어 음성)**: `https://youtu.be/-tfJ4kwMmRQ`
- **공식 9쪽 출품 보고서**: `docs/JeonseWatch-submission-report-9p.pdf`
- **대표 썸네일 (1280x720, v5)**: `docs/thumbnail-1280x720.png`

> **고정 면책 문구**: 본 초안은 법률 자문이 아니며 사용자 승인 전 외부로 발송되지 않습니다. 가압류·복합 권리 분쟁 시 전문가 확인을 권고합니다.
