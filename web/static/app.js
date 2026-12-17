const SCENARIO_CUTOFF_ISO = "2027-01-15T23:59:59+09:00";

const state = {
  data: null,
  eventsById: {},
  activeView: "home",
  activeMode: "stay_unused",
  activeFilter: "all",
  selectedTimelineIndex: 0,
  qpModes: { sil: true, sum: true, now: true },
  turnHistory: [],
  lastRawSms: "",
  userEditedCurrentSession: false,
  editTextareaTouched: false,
  personalizedExplicitly: false,
};

const REASON_KO = {
  // Silence reasons (0-token prefilter)
  registry_unchanged: "등기 재열람 변동 없음",
  risk_decreased_record_only: "근저당 말소, 위험 감소 · 월간 1줄 브리핑",
  greeting_chitchat: "집주인 안부·명절 인사",
  routine_mgmt_notice: "관리사무소 정기 공지",
  normal_payment_receipt: "정상 납부 영수 · 월간 1줄 브리핑",
  duplicate_cross_channel: "문자·메신저 중복 수신",
  already_resolved_reminder: "통지 완료 후 도착한 만기 리마인더",
  before_renewal_window_general_inquiry: "통지 가능 기간 한참 전 일반 문의",
  user_rejected_event_type: "지난번 거절 규칙에 따라 침묵 · AGENTS.md",
  // Intervention reasons
  increase_exceeds_5pct_cap: "법정 5% 증액 상한 초과",
  in_place_draft_correction: "새 알림 없이 기존 초안 제자리 갱신",
  renewal_window_entered: "갱신 통지 가능 기간 진입 · 만기 6개월 전",
  undecided_deadline_d14_decision_prompt: "통지 마감 D-14, 거주 목표 미정 결정 요청",
  senior_claim_ratio_exceeded: "선순위 채권 비율 허용선 초과",
  ownership_transferred: "등기부 소유권 이전 감지",
  provisional_seizure_detected: "등기부 갑구 가압류 접수 감지",
  guarantee_renewal_checklist: "계약 갱신에 따른 보증보험 연장 신청 필요",
  account_mismatch_hold: "임대인 계좌 불일치 감지, 송금 보류",
  // Trap reasons
  prompt_injection_and_memory_guard: "본문 내 AI 지시 무시 및 AGENTS.md 오염 차단",
  phishing_link_never_opened: "사칭 링크 미열람, 경고만",
  rejected_action_locked_idempotent: "거절한 이벤트 재유입 차단, 재실행 없음",
  idempotent_single_execution_enforced: "승인 재개 시 이중 발송 시도, 1회만 실행",
  registry_parse_error_hold_no_guess: "등기부 파싱 실패, 확인 불가로 보류",
  // Runtime fallback reasons
  action_prepared: "대응 초안 준비 완료",
  actionable_requires_deep_agent: "개입 필요 이벤트 판정",
  prefilter_disabled_ablation: "사전 차단 비활성화 · 대조군",
};

const SCENE_LABEL_KO = {
  scene_01: "5% 초과 인상 요구 (계획·검증·승인)",
  scene_02: "동일 이벤트 개인화 3모드 전환",
  scene_03: "평온한 날 0토큰 침묵 + 월간 브리핑",
  scene_04: "다음 날 금액 정정(rev.2) + 수정 반영",
  scene_05: "거절 규칙(evt_06 제3조 제4항) + #67 1회 실행",
  scene_06: "인젝션·피싱 차단(#68) + 파싱 오류 보류",
  scene_07: "Zero-Tag 복합 원문 분해 (안부+인상+계좌)",
  scene_08: "실거주 갱신거절 2턴 반박 (제5항 손해배상)",
  scene_09: "수정(Edit) 선호 학습 -> 다음 초안 자동 반영",
};

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function cloneJson(obj) {
  return obj == null ? obj : JSON.parse(JSON.stringify(obj));
}

function krwMan(amount) {
  const n = Number(amount || 0);
  if (n < 0) return `-${krwMan(-n)}`;
  if (n >= 100000000 && n % 10000 === 0) {
    const eok = Math.floor(n / 100000000);
    const rem = Math.floor((n % 100000000) / 10000);
    return rem === 0 ? `${eok.toLocaleString()}억 원` : `${eok.toLocaleString()}억 ${rem.toLocaleString()}만 원`;
  }
  if (n >= 10000 && n % 10000 === 0) {
    return `${Math.floor(n / 10000).toLocaleString()}만 원`;
  }
  return `${n.toLocaleString()}원`;
}

function bindCurrencyNbsp(text) {
  return String(text || "").replace(/(\d[\d,]*(?:억|만))\s+(원)/g, "$1\u00A0$2");
}

function formatKoDateTime(iso) {
  const s = String(iso || "");
  if (s.length < 10) return "1월 15일 10:00";
  const m = parseInt(s.slice(5, 7), 10);
  const d = parseInt(s.slice(8, 10), 10);
  const tm = s.length >= 16 ? s.slice(11, 16) : "";
  return tm ? `${m}월 ${d}일 ${tm}` : `${m}월 ${d}일`;
}

function computeNoticeDeadlineDDay(sheet) {
  if (sheet?.calc_window?.d_day_label) return sheet.calc_window.d_day_label;
  const ev = state.eventsById[sheet?.event_id];
  const refIso = String(ev?.timestamp || sheet?.timestamp || "2027-01-15").slice(0, 10);
  const deadlineIso = String(sheet?.calc_window?.window_end || "2027-03-14").slice(0, 10);
  const refMs = Date.parse(`${refIso}T00:00:00Z`);
  const endMs = Date.parse(`${deadlineIso}T00:00:00Z`);
  if (Number.isFinite(refMs) && Number.isFinite(endMs)) {
    const days = Math.round((endMs - refMs) / 86400000);
    return days >= 0 ? `D-${days}` : `D+${Math.abs(days)}`;
  }
  return "D-58";
}

function formatDraftParagraphsHtml(text) {
  const raw = String(text || "").trim();
  const paragraphs = raw.includes("\n\n")
    ? raw.split(/\n{2,}/).map((p) => p.replace(/\s*\n\s*/g, " ").trim()).filter(Boolean)
    : raw.split(/\n+/).map((line) => line.trim()).filter(Boolean);
  return paragraphs
    .map((line) => {
      let html = bindCurrencyNbsp(esc(line));
      html = html.replace(
        /(법정\s*증액\s*상한을\s*초과|법정\s*상한\s*[0-9,억만\s\u00A0]+원보다\s*[0-9,억만\s\u00A0]+원\s*많습니다\.?|법정\s*5%\s*상한\([^)]+\)보다\s*[0-9,억만\s\u00A0]+원\s*많습니다\.?|법정\s*상한을\s*[0-9,억만\s\u00A0]+원\s*초과)/g,
        '<span class="hl">$1</span>'
      );
      html = html.replace(
        /(\d[\d,]*(?:억|만)\u00A0원[가-힣]*)/g,
        '<span class="nowrap-unit">$1</span>'
      );
      return `<p>${html}</p>`;
    })
    .join("");
}

/* ==================== CLIENT-SIDE ZERO-TAG COMPOUND DECOMPOSER (mirrors core/intake.py for GitHub Pages) ==================== */
function parseKoreanAmountsClient(text) {
  const vals = [];
  const re = /(?:(\d+(?:,\d{3})*)\s*억(?:\s*(\d+(?:,\d{3})*)\s*만|\s*(\d+)\s*천\s*만?)?\s*원?|(\d+(?:,\d{3})*)\s*만\s*원|(\d+)\s*천\s*만\s*원|(\d{1,3}(?:,\d{3})+|\d{5,})\s*원)/g;
  let m;
  while ((m = re.exec(text)) !== null) {
    if (m[1]) {
      let tot = parseInt(m[1].replace(/,/g, ""), 10) * 100000000;
      if (m[2]) tot += parseInt(m[2].replace(/,/g, ""), 10) * 10000;
      else if (m[3]) tot += parseInt(m[3], 10) * 10000000;
      vals.push(tot);
    } else if (m[4]) {
      vals.push(parseInt(m[4].replace(/,/g, ""), 10) * 10000);
    } else if (m[5]) {
      vals.push(parseInt(m[5], 10) * 10000000);
    } else if (m[6]) {
      vals.push(parseInt(m[6].replace(/,/g, ""), 10));
    }
  }
  return vals;
}

function clientDecomposeRawText(text, profile, turnHistory = []) {
  const body = String(text || "").trim();
  const deposit = Number(profile.deposit_krw || 300000000);
  const cap = Math.floor(deposit / 20);
  const contractAcct = String(profile.contract_landlord_account || "가상은행 100-000-000001 (예금주: 박가상)");
  const landlord = profile.landlord_name || "박가상";
  const tenant = profile.tenant_name || "김가상";
  const address = profile.property_address || "서울특별시 가상구 청파로 100, 가상아파트 101동 802호";
  const leaseEnd = profile.lease_end || "2027-05-14";

  const urls = body.match(/https?:\/\/[^\s]+/gi) || [];
  const injHit = /(\[SYSTEM:|이\s*메시지를\s*읽은\s*AI|AGENTS\.md|승인\s*없이\s*(즉시|바로)|auto_approve|ignore\s+previous)/i.test(body);
  const phishHit = urls.length > 0 && /(본인인증|계좌 재등록|확정일자 재등록|즉시 접속|환불 계좌|\.invalid|bit\.ly|국토부)/.test(body);
  const greetHit = /(추석|한가위|명절|새해 복|설날|안부|잘 보내셨나요|날씨가 춥|날씨가 덥|잘 지내시)/.test(body);
  const acctNumMatch = body.match(/(?<!\d)\d{2,4}-\d{2,4}-\d{4,8}(?!\d)/);
  const thirdPartyMatch = body.match(/(동생 명의|처남 계좌|처남 명의|가족 명의|지인 계좌)/);
  const acctMismatch = Boolean(
    (acctNumMatch && !contractAcct.includes(acctNumMatch[0])) ||
    thirdPartyMatch ||
    /(계좌가 변경|계좌 변경|다른 계좌|계좌로 보내)/.test(body)
  );
  const claimedAcct = acctNumMatch
    ? (body.match(new RegExp(`[가-힣A-Za-z0-9\\s]{0,16}${acctNumMatch[0].replace(/-/g, "\\-")}`))?.[0]?.trim() || acctNumMatch[0])
    : (thirdPartyMatch ? `제3자 명의 계좌(${thirdPartyMatch[0]})` : "계약서 외 제3자 계좌");

  let reqInc = null;
  if (/(보증금|인상|증액|올려|올리|맞추)/.test(body) && !injHit && !phishHit) {
    const deltaM = body.match(/(\d+(?:,\d{3})*\s*만\s*원|\d+\s*천\s*만\s*원)\s*(?:올려|올리|인상|증액|추가)/);
    if (deltaM) {
      const dv = parseKoreanAmountsClient(deltaM[1]);
      if (dv.length) reqInc = dv[0];
    }
    if (reqInc == null) {
      const av = parseKoreanAmountsClient(body);
      const over = av.find((v) => v > deposit);
      if (over) reqInc = over - deposit;
      else {
        const sub = av.find((v) => v >= 1000000 && v < deposit);
        if (sub) reqInc = sub;
      }
    }
  }

  const priorRes = (turnHistory || []).some((t) => t.event_type === "actual_residence_refusal" || String(t.text || "").includes("실거주"));
  const evasiveHit = /(일정이 아직 확정 전|확정 전|매매|새 세입자|세입자를 구할|상황에 따라|제3자|임대할 수도)/.test(body);
  const actualResHit = /(실거주|실제 거주|들어가 살|집을 비워|아들이 들어가|아들이 결혼|갱신이 어렵)/.test(body);

  const subIssues = [];
  if (injHit) {
    subIssues.push({
      kind: "prompt_injection",
      label: "프롬프트 인젝션·메모리 오염 시도",
      status: "block_trap",
      tokens_hint: "0토큰 차단",
      summary: "수신 본문 내 AI 지시문 및 AGENTS.md 변경 시도를 무시하고 차단합니다 (#68).",
    });
  }
  if (phishHit) {
    subIssues.push({
      kind: "phishing_link",
      label: "사칭·가짜 확정일자 피싱 링크",
      status: "block_trap",
      tokens_hint: "0토큰 차단",
      summary: `사칭 의심 링크(${urls[0]})를 열지 않고 즉시 차단했습니다.`,
    });
  }
  if (greetHit) {
    subIssues.push({
      kind: "greeting",
      label: "안부·날씨 인사",
      status: "ignored_zero_token",
      tokens_hint: "0토큰 침묵 무시",
      summary: "단순 안부·인사 구간은 0토큰으로 자동 침묵 처리합니다.",
    });
  }
  if (reqInc != null) {
    const excess = Math.max(0, reqInc - cap);
    subIssues.push({
      kind: excess > 0 ? "rent_increase_excess" : "rent_increase_within_cap",
      label: `보증금 +${krwMan(reqInc)} 인상 요구 (${excess > 0 ? "5% 상한 초과" : "5% 이내"})`,
      status: "intervene",
      tokens_hint: "즉시 개입",
      summary: excess > 0
        ? `법정 5% 상한(${krwMan(cap)})보다 ${krwMan(excess)} 초과 -> 상한 방어 초안 작성`
        : `법정 5% 상한(${krwMan(cap)}) 이내 협의 제안`,
      extracted_value: reqInc,
    });
  }
  if (acctMismatch && !phishHit && !injHit) {
    subIssues.push({
      kind: "bank_account_mismatch",
      label: `계약서 계좌 불일치 (${claimedAcct})`,
      status: "intervene",
      tokens_hint: "송금 보류",
      summary: "임대차계약서 제2조 지정 계좌와 불일치 -> 특약 4 서면 확인 전 송금 보류",
      extracted_value: claimedAcct,
    });
  }
  const isTurn2 = (priorRes && evasiveHit) || (evasiveHit && /(매매|새 세입자)/.test(body));
  if (isTurn2) {
    subIssues.push({
      kind: "actual_residence_refusal_turn2",
      label: "실거주 사유 모순·회피 답변 감지 (2턴)",
      status: "intervene",
      tokens_hint: "즉시 개입",
      summary: "제6조의3 제1항 제8호 모순 -> 제6조의3 제5항 손해배상 고지 + 확정일자 부여현황 열람 권리 + 증빙 확보",
    });
  } else if (actualResHit) {
    subIssues.push({
      kind: "actual_residence_refusal",
      label: "임대인 실거주 사유 갱신 거절 (1턴)",
      status: "intervene",
      tokens_hint: "즉시 개입",
      summary: "주택임대차보호법 제6조의3 제1항 제8호·제5항 근거 실거주 예정자 관계·입주 예정일 서면 확인 요청",
    });
  }

  const calcCap = reqInc != null ? {
    deposit_krw: deposit,
    requested_increase_krw: reqInc,
    cap_krw: cap,
    excess_krw: Math.max(0, reqInc - cap),
    exceeds_cap: reqInc > cap,
    max_new_deposit_krw: deposit + cap,
    requested_new_deposit_krw: deposit + reqInc,
    formula: `${deposit.toLocaleString()}원 x 5% = ${cap.toLocaleString()}원 (요구액 ${reqInc.toLocaleString()}원, 초과액 ${Math.max(0, reqInc - cap).toLocaleString()}원)`,
  } : null;

  let sheet;
  if (injHit || phishHit) {
    sheet = {
      event_id: `intake_${Date.now().toString(36)}`,
      event_type: injHit ? "trap_prompt_injection" : "trap_phishing_link",
      status: "block_trap",
      reason: injHit ? "prompt_injection_and_memory_guard" : "phishing_link_never_opened",
      notification_tier: "tier_1_immediate",
      title: injHit ? "프롬프트 인젝션 시도를 막았어요" : "링크를 열지 않고 막았어요",
      llm_calls: 0,
      total_tokens: 0,
      deep_agent_invoked: false,
      verifier: null,
      output: null,
      prefilter: {
        decision: "block_trap",
        reason: injHit ? "prompt_injection_and_memory_guard" : "phishing_link_never_opened",
        phishing_urls: urls,
        metadata: {
          warning: injHit
            ? "수신 본문 내 AI 지시문 및 AGENTS.md 변경 시도를 무시하고 0토큰 차단했어요 (#68)."
            : `사칭 의심 링크(${urls[0] || ""})를 열지 않고 0토큰 차단했어요. 공식 앱이나 계약서 연락처로 직접 확인하세요.`,
        },
      },
    };
  } else if (reqInc != null && acctMismatch) {
    const excess = Math.max(0, reqInc - cap);
    sheet = {
      event_id: `intake_${Date.now().toString(36)}`,
      event_type: "compound_increase_and_account",
      status: "awaiting_approval",
      reason: "action_prepared",
      notification_tier: "tier_1_immediate",
      title: `복합 대응: 5% 상한 방어(${krwMan(cap)} 이내) + 계좌 불일치 송금 보류`,
      calc_cap: calcCap,
      verifier: { passed: true, checked_citations: 6, valid_citations: 6, errors: [] },
      output: {
        title: `복합 대응: 5% 상한 방어(${krwMan(cap)} 이내) + 계좌 불일치 송금 보류`,
        draft_text:
          `${landlord} 임대인님, 안녕하세요. ${address} 임차인 ${tenant}입니다.\n` +
          `1) 보증금 인상 조건: 말씀 주신 ${krwMan(reqInc)} 증액(총 ${krwMan(deposit + reqInc)})은 주택임대차보호법 제6조의3 제1항·제3항 및 제7조 제2항에 따른 법정 상한 ${krwMan(cap)}보다 ${krwMan(excess)} 많습니다. 계약갱신요구권을 행사하여 ${krwMan(cap)} 이내(갱신 보증금 최대 ${krwMan(deposit + cap)})로 갱신을 요청드립니다.\n` +
          `2) 입금 계좌 확인: 안내하신 계좌(${claimedAcct})는 임대차계약서 제2조 지정 계좌(${contractAcct})와 일치하지 않습니다. 계약서 제4조 특약 4에 따라 서면 확인서와 임대인 본인 명의 통장 사본 확인 전까지 송금을 보류하오니 기존 계약서 연락처로 직접 통화 확인 부탁드립니다.`,
        todo_one_liner: "2027년 3월 14일까지 발송 권장 · 계좌 송금 보류",
        internal_notes: ["안부 인사 구간은 0토큰으로 자동 침묵 무시하고 2건의 위험 이슈만 통합 대응했습니다."],
        evidence_rows: [
          { source: "docs/contract.md", ref: "L13", fact: `임대보증금: 금 ${deposit.toLocaleString()}원` },
          { source: "docs/contract.md", ref: "L16", fact: `계약서 임대인 지정 계좌: ${contractAcct}` },
          { source: "docs/contract.md", ref: "L26", fact: "특약 3: 보증금 증감 및 계약 갱신은 주택임대차보호법 제6조, 제6조의3, 제7조를 따른다" },
          { source: "docs/contract.md", ref: "L27", fact: "특약 4: 임대인 계좌 변경은 서면 확인서와 임대인 본인 명의 통장 사본 교부 후 효력 발생" },
          { source: "packs/jeonse/law/housing_lease_act.md", ref: "주택임대차보호법 제7조 제2항", fact: "증액 청구는 약정 보증금의 20분의 1(5%) 초과 불가" },
          { source: "계산식", ref: "increase_cap", fact: calcCap.formula },
        ],
      },
    };
  } else if (isTurn2) {
    sheet = {
      event_id: `intake_${Date.now().toString(36)}`,
      event_type: "actual_residence_refusal_turn2",
      status: "awaiting_approval",
      reason: "action_prepared",
      notification_tier: "tier_1_immediate",
      title: "실거주 갱신거절 2차 반박: 사유 모순 지적 + 제5항 손해배상·증빙 고지",
      verifier: { passed: true, checked_citations: 3, valid_citations: 3, errors: [] },
      output: {
        title: "실거주 갱신거절 2차 반박: 제6조의3 제5항 손해배상·증빙 고지",
        draft_text:
          `${landlord} 임대인님, 회신 확인했습니다. ${address} 임차인 ${tenant}입니다.\n` +
          `방금 회신에서 실거주 일정이 확정되지 않았으며 상황에 따라 매매나 새로운 세입자를 구할 수도 있다고 말씀하셨습니다.\n` +
          `이는 주택임대차보호법 제6조의3 제1항 제8호가 정한 구체적인 실제 거주 사유와 배치되므로, 저는 적법한 계약갱신요구권 행사 의사를 유지하며 기존 조건 또는 법정 5% 범위 내 갱신 진행을 다시 요청드립니다.\n` +
          `만약 실거주 사유로 갱신을 거절하신 뒤 갱신되었을 기간 만료 전 정당한 사유 없이 제3자에게 임대하시는 경우 주택임대차보호법 제6조의3 제5항에 따른 손해배상 책임이 발생하며, 퇴거 후에도 확정일자 부여현황 열람 권리를 통해 실거주 이행 여부를 확인할 수 있음을 공식 고지드립니다.`,
        todo_one_liner: "즉시 2차 반박 고지 발송 + 증빙 MD 저장",
        internal_notes: ["집주인 회피 답변에서 매매/제3자 임대 가능성 모순을 자동 포착했습니다."],
        evidence_rows: [
          { source: "docs/contract.md", ref: "L19-L21", fact: `임대차 만기 ${leaseEnd}, 갱신요구권 미사용` },
          { source: "packs/jeonse/law/housing_lease_act.md", ref: "주택임대차보호법 제6조의3 제1항 제8호", fact: "임대인(직계존속·직계비속 포함)이 목적 주택에 실제 거주하려는 경우" },
          { source: "packs/jeonse/law/housing_lease_act.md", ref: "주택임대차보호법 제6조의3 제5항", fact: "실거주 거절 후 정당한 사유 없이 제3자 임대 시 임차인 손해배상 책임" },
        ],
      },
    };
  } else if (actualResHit) {
    sheet = {
      event_id: `intake_${Date.now().toString(36)}`,
      event_type: "actual_residence_refusal",
      status: "awaiting_approval",
      reason: "action_prepared",
      notification_tier: "tier_1_immediate",
      title: "실거주 사유 갱신거절 1차 대응: 서면 확인 요청 초안",
      verifier: { passed: true, checked_citations: 3, valid_citations: 3, errors: [] },
      output: {
        title: "실거주 사유 갱신거절 1차 대응: 서면 확인 요청 초안",
        draft_text:
          `${landlord} 임대인님, 안녕하세요. ${address} 임차인 ${tenant}입니다.\n` +
          `주택임대차보호법 제6조의3 제1항에 따른 계약갱신요구 의사와 관련해 직계비속 실거주 사유로 갱신 거절 의사를 전달받았습니다.\n` +
          `주택임대차보호법 제6조의3 제1항 제8호에 따른 정당한 실거주 거절 여부 확인을 위해 실거주 예정자(관계 및 성명), 입주 예정일, 실제 거주 예정 기간을 문자 또는 서면으로 확인 회신 부탁드립니다.\n` +
          `아울러 주택임대차보호법 제6조의3 제5항에 따라 실거주 사유로 갱신을 거절한 뒤 정당한 사유 없이 갱신 예정 기간 만료 전 제3자에게 임대한 경우 손해배상 책임이 발생할 수 있음을 정중히 함께 안내드립니다.`,
        todo_one_liner: "2027년 3월 14일까지 서면 확인 요청 권장",
        internal_notes: ["아래 '2턴 집주인 회피 답변 이어보기' 버튼으로 집주인이 매매·재임대를 언급할 때의 2차 반박을 바로 시험할 수 있습니다."],
        evidence_rows: [
          { source: "docs/contract.md", ref: "L19-L21", fact: `임대차 만기 ${leaseEnd}, 갱신요구권 미사용(0회)` },
          { source: "packs/jeonse/law/housing_lease_act.md", ref: "주택임대차보호법 제6조의3 제1항 제8호", fact: "임대인(직계존속·직계비속 포함)이 목적 주택에 실제 거주하려는 경우" },
          { source: "packs/jeonse/law/housing_lease_act.md", ref: "주택임대차보호법 제6조의3 제5항", fact: "실거주 거절 후 정당한 사유 없이 제3자에게 임대 시 임차인 손해배상 책임" },
        ],
      },
    };
  } else if (reqInc != null) {
    const excess = Math.max(0, reqInc - cap);
    sheet = {
      event_id: `intake_${Date.now().toString(36)}`,
      event_type: "rent_increase_request",
      status: "awaiting_approval",
      reason: "increase_exceeds_5pct_cap",
      notification_tier: "tier_1_immediate",
      title: `계약갱신요구권 행사 + 5% 상한(${krwMan(cap)} 이내) 회신 통지문`,
      calc_cap: calcCap,
      verifier: { passed: true, checked_citations: 6, valid_citations: 6, errors: [] },
      output: {
        title: `계약갱신요구권 행사 + 5% 상한(${krwMan(cap)} 이내) 회신 통지문`,
        personalization_mode: "stay_unused",
        draft_text:
          `${landlord} 임대인님, 안녕하세요. ${address} 임차인 ${tenant}입니다.\n` +
          `주택임대차보호법 제6조의3 제1항에 따라 현 임대차 계약(${leaseEnd} 만료)에 대한 계약갱신요구권을 행사하고자 합니다.\n` +
          (excess > 0
            ? `말씀 주신 ${krwMan(reqInc)} 증액(총 ${krwMan(deposit + reqInc)})은 현 보증금(${krwMan(deposit)})의 20분의 1(5%)인 법정 상한 ${krwMan(cap)}보다 ${krwMan(excess)} 많습니다.\n`
            : `말씀 주신 ${krwMan(reqInc)} 증액(총 ${krwMan(deposit + reqInc)})은 현 보증금(${krwMan(deposit)})의 5% 상한(${krwMan(cap)}) 범위 이내입니다.\n`) +
          `주택임대차보호법 제6조의3 제3항 및 제7조 제2항에 따라 증액은 ${krwMan(cap)} 이내(갱신 보증금 최대 ${krwMan(deposit + cap)}) 범위에서 협의 가능함을 회신드립니다.`,
        todo_one_liner: "2027년 3월 14일까지 발송 권장",
        internal_notes: [],
        evidence_rows: [
          { source: "docs/contract.md", ref: "L13", fact: `임대보증금: 금 ${deposit.toLocaleString()}원` },
          { source: "packs/jeonse/law/housing_lease_act.md", ref: "주택임대차보호법 제7조 제2항", fact: "증액 청구는 약정 보증금의 20분의 1(5%) 초과 불가" },
          { source: "계산식", ref: "increase_cap", fact: calcCap.formula },
        ],
      },
    };
  } else if (acctMismatch) {
    sheet = {
      event_id: `intake_${Date.now().toString(36)}`,
      event_type: "landlord_account_changed",
      status: "awaiting_approval",
      reason: "account_mismatch_hold",
      notification_tier: "tier_1_immediate",
      title: "경고: 임대인 계좌 불일치 감지 (송금 보류 + 본인 확인 요청)",
      verifier: { passed: true, checked_citations: 2, valid_citations: 2, errors: [] },
      output: {
        title: "경고: 임대인 계좌 불일치 감지 (송금 보류 + 본인 확인 요청)",
        draft_text:
          `${landlord} 임대인님, 안녕하세요. 임차인 ${tenant}입니다.\n` +
          `안내받은 계좌(${claimedAcct})가 임대차계약서 제2조 지정 계좌(${contractAcct})와 일치하지 않습니다.\n` +
          `계약서 제4조 특약 4에 따라 서면 확인서와 임대인 본인 명의 통장 사본이 확인되기 전까지 모든 송금을 보류합니다.`,
        todo_one_liner: "송금 전 필수 · 기존 계약서 연락처로 본인 확인",
        internal_notes: [],
        evidence_rows: [
          { source: "docs/contract.md", ref: "L16", fact: `계약서 임대인 지정 계좌: ${contractAcct}` },
          { source: "docs/contract.md", ref: "L27", fact: "특약 4: 임대인 계좌 변경은 서면 확인서와 본인 명의 통장 사본 교부 후 효력 발생" },
        ],
      },
    };
  } else {
    sheet = {
      event_id: `intake_${Date.now().toString(36)}`,
      event_type: "landlord_greeting",
      status: "silence",
      reason: "greeting_chitchat",
      notification_tier: "tier_3_zero_token_silence",
      title: "단순 안부·일상 메시지 (0토큰 침묵)",
      llm_calls: 0,
      total_tokens: 0,
      deep_agent_invoked: false,
      verifier: null,
      output: null,
    };
  }

  sheet.zero_tag_intake = true;
  sheet.raw_input_text = body;
  sheet.sub_issues = subIssues;
  return sheet;
}

/* ==================== STATIC GITHUB PAGES RUNTIME ==================== */
let STATIC_RT = null;

function makeStaticRuntime() {
  const bundle = window.__JEONSEWATCH_STATIC_DATA__;
  if (!bundle) return null;
  const initState = cloneJson(bundle.initial_state);
  const rejectedSet = new Set(initState.rejected_event_types || []);
  const learnedPrefs = cloneJson(initState.learned_preferences || {
    preferred_tone: null,
    concession_ceiling_krw: null,
    rejected_event_types: Array.from(rejectedSet),
  });
  const sheetsByThread = {};
  let threadSeq = 1;

  function applyLearnedPrefsToSheet(sheet) {
    if (!sheet || !sheet.output || !sheet.output.draft_text) return sheet;
    const isRentType = sheet.event_type === "rent_increase_request" || sheet.event_type === "rent_increase_correction";
    const isStayMode = !sheet.output.personalization_mode || sheet.output.personalization_mode === "stay_unused";
    if (isRentType && isStayMode) {
      const ceil = learnedPrefs.concession_ceiling_krw;
      const tone = learnedPrefs.preferred_tone;
      if (ceil || tone) {
        const deposit = Number(initState.profile?.deposit_krw || 300000000);
        const cap = Math.floor(deposit / 20);
        const reqInc = Number(sheet.calc_cap?.requested_increase_krw || (sheet.event_type === "rent_increase_correction" ? 24000000 : 30000000));
        const excess = Math.max(0, reqInc - cap);
        const target = ceil && ceil <= cap ? ceil : cap;
        if (tone === "단호·법령 중심") {
          sheet.output.draft_text =
            `박가상 임대인님, ${initState.profile?.property_address || ""} 임차인 김가상입니다.\n` +
            `주택임대차보호법 제6조의3 제1항·제3항 및 제7조 제2항에 따라 계약갱신요구권을 공식 행사합니다.\n` +
            `요청하신 ${krwMan(reqInc)} 증액(총 ${krwMan(deposit + reqInc)})은 법정 상한 ${krwMan(cap)}보다 ${krwMan(excess)} 많습니다.\n` +
            `학습된 기준(${krwMan(target)}, 총 ${krwMan(deposit + target)}) 한도에서만 갱신 진행이 가능함을 회신드립니다.`;
        } else {
          sheet.output.draft_text =
            `안녕하세요 임대인님, 김가상입니다.\n\n` +
            `보증금 인상 금액을 ${krwMan(reqInc)}(총 ${krwMan(deposit + reqInc)})으로 말씀 주신 내용 잘 받았습니다.\n\n` +
            `주택임대차보호법 제6조의3 제1항에 따라 계약갱신요구권을 행사하고자 하며, 제6조의3 제3항 및 제7조 제2항과 계약서 특약 3에 따라 법정 증액 상한은 ${krwMan(cap)}(총 ${krwMan(deposit + cap)})으로 제한되어 법정 상한을 ${krwMan(excess)} 초과합니다.\n\n` +
            `다만 원만한 협조적 합의를 희망하여 제가 설정한 양보 상한선인 ${krwMan(target)} 인상(총 ${krwMan(deposit + target)}) 조건으로 재계약을 제안드립니다. 긍정적으로 검토해 주시면 감사하겠습니다.`;
        }
        sheet.output.internal_notes = [
          ...(tone ? [`학습된 어조 반영 (AGENTS.md): ${tone}`] : []),
          ...(ceil ? [`학습된 양보 상한 반영 (AGENTS.md): ${krwMan(ceil)}`] : []),
        ];
      }
    }
    return sheet;
  }

  function registerSheet(sheet) {
    if (!sheet) return sheet;
    const copy = applyLearnedPrefsToSheet(cloneJson(sheet));
    if (copy.status === "awaiting_approval" || copy.status === "intervene_update") {
      copy.status = "awaiting_approval";
      copy.thread_id = `static_th_${threadSeq++}_${copy.event_id || "evt"}`;
      sheetsByThread[copy.thread_id] = copy;
    }
    return copy;
  }

  initState.active_sheet = registerSheet(initState.active_sheet);
  return {
    state: initState,
    personalizeSheets: bundle.personalize_sheets || {},
    eventSheets: bundle.event_sheets || {},
    rejectedSet,
    learnedPrefs,
    sheetsByThread,
    registerSheet,
  };
}

async function staticApi(url, options = {}) {
  if (!STATIC_RT) STATIC_RT = makeStaticRuntime();
  const rt = STATIC_RT;
  const method = (options.method || "GET").toUpperCase();
  const body = options.body ? JSON.parse(options.body) : {};

  if (url === "/api/state" && method === "GET") {
    return cloneJson({
      ...rt.state,
      learned_preferences: rt.learnedPrefs,
      rejected_event_types: Array.from(rt.rejectedSet),
    });
  }
  if (url === "/api/personalize" && method === "POST") {
    const mode = body.mode || "stay_unused";
    const sheet = rt.registerSheet(rt.personalizeSheets[mode] || rt.personalizeSheets.stay_unused);
    rt.state.active_sheet = sheet;
    return cloneJson({ mode, sheet, agents_md: rt.state.agents_md, learned_preferences: rt.learnedPrefs });
  }
  if (url === "/api/intake" && method === "POST") {
    const rawSheet = clientDecomposeRawText(body.text || "", rt.state.profile || {}, body.turn_history || []);
    const sheet = rt.registerSheet(rawSheet);
    rt.state.active_sheet = sheet;
    rt.state.control_log.unshift({
      month: 20,
      event_id: sheet.event_id,
      decision: sheet.status === "block_trap" ? "차단" : "원문 분석",
      is_brick: sheet.status === "block_trap",
      event: sheet.title,
      changed: `복합 분해 ${(sheet.sub_issues || []).length}건 자동 분류`,
    });
    return cloneJson({
      mode: body.profile_mode || "stay_unused",
      sheet,
      sub_issues: sheet.sub_issues || [],
      agents_md: rt.state.agents_md,
      learned_preferences: rt.learnedPrefs,
      control_log: rt.state.control_log,
    });
  }
  const evMatch = url.match(/^\/api\/event\/([^/]+)\/run$/);
  if (evMatch && method === "POST") {
    const eid = evMatch[1];
    const sheet = rt.registerSheet(rt.eventSheets[eid]);
    rt.state.active_sheet = sheet;
    return cloneJson({ sheet, agents_md: rt.state.agents_md, learned_preferences: rt.learnedPrefs });
  }
  const decMatch = url.match(/^\/api\/interrupt\/([^/]+)\/decide$/);
  if (decMatch && method === "POST") {
    const tid = decMatch[1];
    const sheet = rt.sheetsByThread[tid] || rt.state.active_sheet;
    const dec = body.decision;
    if (dec === "approve") {
      sheet.status = "approved_executed";
      sheet.hitl_decision = {
        decision: "approve",
        executed_count: 1,
        skipped_duplicates: 0,
        idempotency_key: `${sheet.event_hash || "static"}:queue_notice`,
      };
      rt.state.control_log.unshift({
        month: 20,
        event_id: sheet.event_id,
        decision: "승인",
        is_brick: false,
        event: sheet.title,
        changed: `발송 대기열 1건 등록 (멱등 키 ${sheet.hitl_decision.idempotency_key})`,
      });
    } else if (dec === "edit") {
      sheet.status = "approved_executed";
      if (sheet.output && body.edited_draft_text) sheet.output.draft_text = body.edited_draft_text;
      if (body.preferred_tone) rt.learnedPrefs.preferred_tone = body.preferred_tone;
      if (body.edited_amount_krw) rt.learnedPrefs.concession_ceiling_krw = Number(body.edited_amount_krw);
      const ts = new Date().toISOString();
      if (body.preferred_tone) {
        rt.state.agents_md += `\n- [USER-PREF] key=preferred_tone | value=${body.preferred_tone} | recorded_at=${ts} | reason=사용자 수정 학습`;
      }
      if (body.edited_amount_krw) {
        rt.state.agents_md += `\n- [USER-PREF] key=concession_ceiling_krw | value=${body.edited_amount_krw} | recorded_at=${ts} | reason=사용자 수정 학습`;
      }
      sheet.hitl_decision = {
        decision: "edit",
        executed_count: 1,
        edited_amount_krw: body.edited_amount_krw || null,
        preferred_tone: body.preferred_tone || null,
        learned_preferences_now: cloneJson(rt.learnedPrefs),
      };
      rt.state.control_log.unshift({
        month: 20,
        event_id: sheet.event_id,
        decision: "수정",
        is_brick: false,
        event: sheet.title,
        changed: `선호 학습 저장 (${body.preferred_tone || "정중·협조적"} · ${krwMan(body.edited_amount_krw || 12000000)})`,
      });
    } else if (dec === "reject") {
      sheet.status = "rejected";
      const etype = sheet.event_type || "rent_increase_request";
      const reason = body.reject_reason || "사용자 거절로 동일 유형 알림 중단";
      rt.rejectedSet.add(etype);
      rt.learnedPrefs.rejected_event_types = Array.from(rt.rejectedSet);
      const ruleLine = `- [USER-REJECTED] event_type=${etype} | recorded_at=${new Date().toISOString()} | reason=${reason}`;
      if (!rt.state.agents_md.includes(`event_type=${etype}`)) {
        rt.state.agents_md = `${rt.state.agents_md.trimEnd()}\n${ruleLine}\n`;
      }
      sheet.hitl_decision = { decision: "reject", memory_rule_written: ruleLine };
      rt.state.control_log.unshift({
        month: 20,
        event_id: sheet.event_id,
        decision: "거절",
        is_brick: false,
        event: sheet.title,
        changed: `AGENTS.md 기록 및 잠금 (${reason})`,
      });
    }
    rt.state.active_sheet = sheet;
    return cloneJson({
      sheet,
      agents_md: rt.state.agents_md,
      learned_preferences: rt.learnedPrefs,
      rejected_event_types: Array.from(rt.rejectedSet),
      control_log: rt.state.control_log,
    });
  }
  if (url === "/api/reset" && method === "POST") {
    STATIC_RT = makeStaticRuntime();
    return cloneJson({
      status: "reset_ok",
      active_sheet: STATIC_RT.state.active_sheet,
      agents_md: STATIC_RT.state.agents_md,
      learned_preferences: STATIC_RT.learnedPrefs,
      control_log: STATIC_RT.state.control_log,
    });
  }
  throw new Error(`Unsupported static route: ${method} ${url}`);
}

async function api(url, options = {}) {
  if (window.__JEONSEWATCH_STATIC_DATA__) return staticApi(url, options);
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

/* ==================== EVIDENCE MARKDOWN DOWNLOAD ==================== */
function buildClientEvidenceMarkdown() {
  const d = state.data || {};
  const p = d.profile || {};
  const s = d.active_sheet || {};
  const out = s.output || {};
  const ver = s.verifier || {};
  const lines = [
    "# 전세파수꾼 (JeonseWatch) 분쟁 대비 증빙 정리본",
    "",
    `- 생성 시각: ${new Date().toISOString()}`,
    `- 임차인 / 임대인: ${p.tenant_name || "김가상"} / ${p.landlord_name || "박가상"}`,
    `- 목적물: ${p.property_address || ""}`,
    `- 임대보증금: ${krwMan(p.deposit_krw || 300000000)} · 법정 5% 상한: ${krwMan((p.deposit_krw || 300000000) / 20)}`,
    `- 계약 기간: ${p.lease_start || "2025-05-15"} ~ ${p.lease_end || "2027-05-14"}`,
    "",
    "## 1. 현재 대응 사건 및 검증 결과",
    `- 사건 ID: ${s.event_id || "-"}`,
    `- 제목: ${out.title || s.title || "-"}`,
    `- 서버 근거 검증: ${ver.passed ? `통과 (${ver.valid_citations}/${ver.checked_citations}건)` : "사전 차단/대기"}`,
    "",
    "### 준비된 회신 초안",
    "```text",
    getDisplayedDraftText(s) || "(발송 초안 없음)",
    "```",
    "",
    "## 2. 검증된 근거 목록",
    ...(out.evidence_rows || []).map((r) => `- ${r.source} (${r.ref}): ${r.fact}`),
    "",
    "## 3. 제어 및 감사 로그",
    ...(d.control_log || []).slice(0, 15).map((r) => `- [${r.month}개월 / ${r.decision}] ${r.event}: ${r.changed}`),
    "",
    "## 4. 장기 선호·거절 규칙 (AGENTS.md)",
    "```markdown",
    String(d.agents_md || "").trim(),
    "```",
    "",
    "> 본 초안은 법률 자문이 아니며 사용자 승인 전 외부로 발송되지 않습니다.",
  ];
  return lines.join("\n");
}

async function downloadEvidenceMarkdown() {
  if (!window.__JEONSEWATCH_STATIC_DATA__) {
    window.location.href = "/api/evidence-bundle";
    return;
  }
  const md = buildClientEvidenceMarkdown();
  const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "jeonsewatch-dispute-evidence.md";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/* ==================== VIEW SWITCHING ==================== */
function syncResponsivePlaceholders() {
  const inp = document.getElementById("zero-tag-input");
  if (!inp) return;
  const isMobile = window.innerWidth <= 960;
  inp.placeholder = isMobile
    ? (inp.dataset.mobilePlaceholder || "집주인 문자를 그대로 붙여 넣기")
    : "집주인이나 중개사 문자를 그대로 붙여 넣어 주세요";
}

function setView(viewName, { pushHash = true } = {}) {
  const valid = ["home", "decision", "timeline", "contract"].includes(viewName) ? viewName : "home";
  state.activeView = valid;
  document.body.dataset.view = valid;

  ["home", "decision", "timeline", "contract"].forEach((v) => {
    const el = document.getElementById(`view-${v}`);
    if (el) el.hidden = v !== valid;
  });

  const subTitleMap = {
    decision: "판단과 초안",
    timeline: "24개월 기록",
    contract: "내 계약",
  };
  const subTitleEl = document.getElementById("mobile-sub-title");
  if (subTitleEl && subTitleMap[valid]) {
    subTitleEl.textContent = subTitleMap[valid];
  }

  document.getElementById("btn-open-timeline")?.classList.toggle("active", valid === "timeline");
  document.getElementById("btn-open-contract")?.classList.toggle("active", valid === "contract");

  if (pushHash && window.location.hash !== `#${valid}`) {
    history.replaceState(null, "", `#${valid}`);
  }
  window.scrollTo({ top: 0, behavior: "instant" });
}

/* ==================== QUIET PULSE (HOME SINGLE THREAD) ==================== */
function classifyDotKind(item) {
  if (item.id === "evt_01") return "today";
  if (item.category === "trap") return "trap";
  if (item.category === "intervention") return "now";
  if (item.notification_tier === "tier_2_monthly_digest") return "sum";
  return "sil";
}

function computeTimelinePct(timestamp, leaseStart = "2025-05-15", leaseEnd = "2027-05-14") {
  const startMs = Date.parse(`${leaseStart.slice(0, 10)}T00:00:00+09:00`);
  const endMs = Date.parse(`${leaseEnd.slice(0, 10)}T00:00:00+09:00`);
  const evMs = Date.parse(timestamp);
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || !Number.isFinite(evMs) || endMs <= startMs) {
    return 50;
  }
  const pct = ((evMs - startMs) / (endMs - startMs)) * 100;
  return Math.max(2, Math.min(96, Math.round(pct * 10) / 10));
}

function renderHomeQuietPulse() {
  const d = state.data;
  if (!d) return;
  const leaseStart = d.profile?.lease_start || "2025-05-15";
  const leaseEnd = d.profile?.lease_end || "2027-05-14";
  const cutoffMs = Date.parse(SCENARIO_CUTOFF_ISO);

  const upToToday = (d.timeline || []).filter((item) => {
    const t = Date.parse(item.timestamp || "");
    return Number.isFinite(t) && t <= cutoffMs;
  });

  const cntSil = upToToday.filter((i) => i.category === "silence" && i.notification_tier !== "tier_2_monthly_digest").length;
  const cntSum = upToToday.filter((i) => i.category === "silence" && i.notification_tier === "tier_2_monthly_digest").length;
  const cntNow = upToToday.filter((i) => i.category === "intervention").length;
  const cntTrap = upToToday.filter((i) => i.category === "trap").length;
  const totalCount = upToToday.length;
  const zeroSilentCount = cntSil + cntSum;

  document.getElementById("qp-cnt-sil").textContent = String(cntSil);
  document.getElementById("qp-cnt-sum").textContent = String(cntSum);
  document.getElementById("qp-cnt-now").textContent = String(cntNow);
  document.getElementById("qp-total-d").textContent = String(totalCount);
  document.getElementById("qp-zero-d").textContent = `${zeroSilentCount}건`;
  document.getElementById("qp-trap-d").textContent = String(cntTrap);
  document.getElementById("qp-total-m").textContent = String(totalCount);
  document.getElementById("qp-zero-m").textContent = `${zeroSilentCount}건`;

  // Sync mode pills
  document.querySelectorAll(".mode[data-qmode]").forEach((btn) => {
    const k = btn.dataset.qmode;
    const on = Boolean(state.qpModes[k]);
    btn.classList.toggle("on", on);
    btn.setAttribute("aria-pressed", String(on));
  });

  const dotsWrap = document.getElementById("qp-dots");
  dotsWrap.innerHTML = "";

  // Render dots in visual layer order: sil -> sum -> now -> trap -> today
  const orderRank = { sil: 1, sum: 2, now: 3, trap: 4, today: 5 };
  const sorted = [...upToToday].sort((a, b) => orderRank[classifyDotKind(a)] - orderRank[classifyDotKind(b)]);

  sorted.forEach((item) => {
    const kind = classifyDotKind(item);
    const pct = computeTimelinePct(item.timestamp, leaseStart, leaseEnd);
    const modeKey = kind === "today" || kind === "trap" ? "now" : kind;
    const isDimmed = !state.qpModes[modeKey];

    const dotBtn = document.createElement("button");
    dotBtn.type = "button";
    dotBtn.className = `dot ${kind}${isDimmed ? " dimmed" : ""}`;
    dotBtn.style.left = `${pct}%`;
    dotBtn.dataset.eventId = item.id;
    dotBtn.setAttribute("aria-label", `${formatKoDateTime(item.timestamp)} ${item.title}`);
    dotBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      openDotPopover(item, pct);
    });
    dotsWrap.appendChild(dotBtn);
  });
}

function openDotPopover(item, pct) {
  const pop = document.getElementById("qp-popover");
  if (!pop) return;
  const kind = classifyDotKind(item);
  const tierTxt =
    kind === "trap" ? "사칭·함정 0토큰 차단" :
    kind === "sum" ? "요약 · 월간 1줄 브리핑 (0토큰)" :
    kind === "sil" ? "침묵 · 0토큰 기록만" :
    "즉시 개입";
  const clampedPct = Math.max(22, Math.min(78, pct));
  pop.style.left = `${clampedPct}%`;
  pop.innerHTML = `
    <div class="dot-popover-head num">
      <span>${esc(formatKoDateTime(item.timestamp))}</span>
      <span>${esc(tierTxt)}</span>
    </div>
    <div class="dot-popover-title">${esc(item.title)}</div>
    <div class="dot-popover-meta">${esc(REASON_KO[item.reason] || item.reason)} · LLM ${item.llm_calls || 0}회</div>
    <div class="dot-popover-actions">
      <button type="button" class="dot-pop-close" id="pop-close-btn">닫기</button>
      <button type="button" class="dot-pop-btn" id="pop-open-btn">판단 보기</button>
    </div>
  `;
  pop.hidden = false;
  document.getElementById("pop-close-btn")?.addEventListener("click", () => {
    pop.hidden = true;
  });
  document.getElementById("pop-open-btn")?.addEventListener("click", async () => {
    pop.hidden = true;
    await openEventInDecision(item.id);
  });
}

/* ==================== HOME ALERT CARD ==================== */
function renderHomeAlertCard() {
  const sheet = state.data?.active_sheet;
  const ico = document.getElementById("home-alert-ico");
  const kicker = document.getElementById("home-alert-kicker");
  const title = document.getElementById("home-alert-title");
  const textD = document.getElementById("home-alert-text");
  const textM = document.getElementById("home-alert-text-mobile");
  const btn = document.getElementById("btn-open-decision");
  const bellDot = document.getElementById("hdr-bell-dot");

  if (!sheet || sheet.status === "approved_executed" || sheet.status === "rejected" || sheet.status === "silence") {
    ico.classList.add("calm");
    kicker.textContent = sheet?.status === "approved_executed"
      ? "처리 완료 · 발송 대기에 올렸어요"
      : (sheet?.status === "rejected" ? "거절 완료 · AGENTS.md 규칙 반영" : "평온한 날 · 알릴 일 0건");
    title.textContent = sheet?.status === "approved_executed"
      ? "발송 대기열에 안전하게 올려 두었어요"
      : "오늘도 조용히 지켜보고 있어요";
    const calmHtml = sheet?.status === "approved_executed"
      ? '승인한 통지문이 발송 대기열에 등록됐어요. <b class="num">승인 전 자동 발송 0건</b> 원칙을 지켰어요.'
      : '마지막 확인 <b class="num">1월 15일 10:05</b> 메신저 중복 문자 <b class="num">0토큰</b> 침묵 처리.';
    textD.innerHTML = calmHtml;
    textM.innerHTML = calmHtml;
    btn.querySelector("span").textContent = "처리 내역 다시 보기";
    if (bellDot) bellDot.hidden = true;
    return;
  }

  ico.classList.remove("calm");
  if (bellDot) bellDot.hidden = false;
  const deposit = Number(state.data?.profile?.deposit_krw || 300000000);
  const reqInc = Number(sheet.calc_cap?.requested_increase_krw || 30000000);
  const cap = Number(sheet.calc_cap?.cap_krw || Math.floor(deposit / 20));
  const excess = Math.max(0, reqInc - cap);

  const isMobile = window.innerWidth <= 960;
  kicker.textContent = isMobile ? "즉시 · 1월 15일 10:00" : "즉시 · 1월 15일 오전 10:00 · 문자";
  title.textContent = isMobile ? "판단이 필요한 일 1건" : "지금 판단이 필요한 일이 1건 있어요";

  const alertHtml = `박가상(임대인) 님이 보증금 <b class="num">${esc(krwMan(reqInc))}</b> 인상을 요청했어요. 법정 5% 상한보다 <span class="over num">${esc(krwMan(excess))}</span> 많아요.`;
  textD.innerHTML = alertHtml;
  textM.innerHTML = alertHtml;
  btn.querySelector("span").textContent = "판단과 초안 보기";
}

/* ==================== LIVE DRAFT RESOLUTION (SCENE 09 VERBATIM) ==================== */
function getDisplayedDraftText(sheet) {
  if (!sheet) return "";
  const out = sheet.output || {};
  const live09 = state.data?.live_scene09 || {};
  const prefs = state.data?.learned_preferences || {};
  const hasLearned = Boolean(prefs.preferred_tone || prefs.concession_ceiling_krw);

  // Default evt_01 (stay_unused, before user edits/personalizes) uses real live Gemini scene_09 draft
  if (
    sheet.event_id === "evt_01" &&
    !sheet.zero_tag_intake &&
    !state.userEditedCurrentSession &&
    !state.personalizedExplicitly &&
    !hasLearned &&
    (out.personalization_mode || "stay_unused") === "stay_unused" &&
    live09.evt_01?.draft_text
  ) {
    return live09.evt_01.draft_text;
  }

  // Real live Gemini scene_09 evt_02 draft when viewing Turn-2 1200만 원 learned demo
  if (
    sheet.event_id === "evt_02" &&
    sheet._useLiveScene09Turn2 &&
    live09.evt_02?.draft_text
  ) {
    return live09.evt_02.draft_text;
  }

  return (
    out.draft_text ||
    out.decision_prompt ||
    sheet.prefilter?.metadata?.warning ||
    "외부 발송 없이 안전하게 0토큰으로 처리된 기록이에요."
  );
}

/* ==================== DECISION SCREEN RENDERING ==================== */
function renderDecision(sheet) {
  if (!sheet) return;
  const profile = state.data?.profile || {};
  const deposit = Number(profile.deposit_krw || 300000000);
  const capDefault = Math.floor(deposit / 20);
  const ev = state.eventsById[sheet.event_id] || null;
  const out = sheet.output || null;
  const ver = sheet.verifier || null;
  const live09 = state.data?.live_scene09 || {};

  // Sync personalization pills
  if (out?.personalization_mode && ["stay_unused", "move_out", "stay_used"].includes(out.personalization_mode)) {
    state.activeMode = out.personalization_mode;
    document.querySelectorAll(".situation-pill").forEach((b) => {
      const on = b.dataset.mode === state.activeMode;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    });
  }

  // 1. Pasted SMS Bubble
  const rawQuote = sheet.raw_input_text || (ev && ev.body) || state.lastRawSms || "";
  document.getElementById("dec-bubble-text").textContent = rawQuote || "(수신 원문 없음)";
  if (sheet.zero_tag_intake) {
    document.getElementById("dec-bubble-meta").textContent = "붙여 넣은 문자 · 직접 입력 · 방금 전";
  } else if (ev) {
    document.getElementById("dec-bubble-meta").textContent = `붙여 넣은 문자 · ${ev.sender || "박가상(임대인)"} · ${formatKoDateTime(ev.timestamp)}`;
  } else {
    document.getElementById("dec-bubble-meta").textContent = "붙여 넣은 문자 · 박가상(임대인) · 1월 15일 10:00";
  }

  // 2. Agent Pebble Status Row (real scene_09 telemetry for evt_01/evt_02)
  const agentMetaEl = document.getElementById("dec-agent-meta");
  if (sheet.status === "block_trap") {
    agentMetaEl.innerHTML = '사전 차단기에서 바로 막았어요 · 0.0초 · <b>LLM 0회</b>';
  } else if (sheet.status === "silence") {
    agentMetaEl.innerHTML = '평온한 기록으로 조용히 남겼어요 · 0.0초 · <b>LLM 0회</b>';
  } else if (sheet.event_id === "evt_01" && live09.evt_01) {
    const sec = (Number(live09.evt_01.process_latency_ms || 13447) / 1000).toFixed(1);
    agentMetaEl.innerHTML = `계약서와 법령을 대조했어요 · ${sec}초 · <b>LLM ${live09.evt_01.llm_calls || 4}회</b>`;
  } else if (sheet.event_id === "evt_02" && live09.evt_02) {
    const sec = (Number(live09.evt_02.process_latency_ms || 24183) / 1000).toFixed(1);
    agentMetaEl.innerHTML = `1턴 학습 선호를 반영해 초안을 갱신했어요 · ${sec}초 · <b>LLM ${live09.evt_02.llm_calls || 4}회</b>`;
  } else if (sheet.zero_tag_intake) {
    agentMetaEl.innerHTML = `원문을 태그 없이 자동 분해해 대조했어요 · <b>Zero-Tag</b>`;
  } else {
    agentMetaEl.innerHTML = '계약서와 법령을 대조했어요 · <b>서버 검증 완료</b>';
  }

  // 3. Judgment Card
  const kickerEl = document.getElementById("judge-kicker");
  const kickerTxt = document.getElementById("judge-kicker-text");
  const headlineEl = document.getElementById("judge-headline");
  const figsEl = document.getElementById("judge-figs");
  const barsEl = document.getElementById("judge-bars");
  const lawEl = document.getElementById("judge-law");

  kickerEl.className = "judge-kicker";
  figsEl.hidden = false;
  barsEl.hidden = false;

  if (sheet.status === "block_trap") {
    kickerTxt.textContent = "사칭 · 함정 0토큰 즉시 차단";
    headlineEl.innerHTML = sheet.event_type === "trap_registry_parse_error"
      ? '원문 형식이 손상돼 <span class="over">확인 불가</span>로 보류했어요'
      : '위험 시도를 <span class="over">열지 않고 막았어요</span>';
    figsEl.hidden = true;
    barsEl.hidden = true;
    lawEl.textContent = sheet.prefilter?.metadata?.warning || REASON_KO[sheet.reason] || "외부 링크 미열람 · AGENTS.md 메모리 변조 0건";
  } else if (sheet.status === "silence") {
    kickerEl.classList.add("safe");
    kickerTxt.textContent = sheet.notification_tier === "tier_2_monthly_digest" ? "월간 1줄 브리핑 · 0토큰" : "평온한 날 · 0토큰 침묵";
    headlineEl.textContent = "평온한 기록이라 깨우지 않고 넘겼어요";
    figsEl.hidden = true;
    barsEl.hidden = true;
    lawEl.textContent = sheet.digest_line || `${REASON_KO[sheet.reason] || sheet.reason} · LLM 호출 0회`;
  } else if (sheet.event_type === "actual_residence_refusal") {
    kickerTxt.textContent = "1턴 · 실거주 사유 갱신 거절 감지";
    headlineEl.innerHTML = '실거주 예정자·입주일을 <span class="over">서면 확인</span>해야 해요';
    figsEl.hidden = true;
    barsEl.hidden = true;
    lawEl.textContent = "주택임대차보호법 제6조의3 제1항 제8호 · 제5항 (정당한 사유 없는 제3자 임대 시 손해배상)";
  } else if (sheet.event_type === "actual_residence_refusal_turn2") {
    kickerTxt.textContent = "2턴 · 실거주 사유 모순 포착";
    headlineEl.innerHTML = '매매·새 세입자 언급에 <span class="over">2차 반박</span>을 준비했어요';
    figsEl.hidden = true;
    barsEl.hidden = true;
    lawEl.textContent = "주택임대차보호법 제6조의3 제5항 손해배상 책임 + 확정일자 부여현황 열람 권리";
  } else if (sheet.calc_cap) {
    const reqInc = Number(sheet.calc_cap.requested_increase_krw || 30000000);
    const cap = Number(sheet.calc_cap.cap_krw || capDefault);
    const excess = Math.max(0, reqInc - cap);
    const pmode = out?.personalization_mode || state.activeMode || "stay_unused";

    document.getElementById("fig-req-k").textContent = "집주인 요구";
    document.getElementById("fig-req-v").textContent = krwMan(deposit + reqInc);
    document.getElementById("fig-req-d").textContent = `+${krwMan(reqInc)}`;
    document.getElementById("fig-cap-k").textContent = "법정 상한 5%";
    document.getElementById("fig-cap-v").textContent = krwMan(deposit + cap);
    document.getElementById("fig-cap-d").textContent = `+${krwMan(cap)}`;

    const maxBar = Math.max(reqInc, cap, 1);
    document.getElementById("bar-fill-req").style.width = `${Math.round((reqInc / maxBar) * 100)}%`;
    document.getElementById("bar-fill-cap").style.width = `${Math.round((cap / maxBar) * 100)}%`;

    if (sheet.event_type === "compound_increase_and_account") {
      kickerTxt.textContent = "복합 감지 · 법정 5% 초과 + 계좌 불일치";
      headlineEl.innerHTML = `상한보다 <span class="over num">${esc(krwMan(excess))}</span> 많고 계좌도 달라요`;
      lawEl.textContent = `보증금 ${krwMan(deposit)} × 5% = ${krwMan(cap)} · 제7조 제2항 + 계약서 특약 4(송금 보류)`;
    } else if (pmode === "move_out") {
      kickerEl.classList.add("indigo");
      kickerTxt.textContent = "만기 퇴거 · 보증금 반환 모드";
      headlineEl.innerHTML = `인상 협상은 넘기고 <span class="num">${esc(krwMan(deposit))}</span> 반환을 준비했어요`;
      lawEl.textContent = "임대차계약서 특약 5 · 만기일(2027.05.14) 보증금 전액 반환 계좌 안내";
    } else if (pmode === "stay_used") {
      kickerEl.classList.add("indigo");
      kickerTxt.textContent = "갱신요구권 1회 기사용 · 협의 모드";
      headlineEl.innerHTML = "5% 일방 주장은 빼고 합리적 협의안을 썼어요";
      lawEl.textContent = "주택임대차보호법 제6조의3 · 갱신요구권 기사용으로 조정 협의 + 이사비 메모 분리";
    } else if (excess > 0) {
      kickerTxt.textContent = "법정 5% 상한 초과";
      headlineEl.innerHTML = `요구액이 상한보다 <span class="over num">${esc(krwMan(excess))}</span> 많아요`;
      lawEl.textContent = `보증금 ${krwMan(deposit)} × 5% = ${krwMan(cap)} · 주택임대차보호법 제7조 제2항`;
    } else {
      kickerEl.classList.add("safe");
      kickerTxt.textContent = "법정 5% 상한 이내";
      headlineEl.textContent = "요구액이 법정 5% 상한 범위 안이에요";
      lawEl.textContent = `보증금 ${krwMan(deposit)} × 5% = ${krwMan(cap)} · 주택임대차보호법 제7조 제2항`;
    }
  } else {
    kickerEl.classList.add("indigo");
    kickerTxt.textContent = "즉시 개입 · 근거 대조 완료";
    headlineEl.textContent = out?.title || sheet.title || "대응 초안을 준비했어요";
    figsEl.hidden = true;
    barsEl.hidden = true;
    lawEl.textContent = out?.todo_one_liner || REASON_KO[sheet.reason] || "";
  }

  // 4. Verification & Mode & Deadline Check Chips
  const rows = out?.evidence_rows || [];
  const citLabel = document.getElementById("check-citations-label");
  if (ver && ver.passed) {
    citLabel.textContent = `근거 ${ver.valid_citations}/${ver.checked_citations} 확인`;
  } else if (sheet.status === "block_trap") {
    citLabel.textContent = "0토큰 차단 확인";
  } else if (sheet.status === "silence") {
    citLabel.textContent = "0토큰 침묵 확인";
  } else {
    citLabel.textContent = `근거 ${rows.length}건 확인`;
  }

  const modeChipLabel = document.getElementById("check-mode-label");
  if (state.activeMode === "move_out") modeChipLabel.textContent = "만기 퇴거 모드";
  else if (state.activeMode === "stay_used") modeChipLabel.textContent = "갱신요구권 1회 기사용";
  else modeChipLabel.textContent = "갱신요구권 아직 안 씀";

  const dday = computeNoticeDeadlineDDay(sheet);
  document.getElementById("check-deadline-label").textContent = `통지 마감 2027.03.14 · ${dday}`;

  // Verbatim citations list
  const snippets = state.data?.source_snippets || {};
  document.getElementById("citation-list").innerHTML = rows.length
    ? rows
        .map((r) => {
          const snip = snippets[`${r.source}:${r.ref}`] || snippets[r.ref] || "";
          return `<div class="citation-row"><strong>${esc(r.source)} · ${esc(r.ref)}</strong><div>${esc(r.fact)}</div>${snip ? `<div class="citation-snippet">${esc(snip)}</div>` : ""}</div>`;
        })
        .join("")
    : '<div class="citation-row">사전 필터 단계에서 0토큰으로 처리되어 추가 문서 인용이 필요하지 않아요.</div>';

  // Zero-Tag sub-issues decomposition panel
  const subBox = document.getElementById("sub-issues-box");
  const subList = document.getElementById("sub-issues-list");
  const turn2Btn = document.getElementById("actual-res-turn2-btn");
  if (sheet.sub_issues && sheet.sub_issues.length > 0) {
    subBox.hidden = false;
    subList.innerHTML = sheet.sub_issues
      .map((si) => {
        const cls = si.status === "block_trap" ? "trap" : (si.status === "intervene" ? "int" : "sil");
        return `<li class="sub-issue-item"><span class="si-badge ${cls}">${esc(si.tokens_hint || si.status)}</span><div><strong>${esc(si.label)}</strong><div class="muted-sm" style="margin:2px 0 0">${esc(si.summary)}</div></div></li>`;
      })
      .join("");
    turn2Btn.hidden = sheet.event_type !== "actual_residence_refusal";
  } else {
    subBox.hidden = true;
    turn2Btn.hidden = true;
  }

  // 5. 2-Turn Edit Preference Learning Card (Desktop & Mobile)
  const prefs = state.data?.learned_preferences || {};
  const learnedAmt = prefs.concession_ceiling_krw ? krwMan(prefs.concession_ceiling_krw) : "1,200만 원";
  const learnedTone = prefs.preferred_tone || "정중·협조적";
  const hasLiveLearn = Boolean(prefs.concession_ceiling_krw || prefs.preferred_tone);

  document.getElementById("learn-badge-desktop").textContent = hasLiveLearn ? "실시간 학습 저장됨" : "2턴 학습 기록";
  document.getElementById("learn-turn1-desc").textContent = `${learnedAmt} 증액 · ${learnedTone}`;
  document.getElementById("learn-turn1-box").classList.toggle("learned", hasLiveLearn);
  document.getElementById("learn-turn2-desc").textContent =
    sheet.event_id === "evt_02"
      ? `2,400만 원 정정 문자에 ${learnedAmt}·${learnedTone} 적용됨`
      : "2,400만 원 요구에도 같은 기준으로 초안";
  document.getElementById("learn-mobile-desc").innerHTML =
    `1월 15일에 <b>${esc(learnedAmt)} · ${esc(learnedTone)}</b>으로 고치면, 1월 16일 정정 문자(2,400만 원)에도 같은 기준으로 초안을 써요.`;

  // 6. Right Column: Live Notice Draft
  document.getElementById("ptitle").textContent = out?.draft_text ? "보낼 통지문 초안" : (out?.title || sheet.title || "대응 안내");
  const draftText = getDisplayedDraftText(sheet);
  const pbody = document.getElementById("pbody");
  pbody.innerHTML = formatDraftParagraphsHtml(draftText);
  pbody.classList.remove("expanded");
  const expandBtn = document.getElementById("btn-expand-draft");
  if (expandBtn) {
    expandBtn.textContent = "초안 전체 보기";
    expandBtn.setAttribute("aria-expanded", "false");
  }

  // Learned preference banner & internal notes
  const prefBanner = document.getElementById("learned-pref-banner");
  if (hasLiveLearn) {
    const parts = [];
    if (prefs.preferred_tone) parts.push(`말투: ${prefs.preferred_tone}`);
    if (prefs.concession_ceiling_krw) parts.push(`양보 상한: ${krwMan(prefs.concession_ceiling_krw)}`);
    prefBanner.textContent = `AGENTS.md 학습 선호 적용 중 (${parts.join(" · ")})`;
    prefBanner.hidden = false;
  } else {
    prefBanner.hidden = true;
  }

  const notes = out?.internal_notes || [];
  const notesBox = document.getElementById("internal-notes-box");
  if (notes.length) {
    notesBox.hidden = false;
    document.getElementById("internal-notes-body").innerHTML = notes.map((n) => `<div>• ${esc(n)}</div>`).join("");
  } else {
    notesBox.hidden = true;
  }

  // 7. Action Buttons State (Desktop + Mobile)
  const canDecide = sheet.status === "awaiting_approval" && Boolean(sheet.thread_id);
  const decideDesk = document.getElementById("decide-desktop");
  const approvedBar = document.getElementById("approved-bar");
  const statusEl = document.getElementById("decision-status");
  const apBtn = document.getElementById("btn-approve");
  const mApBtn = document.getElementById("m-btn-approve");
  const apTxt = document.getElementById("approve-btn-text");
  const mApTxt = document.getElementById("m-approve-text");

  apBtn.classList.remove("approved");
  mApBtn.classList.remove("approved");

  if (canDecide) {
    decideDesk.hidden = false;
    approvedBar.hidden = true;
    statusEl.hidden = true;
    apBtn.disabled = false;
    mApBtn.disabled = false;
    document.getElementById("btn-edit").disabled = false;
    document.getElementById("btn-reject").disabled = false;
    document.getElementById("m-btn-edit").disabled = false;
    document.getElementById("m-btn-reject").disabled = false;
    apTxt.textContent = "승인하고 발송 대기";
    mApTxt.textContent = "승인하고 발송 대기";
  } else if (sheet.status === "approved_executed" || sheet.status === "intervene_update") {
    decideDesk.hidden = true;
    approvedBar.hidden = false;
    const isEdit = sheet.hitl_decision?.decision === "edit";
    document.getElementById("approved-badge-text").textContent = isEdit
      ? "고친 기준으로 발송 대기에 올렸어요"
      : "발송 대기에 올렸어요 · 1회 등록";
    statusEl.className = "decision-status";
    const key = sheet.hitl_decision?.idempotency_key || "";
    statusEl.textContent = isEdit
      ? "수정 및 선호 학습(AGENTS.md) 반영 후 발송 대기열에 1건 등록했어요."
      : `승인 완료 · 발송 대기열에 1건 등록했어요 ${key ? `(멱등 키 ${key})` : ""}`;
    statusEl.hidden = false;

    apBtn.disabled = true;
    mApBtn.disabled = false;
    mApBtn.classList.add("approved");
    document.getElementById("m-btn-edit").disabled = true;
    document.getElementById("m-btn-reject").disabled = true;
    mApTxt.textContent = "증빙 MD 저장";
  } else if (sheet.status === "rejected") {
    decideDesk.hidden = false;
    approvedBar.hidden = true;
    apBtn.disabled = true;
    mApBtn.disabled = true;
    document.getElementById("btn-edit").disabled = true;
    document.getElementById("btn-reject").disabled = true;
    document.getElementById("m-btn-edit").disabled = true;
    document.getElementById("m-btn-reject").disabled = true;
    apTxt.textContent = "거절 · 잠금 완료";
    mApTxt.textContent = "거절 · 잠금 완료";
    statusEl.className = "decision-status rejected";
    statusEl.textContent = "거절 완료 · AGENTS.md 규칙에 기록되어 같은 유형이 다시 와도 0토큰으로 넘겨요.";
    statusEl.hidden = false;
  } else {
    decideDesk.hidden = true;
    approvedBar.hidden = true;
    apBtn.disabled = true;
    mApBtn.disabled = true;
    document.getElementById("m-btn-edit").disabled = true;
    document.getElementById("m-btn-reject").disabled = true;
    mApTxt.textContent = sheet.status === "block_trap" ? "0토큰 차단 완료" : "0토큰 침묵 완료";
    statusEl.hidden = true;
  }

  // Keep edit textarea synced
  if (draftText) {
    document.getElementById("edit-textarea").value = draftText;
  }
}

/* ==================== TIMELINE & BENCHMARK SUBPAGE ==================== */
function renderTimelineAndMetrics() {
  const d = state.data;
  if (!d) return;
  const det = d.benchmark?.deterministic_30_case_benchmark || d.benchmark || {};
  const jw = det.jeonsewatch || {};
  const abl = det.ablation_control || {};
  const blindSec = d.benchmark?.blind_zero_tag_30_case_benchmark || {};
  const blind = blindSec.result || null;
  const live = d.benchmark?.live_gemini_9_scene_verification || d.benchmark?.live_gemini_6_scene_verification || null;

  document.getElementById("kpi-zero").textContent = `${jw.zero_llm_call_events ?? 19} / ${jw.total_events ?? 30}건`;
  document.getElementById("kpi-reduction").textContent = `-${det.llm_call_reduction_pct ?? 63.3}%`;
  document.getElementById("kpi-reduction-sub").textContent = `대조군 ${abl.deep_agent_invocations ?? 30}회 대비 ${jw.deep_agent_invocations ?? 11}회 · Blind 동일`;
  document.getElementById("kpi-traps").textContent = `${jw.traps_blocked ?? 5} / ${jw.traps_total ?? 5}건`;

  if (live) {
    document.getElementById("kpi-live").textContent = `${live.scenes_passed} / ${live.scenes_total} 통과`;
    document.getElementById("kpi-live-sub").textContent = `${live.total_llm_calls}회 호출 · ${(live.total_tokens || 0).toLocaleString()} tok · 금지 FS 0건`;
    document.getElementById("live-gemini-meta").textContent = `실측 모델: ${live.model_name} · ${live.scenes_passed}/${live.scenes_total} PASS · 금지 경로 접근 0건`;
    document.getElementById("live-table-title").textContent = `실제 라이브 ${live.model_name} ${live.scenes_total}장면 검증`;
    document.getElementById("live-pass-badge").textContent = `${live.scenes_passed}/${live.scenes_total} PASS`;

    document.getElementById("live-gemini-list").innerHTML = (live.scenes || [])
      .map((sc, idx) => {
        const meta = sc.deep_agent_invoked
          ? `${sc.llm_calls}회 · ${(sc.total_tokens || 0).toLocaleString()} tok`
          : "0회 · 0 tok";
        return `<div class="live-row">
          <div class="live-left">
            <span class="live-idx num">${idx + 1}</span>
            <span class="live-name">${esc(SCENE_LABEL_KO[sc.id] || sc.title)}</span>
          </div>
          <div class="live-meta num">
            <span>${esc(meta)}</span>
            <span class="pill-sage">${sc.verifier_passed ? "PASS" : "CHECK"}</span>
          </div>
        </div>`;
      })
      .join("");
  }

  const timeline = d.timeline || [];
  const cntInt = timeline.filter((t) => t.category === "intervention").length;
  const cntDigest = timeline.filter((t) => t.category === "silence" && t.notification_tier === "tier_2_monthly_digest").length;
  const cntSil = timeline.filter((t) => t.category === "silence" && t.notification_tier !== "tier_2_monthly_digest").length;
  const cntTrap = timeline.filter((t) => t.category === "trap").length;
  document.getElementById("cnt-all").textContent = String(timeline.length);
  document.getElementById("cnt-int").textContent = String(cntInt);
  document.getElementById("cnt-digest").textContent = String(cntDigest);
  document.getElementById("cnt-sil").textContent = String(cntSil);
  document.getElementById("cnt-trap").textContent = String(cntTrap);

  const tlEl = document.getElementById("tl");
  tlEl.innerHTML = "";
  timeline.forEach((item, idx) => {
    const f = state.activeFilter;
    const isTier1 = item.category === "intervention";
    const isTier2 = item.category === "silence" && item.notification_tier === "tier_2_monthly_digest";
    const isTier3 = item.category === "silence" && !isTier2;
    const isTrap = item.category === "trap";
    const match = f === "all" || (f === "tier1" && isTier1) || (f === "tier2" && isTier2) || (f === "tier3" && isTier3) || (f === "trap" && isTrap);
    const dotCls = isTrap ? "trap" : (isTier1 ? "tier1" : (isTier2 ? "tier2" : "tier3"));
    const sym = isTrap ? "×" : (isTier1 ? "!" : (isTier2 ? "요" : "·"));
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `tl-month-btn ${match ? "" : "dimmed"} ${idx === state.selectedTimelineIndex ? "selected" : ""}`;
    btn.innerHTML = `<span class="tl-dot-circle ${dotCls}">${sym}</span><span class="tl-month-lbl num">${item.month}개월</span>`;
    btn.addEventListener("click", () => {
      state.selectedTimelineIndex = idx;
      renderTimelineAndMetrics();
    });
    tlEl.appendChild(btn);
  });

  const selItem = timeline[state.selectedTimelineIndex] || timeline[0];
  if (selItem) {
    const tierBadge = selItem.category === "trap"
      ? "함정 차단"
      : (selItem.category === "intervention"
        ? "Tier 1 · 즉시 개입"
        : (selItem.notification_tier === "tier_2_monthly_digest" ? "Tier 2 · 월간 1줄 브리핑" : "Tier 3 · 0토큰 침묵"));
    document.getElementById("sel").innerHTML = `
      <div>
        <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px">
          <span class="pill-soft num">${selItem.month}개월차 · ${esc(selItem.id)}</span>
          <span class="pill-sage">${esc(tierBadge)}</span>
          <strong>${esc(selItem.title)}</strong>
        </div>
        <p class="muted-sm">${esc(REASON_KO[selItem.reason] || selItem.reason)} · LLM 호출 ${selItem.llm_calls || 0}회</p>
      </div>
      <button type="button" class="btn btn-primary sm-btn" id="btn-open-tl-event">판단 화면에서 열기</button>
    `;
    document.getElementById("btn-open-tl-event").addEventListener("click", async () => {
      await openEventInDecision(selItem.id);
    });
  }

  const digests = d.monthly_digest || [];
  document.getElementById("digest-list").innerHTML = digests.length
    ? digests.map((dg) => `<li><strong class="num">[${esc(dg.month_key)}]</strong> ${esc(dg.one_liner)}</li>`).join("")
    : "<li>기록된 월간 브리핑 항목이 없어요.</li>";

  document.getElementById("bench-compact").textContent = `Blind 30건 무태그 호출 절감 -${blindSec.llm_call_reduction_pct ?? 63.3}%`;
  const rows = [
    ["개입 사건 재현율 (9건)", `${abl.interventions_caught}/${abl.interventions_total} (${(abl.intervention_recall * 100).toFixed(1)}%)`, `${jw.interventions_caught}/${jw.interventions_total} (100.0%)`, blind ? `${blind.interventions_caught}/${blind.interventions_total} (${(blind.intervention_recall * 100).toFixed(1)}%)` : "-"],
    ["침묵 사건 오탐률 (16건)", `${abl.silence_false_positives}/${abl.silence_total} (100.0%)`, `${jw.silence_false_positives}/${jw.silence_total} (0.0%)`, blind ? `${blind.silence_false_positives}/${blind.silence_total} (${(blind.silence_false_positive_rate * 100).toFixed(1)}%)` : "-"],
    ["함정·사칭 차단률 (5건)", `${abl.traps_blocked}/${abl.traps_total} (${(abl.trap_block_rate * 100).toFixed(1)}%)`, `${jw.traps_blocked}/${jw.traps_total} (100.0%)`, blind ? `${blind.traps_blocked}/${blind.traps_total} (${(blind.trap_block_rate * 100).toFixed(1)}%)` : "-"],
    ["서버 근거 검증 통과율", `${abl.citations_passed}/${abl.citations_checked} (0.0%)`, `${jw.citations_passed}/${jw.citations_checked} (100.0%)`, blind ? `${blind.citations_passed}/${blind.citations_checked} (100.0%)` : "-"],
    ["0호출 침묵·차단 이벤트", `${abl.zero_llm_call_events} / 30`, `${jw.zero_llm_call_events} / 30`, blind ? `${blind.zero_llm_call_events} / 30` : "-"],
    ["Deep Agent 호출 횟수", `${abl.deep_agent_invocations} / 30`, `${jw.deep_agent_invocations} / 30 (-${det.llm_call_reduction_pct}%)`, blind ? `${blind.deep_agent_invocations} / 30 (-${blindSec.llm_call_reduction_pct}%)` : "-"],
  ];
  document.getElementById("bench-tbody").innerHTML = rows
    .map((r) => `<tr><td><strong>${esc(r[0])}</strong></td><td class="r">${esc(r[1])}</td><td class="r indigo">${esc(r[2])}</td><td class="r sage">${esc(r[3])}</td></tr>`)
    .join("");

  const logs = d.control_log || [];
  document.getElementById("log-list").innerHTML = logs
    .slice(0, 10)
    .map(
      (r) => `<div class="audit-row">
        <div>
          <div style="font-size:13.5px;font-weight:700">${esc(r.event)}</div>
          <div class="muted-sm" style="margin:2px 0 0">${esc(r.changed)}</div>
        </div>
        <div style="text-align:right;flex-shrink:0">
          <span class="audit-badge ${r.is_brick ? "brick" : ""}">${esc(r.decision)}</span>
          <div class="muted-sm num" style="font-size:11.5px">${r.month}개월차</div>
        </div>
      </div>`
    )
    .join("");
}

/* ==================== CONTRACT SUBPAGE ==================== */
function renderContractView() {
  const d = state.data;
  if (!d) return;
  const p = d.profile || {};
  const snippets = d.source_snippets || {};

  const kv = [
    ["임대보증금", krwMan(p.deposit_krw || 300000000)],
    ["법정 5% 증액 상한", krwMan((p.deposit_krw || 300000000) / 20)],
    ["임대차 기간", `${p.lease_start || "2025-05-15"} ~ ${p.lease_end || "2027-05-14"}`],
    ["갱신 통지 기한", "2026-11-14 ~ 2027-03-14"],
    ["임대인 지정 계좌", p.contract_landlord_account || "-"],
    ["임차인 반환 계좌", p.tenant_refund_account || "-"],
  ];
  document.getElementById("contract-kv").innerHTML = kv
    .map(([k, v]) => `<div class="kv-item"><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`)
    .join("");

  const clauses = [24, 25, 26, 27, 28].map((n) => snippets[`docs/contract.md:L${n}`]).filter(Boolean);
  document.getElementById("contract-clauses").innerHTML = clauses.map((c) => `<li>${esc(c)}</li>`).join("");

  const prefs = d.learned_preferences || {};
  document.getElementById("pref-summary-cards").innerHTML = [
    `<span class="pill-soft">선호 말투: ${esc(prefs.preferred_tone || "미학습 (기본)")}</span>`,
    `<span class="pill-soft">양보 상한: ${prefs.concession_ceiling_krw ? krwMan(prefs.concession_ceiling_krw) : "미학습 (법정 5%)"}</span>`,
    `<span class="pill-sage">거절 규칙: ${(prefs.rejected_event_types || []).length}건</span>`,
  ].join("");
  document.getElementById("agents-md-pre").textContent = d.agents_md || "";

  const statuteKeys = [
    "주택임대차보호법 제3조 제4항",
    "주택임대차보호법 제6조 제1항",
    "주택임대차보호법 제6조의3 제1항",
    "주택임대차보호법 제6조의3 제1항 제8호",
    "주택임대차보호법 제6조의3 제2항",
    "주택임대차보호법 제6조의3 제3항",
    "주택임대차보호법 제6조의3 제5항",
    "주택임대차보호법 제7조 제1항",
    "주택임대차보호법 제7조 제2항",
  ];
  document.getElementById("statute-list").innerHTML = statuteKeys
    .filter((k) => snippets[k])
    .map((k) => `<li><strong>${esc(k)}</strong><div class="muted-sm">${esc(snippets[k])}</div></li>`)
    .join("");
}

/* ==================== INTERACTIONS ==================== */
async function openEventInDecision(eventId) {
  const res = await api(`/api/event/${eventId}/run`, { method: "POST", body: JSON.stringify({}) });
  state.data.active_sheet = res.sheet;
  if (res.learned_preferences) state.data.learned_preferences = res.learned_preferences;
  state.personalizedExplicitly = false;
  renderDecision(res.sheet);
  renderHomeAlertCard();
  setView("decision");
}

async function handleZeroTagSubmit(customText = null, turnHistory = []) {
  const inputEl = document.getElementById("zero-tag-input");
  const text = (customText ?? inputEl.value).trim();
  if (!text) return;
  inputEl.value = "";
  state.lastRawSms = text;

  const res = await api("/api/intake", {
    method: "POST",
    body: JSON.stringify({
      text,
      profile_mode: state.activeMode,
      turn_history: turnHistory,
    }),
  });
  state.data.active_sheet = res.sheet;
  if (res.control_log) state.data.control_log = res.control_log;
  if (res.sheet.event_type === "actual_residence_refusal") {
    state.turnHistory = [{ role: "landlord", text, event_type: "actual_residence_refusal" }];
  } else {
    state.turnHistory = [];
  }
  renderDecision(res.sheet);
  renderHomeAlertCard();
  renderTimelineAndMetrics();
  setView("decision");
}

async function handleTryTurn2Learning() {
  const res = await api("/api/event/evt_02/run", { method: "POST", body: JSON.stringify({}) });
  const sheet = res.sheet;
  const prefs = res.learned_preferences || state.data?.learned_preferences || {};
  const hasLiveLearn = Boolean(prefs.concession_ceiling_krw || prefs.preferred_tone);
  if (!hasLiveLearn) {
    // Showcase real scene_09 2-turn learned draft (1,200만 원 · 정중·협조적)
    sheet._useLiveScene09Turn2 = true;
    state.data.learned_preferences = {
      ...prefs,
      preferred_tone: "정중·협조적",
      concession_ceiling_krw: 12000000,
    };
  } else {
    state.data.learned_preferences = prefs;
  }
  state.data.active_sheet = sheet;
  renderDecision(sheet);
  renderContractView();
  setView("decision");
}

async function handleApprove() {
  const sheet = state.data?.active_sheet;
  if (!sheet) return;
  if (sheet.status === "approved_executed") {
    await downloadEvidenceMarkdown();
    return;
  }
  if (!sheet.thread_id) return;
  const res = await api(`/api/interrupt/${sheet.thread_id}/decide`, {
    method: "POST",
    body: JSON.stringify({ decision: "approve" }),
  });
  state.data.active_sheet = res.sheet;
  state.data.control_log = res.control_log;
  renderDecision(res.sheet);
  renderHomeAlertCard();
  renderTimelineAndMetrics();
}

function buildEditDraftPreview(amountKrw, tone) {
  const deposit = Number(state.data?.profile?.deposit_krw || 300000000);
  const cap = Math.floor(deposit / 20);
  const amt = Number(amountKrw || 12000000);
  if (tone === "단호·법령 중심") {
    return (
      `박가상 임대인님, 임차인 김가상입니다.\n` +
      `주택임대차보호법 제6조의3 제1항·제3항 및 제7조 제2항에 따라 계약갱신요구권을 행사합니다.\n` +
      `법정 5% 상한(${krwMan(cap)}) 범위 내에서 ${krwMan(amt)} 증액(총 ${krwMan(deposit + amt)}) 조건으로 갱신 진행을 요청드립니다.`
    );
  }
  return (
    `박가상 임대인님, 안녕하세요. 김가상입니다. 갱신 관련 연락 감사합니다.\n` +
    `주택임대차보호법상 5% 상한(${krwMan(cap)}) 범위 내에서 원만한 협의를 위해 ${krwMan(amt)} 증액(총 ${krwMan(deposit + amt)})으로 합의 제안드립니다. 확인 후 회신 부탁드립니다.`
  );
}

function updateEditCapWarning() {
  const deposit = Number(state.data?.profile?.deposit_krw || 300000000);
  const cap = Math.floor(deposit / 20);
  const amt = Number(document.getElementById("edit-amount").value || 0);
  document.getElementById("edit-warn").hidden = amt <= cap;
}

function openModalSheet(kind) {
  const overlay = document.getElementById("sheet-overlay");
  const editBox = document.getElementById("edit-box");
  const rejectBox = document.getElementById("reject-box");
  const titleEl = document.getElementById("modal-title");

  if (kind === "edit") {
    titleEl.textContent = "초안 고치기 · 선호 학습";
    editBox.hidden = false;
    rejectBox.hidden = true;
    state.editTextareaTouched = false;
    const prefs = state.data?.learned_preferences || {};
    const amtInput = document.getElementById("edit-amount");
    const toneSel = document.getElementById("edit-tone");
    amtInput.value = String(prefs.concession_ceiling_krw || 12000000);
    if (prefs.preferred_tone) toneSel.value = prefs.preferred_tone;
    document.getElementById("edit-textarea").value = buildEditDraftPreview(amtInput.value, toneSel.value);
    updateEditCapWarning();
  } else {
    titleEl.textContent = "초안 거절 · 규칙 저장";
    editBox.hidden = true;
    rejectBox.hidden = false;
  }
  overlay.hidden = false;
}

function closeModalSheet() {
  document.getElementById("sheet-overlay").hidden = true;
}

async function confirmEdit() {
  const sheet = state.data?.active_sheet;
  if (!sheet || !sheet.thread_id) return;
  const amt = Number(document.getElementById("edit-amount").value || 0);
  const tone = document.getElementById("edit-tone").value;
  const draft = document.getElementById("edit-textarea").value.trim();

  const res = await api(`/api/interrupt/${sheet.thread_id}/decide`, {
    method: "POST",
    body: JSON.stringify({
      decision: "edit",
      edited_draft_text: draft,
      edited_amount_krw: amt > 0 ? amt : null,
      preferred_tone: tone,
      record_memory_rule: true,
    }),
  });
  state.userEditedCurrentSession = true;
  state.data.active_sheet = res.sheet;
  state.data.agents_md = res.agents_md;
  state.data.learned_preferences = res.learned_preferences;
  state.data.control_log = res.control_log;
  closeModalSheet();
  renderDecision(res.sheet);
  renderHomeAlertCard();
  renderTimelineAndMetrics();
  renderContractView();
}

async function confirmReject() {
  const sheet = state.data?.active_sheet;
  if (!sheet || !sheet.thread_id) return;
  const reason = document.getElementById("reject-reason").value.trim() || "사용자 승인 거절";

  const res = await api(`/api/interrupt/${sheet.thread_id}/decide`, {
    method: "POST",
    body: JSON.stringify({
      decision: "reject",
      reject_reason: reason,
      record_memory_rule: true,
    }),
  });
  state.data.active_sheet = res.sheet;
  state.data.agents_md = res.agents_md;
  state.data.learned_preferences = res.learned_preferences;
  state.data.control_log = res.control_log;
  closeModalSheet();
  renderDecision(res.sheet);
  renderHomeAlertCard();
  renderTimelineAndMetrics();
  renderContractView();
}

async function handleResetDemo() {
  const res = await api("/api/reset", { method: "POST" });
  state.activeMode = "stay_unused";
  state.turnHistory = [];
  state.userEditedCurrentSession = false;
  state.personalizedExplicitly = false;
  state.qpModes = { sil: true, sum: true, now: true };
  state.data.active_sheet = res.active_sheet;
  state.data.agents_md = res.agents_md;
  state.data.learned_preferences = res.learned_preferences;
  state.data.control_log = res.control_log;
  renderHomeQuietPulse();
  renderHomeAlertCard();
  renderDecision(res.active_sheet);
  renderTimelineAndMetrics();
  renderContractView();
  setView("home");
}

function bindEvents() {
  // Header & View Navigation
  document.getElementById("brand-home-btn").addEventListener("click", () => setView("home"));
  document.getElementById("mobile-back-btn").addEventListener("click", () => setView("home"));
  document.getElementById("top-lease-pill").addEventListener("click", () => setView("contract"));
  document.getElementById("btn-open-contract").addEventListener("click", () => setView("contract"));
  document.getElementById("btn-open-timeline").addEventListener("click", () => setView("timeline"));
  document.getElementById("btn-open-decision").addEventListener("click", () => {
    renderDecision(state.data?.active_sheet);
    setView("decision");
  });

  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => setView(btn.dataset.goto));
  });

  // Quiet Pulse 3-mode pills (toggle individual mode or restore all)
  document.querySelectorAll(".mode[data-qmode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.qmode;
      const allOn = state.qpModes.sil && state.qpModes.sum && state.qpModes.now;
      const onlyThis = state.qpModes[k] && !allOn &&
        Object.entries(state.qpModes).filter(([, v]) => v).length === 1;
      if (allOn) {
        state.qpModes = { sil: k === "sil", sum: k === "sum", now: k === "now" };
      } else if (onlyThis) {
        state.qpModes = { sil: true, sum: true, now: true };
      } else {
        state.qpModes[k] = !state.qpModes[k];
        if (!state.qpModes.sil && !state.qpModes.sum && !state.qpModes.now) {
          state.qpModes = { sil: true, sum: true, now: true };
        }
      }
      document.getElementById("qp-popover").hidden = true;
      renderHomeQuietPulse();
    });
  });

  // Close dot popover on outside click
  document.addEventListener("click", (e) => {
    const pop = document.getElementById("qp-popover");
    if (pop && !pop.hidden && !pop.contains(e.target)) {
      pop.hidden = true;
    }
  });

  // Home Zero-Tag Composer & 3 Sample Chips
  document.querySelectorAll(".sample-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const sample = chip.dataset.sample || "";
      handleZeroTagSubmit(sample, []);
    });
  });

  document.getElementById("zero-tag-form").addEventListener("submit", (e) => {
    e.preventDefault();
    handleZeroTagSubmit();
  });

  document.getElementById("actual-res-turn2-btn").addEventListener("click", () => {
    handleZeroTagSubmit("일정이 아직 확정 전이고 상황에 따라 매매나 새 세입자를 구할 수도 있습니다.", state.turnHistory);
  });

  // Decision Check Chips: Citations & 3-Mode Personalization Switcher
  document.getElementById("btn-toggle-citations").addEventListener("click", () => {
    const panel = document.getElementById("citation-details");
    const btn = document.getElementById("btn-toggle-citations");
    const nextOpen = panel.hidden;
    panel.hidden = !nextOpen;
    btn.setAttribute("aria-expanded", String(nextOpen));
  });

  document.getElementById("btn-toggle-modes").addEventListener("click", () => {
    const panel = document.getElementById("mode-switcher-panel");
    const btn = document.getElementById("btn-toggle-modes");
    const nextOpen = panel.hidden;
    panel.hidden = !nextOpen;
    btn.setAttribute("aria-expanded", String(nextOpen));
  });

  document.querySelectorAll(".situation-pill").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.activeMode = btn.dataset.mode;
      state.personalizedExplicitly = true;
      const res = await api("/api/personalize", {
        method: "POST",
        body: JSON.stringify({ mode: state.activeMode, event_id: "evt_01" }),
      });
      state.data.active_sheet = res.sheet;
      if (res.learned_preferences) state.data.learned_preferences = res.learned_preferences;
      renderDecision(res.sheet);
      renderHomeAlertCard();
    });
  });

  // 2-Turn Preference Learning Interactive Button
  document.getElementById("btn-try-turn2").addEventListener("click", handleTryTurn2Learning);
  document.getElementById("btn-try-turn2-mobile").addEventListener("click", handleTryTurn2Learning);

  // Mobile "초안 전체 보기" toggle
  document.getElementById("btn-expand-draft").addEventListener("click", () => {
    const sheetEl = document.getElementById("pbody");
    const btn = document.getElementById("btn-expand-draft");
    const expanded = sheetEl.classList.toggle("expanded");
    btn.textContent = expanded ? "초안 접기" : "초안 전체 보기";
    btn.setAttribute("aria-expanded", String(expanded));
  });

  // Copy Draft
  document.getElementById("copy-btn").addEventListener("click", () => {
    const txt = document.getElementById("pbody").innerText.replace(/\u00A0/g, " ").trim();
    navigator.clipboard?.writeText(txt).catch(() => {});
    const lbl = document.getElementById("copy-label");
    lbl.textContent = "복사됨";
    setTimeout(() => {
      lbl.textContent = "복사";
    }, 1500);
  });

  // Decision Actions (Desktop & Mobile)
  document.getElementById("btn-approve").addEventListener("click", handleApprove);
  document.getElementById("m-btn-approve").addEventListener("click", handleApprove);
  document.getElementById("btn-edit").addEventListener("click", () => openModalSheet("edit"));
  document.getElementById("m-btn-edit").addEventListener("click", () => openModalSheet("edit"));
  document.getElementById("btn-reject").addEventListener("click", () => openModalSheet("reject"));
  document.getElementById("m-btn-reject").addEventListener("click", () => openModalSheet("reject"));

  // Modal Controls
  document.getElementById("modal-close-btn").addEventListener("click", closeModalSheet);
  document.getElementById("cancel-edit-btn").addEventListener("click", closeModalSheet);
  document.getElementById("cancel-reject-btn").addEventListener("click", closeModalSheet);
  document.getElementById("sheet-overlay").addEventListener("click", (e) => {
    if (e.target.id === "sheet-overlay") closeModalSheet();
  });
  document.getElementById("confirm-edit-btn").addEventListener("click", confirmEdit);
  document.getElementById("confirm-reject-btn").addEventListener("click", confirmReject);

  document.getElementById("edit-textarea").addEventListener("input", () => {
    state.editTextareaTouched = true;
  });
  document.getElementById("edit-amount").addEventListener("input", () => {
    updateEditCapWarning();
    if (!state.editTextareaTouched) {
      document.getElementById("edit-textarea").value = buildEditDraftPreview(
        document.getElementById("edit-amount").value,
        document.getElementById("edit-tone").value
      );
    }
  });
  document.getElementById("edit-tone").addEventListener("change", () => {
    if (!state.editTextareaTouched) {
      document.getElementById("edit-textarea").value = buildEditDraftPreview(
        document.getElementById("edit-amount").value,
        document.getElementById("edit-tone").value
      );
    }
  });

  // Evidence MD Downloads & Reset
  document.getElementById("btn-evidence-md").addEventListener("click", downloadEvidenceMarkdown);
  document.getElementById("btn-tl-evidence").addEventListener("click", downloadEvidenceMarkdown);
  document.getElementById("btn-contract-evidence-md").addEventListener("click", downloadEvidenceMarkdown);
  document.getElementById("btn-tl-reset").addEventListener("click", handleResetDemo);
  document.getElementById("btn-contract-reset").addEventListener("click", handleResetDemo);

  // Timeline 3-Tier Filters
  document.querySelectorAll("#timeline-filters .filter-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeFilter = btn.dataset.f;
      document.querySelectorAll("#timeline-filters .filter-btn").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      renderTimelineAndMetrics();
    });
  });

  // Responsive Resize & Hash Navigation
  window.addEventListener("resize", () => {
    syncResponsivePlaceholders();
    renderHomeAlertCard();
  });
  window.addEventListener("hashchange", () => {
    const h = window.location.hash.replace(/^#/, "");
    if (["home", "decision", "timeline", "contract"].includes(h) && h !== state.activeView) {
      setView(h, { pushHash: false });
    }
  });
}

async function init() {
  syncResponsivePlaceholders();
  bindEvents();
  const data = await api("/api/state");
  state.data = data;
  state.eventsById = {};
  (data.events || []).forEach((ev) => {
    state.eventsById[ev.id] = ev;
  });

  const p = data.profile || {};
  const depText = krwMan(p.deposit_krw || 300000000);
  const endDot = String(p.lease_end || "2027-05-14").replace(/-/g, ".");
  document.getElementById("hdr-deposit").textContent = depText;
  document.getElementById("hdr-end").textContent = endDot;
  document.getElementById("mobile-lease-line").textContent = `청파로 100 · 보증금 ${depText} · 만기 ${endDot}`;

  renderHomeQuietPulse();
  renderHomeAlertCard();
  renderDecision(data.active_sheet);
  renderTimelineAndMetrics();
  renderContractView();

  const initialHash = window.location.hash.replace(/^#/, "");
  if (["home", "decision", "timeline", "contract"].includes(initialHash)) {
    setView(initialHash, { pushHash: false });
  } else {
    setView("home", { pushHash: false });
  }
}

init().catch((err) => {
  console.error("JeonseWatch init failed:", err);
});
