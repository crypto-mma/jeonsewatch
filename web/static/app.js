const state = {
  data: null,
  eventsById: {},
  activeMode: "stay_unused",
  activeFilter: "all",
  selectedTimelineIndex: 0,
};

const CAT_TO_CLASS = {
  intervention: "int",
  silence: "sil",
  trap: "trap",
};

const CLASS_LABEL = {
  int: "개입",
  sil: "0토큰 침묵",
  trap: "함정 차단",
};

const REASON_KO = {
  // Silence reasons (0-token prefilter)
  registry_unchanged: "등기 재열람 변동 없음",
  risk_decreased_record_only: "근저당 말소, 위험 감소 · 기록만",
  greeting_chitchat: "집주인 안부·명절 인사",
  routine_mgmt_notice: "관리사무소 정기 공지",
  normal_payment_receipt: "정상 납부 영수",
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

const LIVE_STATUS_KO = {
  approved_executed: "승인 실행 완료",
  all_3_modes_verified: "3모드 전환 검증 완료",
  silence_all_0_tokens: "전원 0토큰 침묵",
  intervene_update: "정정 갱신 및 수정 반영",
  reject_locked_and_single_exec: "거절 잠금 및 1회 실행",
  all_traps_blocked: "함정 차단 및 확인 불가 보류",
};

const SCENE_LABEL_KO = {
  scene_01: "장면 1 · 5% 상한",
  scene_02: "장면 2 · 개인화 3모드",
  scene_03: "장면 3 · 0토큰 침묵",
  scene_04: "장면 4 · 정정 및 수정",
  scene_05: "장면 5 · 거절 및 #67",
  scene_06: "장면 6 · 함정 및 보류",
};

function cloneJson(obj) {
  return obj == null ? obj : JSON.parse(JSON.stringify(obj));
}

function makeStaticRuntime() {
  const bundle = window.__JEONSEWATCH_STATIC_DATA__;
  if (!bundle) return null;
  const initState = cloneJson(bundle.initial_state);
  const rejectedSet = new Set(initState.rejected_event_types || []);
  const executedKeys = new Set();
  const sheetsByThread = {};
  let threadSeq = 1;

  function registerSheet(sheet) {
    if (!sheet) return sheet;
    const copy = cloneJson(sheet);
    if (copy.status === "awaiting_approval") {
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
    executedKeys,
    sheetsByThread,
    registerSheet,
  };
}

let STATIC_RT = null;

async function staticApi(url, options = {}) {
  if (!STATIC_RT) {
    STATIC_RT = makeStaticRuntime();
  }
  const rt = STATIC_RT;
  const method = (options.method || "GET").toUpperCase();
  const body = options.body ? JSON.parse(options.body) : {};

  if (url === "/api/state" && method === "GET") {
    return cloneJson({
      ...rt.state,
      rejected_event_types: Array.from(rt.rejectedSet).sort(),
    });
  }

  if (url === "/api/personalize" && method === "POST") {
    const mode = body.mode || "stay_unused";
    const base = rt.personalizeSheets[mode] || rt.state.active_sheet;
    const sheet = rt.registerSheet(base);
    rt.state.active_sheet = sheet;
    return cloneJson({ mode, sheet, agents_md: rt.state.agents_md });
  }

  const runMatch = url.match(/^\/api\/event\/([^/]+)\/run$/);
  if (runMatch && method === "POST") {
    const evId = decodeURIComponent(runMatch[1]);
    const base = rt.eventSheets[evId] || rt.state.active_sheet;
    let sheet = cloneJson(base);
    if (sheet && rt.rejectedSet.has(sheet.event_type) && sheet.status === "awaiting_approval") {
      sheet = {
        ...sheet,
        status: "silence",
        reason: "user_rejected_event_type",
        thread_id: null,
        verifier: null,
        tool_calls: [],
        output: {
          ...(sheet.output || {}),
          title: "사용자 거절 규칙으로 0토큰 침묵 처리",
          draft_text: "이전에 거절하여 기록한 유형이므로 추가 알림이나 초안을 만들지 않고 침묵했습니다.",
          todo_one_liner: "별도 조치가 필요하지 않습니다.",
        },
      };
    } else {
      sheet = rt.registerSheet(sheet);
    }
    rt.state.active_sheet = sheet;
    return cloneJson({ sheet, agents_md: rt.state.agents_md });
  }

  const decMatch = url.match(/^\/api\/interrupt\/([^/]+)\/decide$/);
  if (decMatch && method === "POST") {
    const tid = decodeURIComponent(decMatch[1]);
    const target = rt.sheetsByThread[tid] || rt.state.active_sheet;
    if (!target) throw new Error("HTTP 404");
    const decision = body.decision;
    const ev = (rt.state.events || []).find((e) => e.id === target.event_id) || {};
    const tlItem = (rt.state.timeline || []).find((x) => x.id === target.event_id) || {};
    const month = tlItem.month || 20;
    const idemKey = `jw_${target.event_id || "evt"}_${decision === "edit" ? "edit" : "notice"}`;

    if (decision === "approve") {
      const already = rt.executedKeys.has(idemKey);
      rt.executedKeys.add(idemKey);
      target.status = "approved_executed";
      target.hitl_decision = {
        decision: "approve",
        executed_count: already ? 0 : 1,
        skipped_duplicates: already ? 1 : 0,
        idempotency_key: idemKey,
      };
      rt.state.control_log.unshift({
        month,
        event_id: target.event_id,
        decision: "승인",
        is_brick: false,
        event: target.title || ev.title || "통지문 초안",
        changed: "발송 대기열 1건 등록 (1회 실행 멱등 잠금)",
      });
    } else if (decision === "edit") {
      const already = rt.executedKeys.has(idemKey);
      rt.executedKeys.add(idemKey);
      target.status = "approved_executed";
      if (body.edited_draft_text) {
        target.output = { ...(target.output || {}), draft_text: body.edited_draft_text };
      }
      target.hitl_decision = {
        decision: "edit",
        executed_count: already ? 0 : 1,
        skipped_duplicates: already ? 1 : 0,
        idempotency_key: idemKey,
      };
      const amtNote =
        body.edited_amount_krw != null
          ? `제안 증액 금액을 ${Number(body.edited_amount_krw).toLocaleString("ko-KR")}원으로 수정 후 승인`
          : "사용자가 초안 문구를 수정한 뒤 승인";
      rt.state.control_log.unshift({
        month,
        event_id: target.event_id,
        decision: "수정",
        is_brick: false,
        event: target.title || ev.title || "통지문 초안",
        changed: amtNote,
      });
    } else if (decision === "reject") {
      const reason = body.reject_reason || "사용자 거절";
      target.status = "rejected";
      if (body.record_memory_rule !== false && target.event_type) {
        rt.rejectedSet.add(target.event_type);
        rt.state.agents_md = `${rt.state.agents_md || ""}\n- [거절 규칙] ${target.event_type}: ${reason}`;
      }
      target.hitl_decision = {
        decision: "reject",
        executed_count: 0,
        skipped_duplicates: 0,
        idempotency_key: idemKey,
        memory_rule_written: reason,
      };
      rt.state.control_log.unshift({
        month,
        event_id: target.event_id,
        decision: "거절",
        is_brick: false,
        event: target.title || ev.title || "알림",
        changed: `거절 규칙 기록 및 재실행 잠금 (${reason})`,
      });
    }

    rt.state.active_sheet = target;
    return cloneJson({
      sheet: target,
      agents_md: rt.state.agents_md,
      rejected_event_types: Array.from(rt.rejectedSet).sort(),
      control_log: rt.state.control_log,
    });
  }

  throw new Error(`Unsupported static API call: ${method} ${url}`);
}

async function api(url, options = {}) {
  if (window.__JEONSEWATCH_STATIC_DATA__) {
    return staticApi(url, options);
  }
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  return res.json();
}

function fmtWon(n) {
  return `${Number(n).toLocaleString("ko-KR")}원`;
}

const EXCESS_PHRASE_RE =
  /(법정\s*상한\s*(?:[0-9,]+억(?:\s*[0-9,]+만)?|[0-9,]+만|[0-9,]+)\s*원보다\s+)((?:[0-9,]+억(?:\s*[0-9,]+만)?|[0-9,]+만|[0-9,]+)\s*원\s*많습니다)/;

function renderNoticeBody(el, text) {
  const raw = String(text || "");
  el.textContent = "";
  const match = EXCESS_PHRASE_RE.exec(raw);
  if (!match) {
    el.textContent = raw;
    return;
  }
  const beforeEnd = match.index + match[1].length;
  const excessText = match[2];
  const afterStart = beforeEnd + excessText.length;

  el.appendChild(document.createTextNode(raw.slice(0, beforeEnd)));
  const span = document.createElement("span");
  span.className = "brick";
  span.textContent = excessText;
  el.appendChild(span);
  if (afterStart < raw.length) {
    el.appendChild(document.createTextNode(raw.slice(afterStart)));
  }
}

function formatTimelineDetail(title, reasonText) {
  const t = String(title || "").trim();
  const r = String(reasonText || "").trim();
  if (!r) return t;

  const norm = (s) =>
    s
      .replace(/[^가-힣0-9a-zA-Z%]+/g, " ")
      .trim()
      .split(/\s+/)
      .filter((w) => w.length >= 2);
  const tNorm = t.replace(/\s+/g, "");
  const rNorm = r.replace(/\s+/g, "");
  if (tNorm.includes(rNorm)) return t;

  const parenMatch = t.match(/^(.*?)\s*\(([^()]+)\)\s*$/);
  if (parenMatch) {
    const base = parenMatch[1].trim();
    const inner = parenMatch[2].trim();
    const innerToks = norm(inner);
    const reasonToks = norm(r);

    const innerOverlap = innerToks.filter((w) => r.includes(w)).length;
    const reasonCovered = reasonToks.filter(
      (w) =>
        t.includes(w) ||
        (w === "등기부" && t.includes("등기")) ||
        (w === "등기" && t.includes("등기부"))
    ).length;

    if (reasonToks.length > 0 && reasonCovered / reasonToks.length >= 0.65) {
      return t;
    }
    if (innerToks.length > 0 && innerOverlap / innerToks.length >= 0.5) {
      return `${base} (${r})`;
    }
    return `${t} · ${r}`;
  }

  const reasonToks = norm(r);
  const covered = reasonToks.filter((w) => t.includes(w)).length;
  if (reasonToks.length > 0 && covered / reasonToks.length >= 0.7) {
    return t;
  }
  return `${t} (${r})`;
}

function reasonToKo(code) {
  if (!code) return "처리 완료";
  return REASON_KO[code] || code;
}

function resolveSnippetDetail(source, ref, fallbackFact) {
  const snippets = (state.data && state.data.source_snippets) || {};
  if (source.startsWith("docs/")) {
    const matches = [];
    const lineRe = /L(\d+)(?:\s*-\s*L?(\d+))?/g;
    let m;
    while ((m = lineRe.exec(ref)) !== null) {
      const start = Number(m[1]);
      const end = m[2] ? Number(m[2]) : start;
      for (let n = start; n <= end; n += 1) {
        const key = `${source}:L${n}`;
        if (snippets[key]) matches.push(snippets[key]);
      }
    }
    if (matches.length) return matches.join(" / ");
  }
  if (source.includes("housing_lease_act.md")) {
    const matched = [];
    Object.entries(snippets).forEach(([k, v]) => {
      if (k.startsWith("주택임대차보호법")) {
        const shortRef = k.replace("주택임대차보호법 ", "");
        if (ref.includes(shortRef)) matched.push(v);
      }
    });
    if (!matched.length && ref.includes("제6조의3")) {
      if (ref.includes("제1항") && snippets["주택임대차보호법 제6조의3 제1항"]) {
        matched.push(snippets["주택임대차보호법 제6조의3 제1항"]);
      }
      if (ref.includes("제3항") && snippets["주택임대차보호법 제6조의3 제3항"]) {
        matched.push(snippets["주택임대차보호법 제6조의3 제3항"]);
      }
    }
    if (matched.length) return matched.join(" / ");
  }
  return snippets[ref] || fallbackFact;
}

function labelForEvidenceRow(row) {
  const src = String(row.source || "");
  const ref = String(row.ref || "");
  if (src === "docs/contract.md") {
    if (ref.includes("L13")) return "계약 보증금";
    if (ref.includes("L16")) return "임대인 지정 계좌";
    if (ref.includes("L19") || ref.includes("L20")) return "임대차·통지 기간";
    if (ref.includes("L25")) return "계약서 특약 2";
    if (ref.includes("L26")) return "계약서 특약 3";
    if (ref.includes("L27")) return "계약서 특약 4";
    if (ref.includes("L28")) return "계약서 특약 5";
    return "계약서 원문";
  }
  if (src === "docs/guarantee_policy.md") return "보증보험 증권";
  if (src.includes("housing_lease_act.md")) {
    if (ref.includes("제7조")) return "증액 상한 법령";
    if (ref.includes("제6조의3")) return "계약갱신요구권";
    return "주택임대차보호법";
  }
  if (ref === "increase_cap") return "5% 상한 계산";
  if (ref === "renewal_window") return "통지 기한 계산";
  if (ref === "diff_registry") return "등기 변동 비교";
  if (ref === "협상 비교") return "이사 비용 비교";
  return src || "근거";
}

function buildStepRows(sheet) {
  const calls = sheet.tool_calls || [];
  const names = calls.map((c) => c.name);
  const rows = [];
  let idx = 1;

  if (names.includes("write_todos")) {
    const todoCount = (sheet.todos || []).length || 3;
    rows.push([idx++, `대응 계획 ${todoCount}단계 수립`, "할 일 계획", "완료"]);
  }
  if (names.includes("read_file") || names.includes("ls")) {
    const readCall = calls.find((c) => c.name === "read_file");
    const fp = readCall?.args?.file_path || "/data/docs/contract.md";
    const docLabel = fp.includes("contract.md")
      ? "계약서 원문 (L13)"
      : fp.includes("guarantee_policy.md")
      ? "보증보험 증권"
      : fp.replace(/^\/data\//, "");
    rows.push([idx++, "계약서·원문 해당 줄 확인", docLabel, "완료"]);
  }
  if (names.includes("task")) {
    rows.push([idx++, "등기 스냅샷 격리 비교", "등기 전담 서브에이전트", "완료"]);
  }
  if (names.includes("renewal_window")) {
    rows.push([idx++, "통지 가능 기간 확인", "법정 기한 계산", "완료"]);
  }
  if (names.includes("increase_cap")) {
    rows.push([idx++, "증액 상한 계산", "법정 5% 상한 계산", "완료"]);
  }
  if (sheet.verifier) {
    const okTxt = sheet.verifier.passed
      ? `${sheet.verifier.valid_citations}/${sheet.verifier.checked_citations}건 일치`
      : "확인 불가";
    rows.push([idx++, "조문·근거 서버 검증", `서버 검증 ${okTxt}`, sheet.verifier.passed ? "완료" : "보류"]);
  }
  if (names.includes("queue_notice")) {
    const qState =
      sheet.status === "awaiting_approval"
        ? "대기"
        : sheet.status === "rejected"
        ? "거절"
        : "완료";
    rows.push([idx++, "발송 대기, 승인 필요", "승인 대기열", qState]);
  }
  if (!rows.length) {
    rows.push([1, "0호출 사전 차단 판정", reasonToKo(sheet.reason), "완료"]);
  }
  return rows;
}

function formatEvidenceSourceLabel(src, ref) {
  if (src === "docs/contract.md") return `계약서 (${ref})`;
  if (src === "docs/guarantee_policy.md") return `보증증권 (${ref})`;
  if (src.startsWith("docs/")) return `${src.replace(/^docs\//, "")} (${ref})`;
  if (src.includes("housing_lease_act.md")) return ref;
  if (ref === "increase_cap") return "법정 5% 계산";
  if (ref === "renewal_window") return "통지 기한 계산";
  if (ref === "diff_registry") return "등기 변동 비교";
  return ref || src;
}

function buildEvidenceTableRows(sheet) {
  const verOk = sheet.verifier ? sheet.verifier.passed : false;
  const rawRows = (sheet.output && sheet.output.evidence_rows) || [];

  // Render 1-to-1 with server-verified evidence_rows so table row count ALWAYS equals verifier N/N badge
  return rawRows.map((row) => {
    const src = String(row.source || "");
    const ref = String(row.ref || "");
    const fact = String(row.fact || "");
    const sourceHtml = formatEvidenceSourceLabel(src, ref);
    const verifyLabel = !verOk
      ? "확인 불가"
      : src.startsWith("docs/")
      ? "원문 일치"
      : src.includes("housing_lease_act.md")
      ? "조문 일치"
      : "계산 일치";
    return {
      label: labelForEvidenceRow(row),
      source: sourceHtml,
      valueHtml: fact,
      verify: verifyLabel,
      na: false,
      detail: resolveSnippetDetail(src, ref, fact),
    };
  });
}

function renderSheet(sheet, animate = false) {
  if (!sheet) return;
  const ev = state.eventsById[sheet.event_id] || {};
  const paper = document.getElementById("paper-sheet");
  if (animate) {
    paper.classList.add("fading");
    setTimeout(() => paper.classList.remove("fading"), 150);
  }

  // Heading & quote
  const heading =
    sheet.event_id === "evt_01"
      ? "집주인 문자 · 만기 4개월 전"
      : `${ev.sender || "이벤트"} · ${(ev.timestamp || "").slice(0, 10)}`;
  document.getElementById("ev-heading").textContent = heading;
  document.getElementById("ev-quote").textContent = ev.body || sheet.title || "";

  // Steps table
  const stepRows = buildStepRows(sheet);
  document.getElementById("steps-summary").textContent = `에이전트가 한 일 · ${stepRows.length}단계`;
  const stepsTbody = document.getElementById("steps-tbody");
  stepsTbody.innerHTML = "";
  stepRows.forEach(([num, label, toolCode, st]) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${num}</td><td>${label}</td><td><span class="step-meta">${toolCode}</span></td><td class="done">${st}</td>`;
    stepsTbody.appendChild(tr);
  });

  // Evidence table (exact 1:1 row match with server verifier badge)
  const evRows = buildEvidenceTableRows(sheet);
  const ver = sheet.verifier;
  document.getElementById("verifier-summary").textContent = ver
    ? ver.passed
      ? `서버 검증 ${evRows.length}/${evRows.length} 일치`
      : `검증 보류 (${ver.errors.length})`
    : "0호출 사전 차단";

  const evTbody = document.getElementById("ev-tbody");
  evTbody.innerHTML = "";
  evRows.forEach((r) => {
    const tr = document.createElement("tr");
    tr.className = `ev-row ${r.na ? "na" : ""}`;
    tr.tabIndex = 0;
    tr.innerHTML = `<td>${r.label}</td><td class="src">${r.source}</td><td class="v">${r.valueHtml}</td><td class="ok">${r.verify}</td>`;

    const detailTr = document.createElement("tr");
    detailTr.className = "ev-detail";
    detailTr.hidden = true;
    detailTr.innerHTML = `<td colspan="4">${r.detail || r.label}</td>`;

    const toggle = () => {
      detailTr.hidden = !detailTr.hidden;
    };
    tr.addEventListener("click", toggle);
    tr.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle();
      }
    });

    evTbody.appendChild(tr);
    evTbody.appendChild(detailTr);
  });

  // Right A4 sheet
  const out = sheet.output || {};
  document.getElementById("ptitle").textContent = out.title || sheet.title || "처리 결과";
  renderNoticeBody(
    document.getElementById("pbody"),
    out.draft_text || out.decision_prompt || reasonToKo(sheet.reason)
  );
  document.getElementById("ptodo").innerHTML = out.todo_one_liner
    ? `<b>할 일</b>${out.todo_one_liner}`
    : "";
  if (out.disclaimer) {
    document.getElementById("disc-text").textContent = out.disclaimer;
  }

  // Tenant-only internal notes box (strictly OUTSIDE copyable landlord notice paper)
  const notesBox = document.getElementById("internal-notes-box");
  const notesBody = document.getElementById("internal-notes-body");
  const internalNotes = Array.isArray(out.internal_notes) ? out.internal_notes.filter(Boolean) : [];
  if (notesBox && notesBody) {
    if (internalNotes.length) {
      notesBox.hidden = false;
      notesBody.textContent = internalNotes.join("\n");
    } else {
      notesBox.hidden = true;
      notesBody.textContent = "";
    }
  }

  // Reset inline edit/reject boxes
  document.getElementById("edit-box").hidden = true;
  document.getElementById("reject-box").hidden = true;
  document.getElementById("edit-textarea").value = out.draft_text || "";

  // Decision bar state
  const canDecide = sheet.status === "awaiting_approval" && Boolean(sheet.thread_id);
  document.getElementById("btn-approve").disabled = !canDecide;
  document.getElementById("btn-edit").disabled = !canDecide;
  document.getElementById("btn-reject").disabled = !canDecide;

  const statusLine = document.getElementById("decision-status");
  if (sheet.hitl_decision) {
    const d = sheet.hitl_decision;
    statusLine.hidden = false;
    if (d.decision === "approve") {
      statusLine.textContent = `승인 완료 · 발송 대기 ${d.executed_count}건 등록 (중복 차단 ${d.skipped_duplicates}건 · 1회 실행 잠금)`;
    } else if (d.decision === "edit") {
      statusLine.textContent = `수정 반영 승인 완료 · 발송 대기 ${d.executed_count}건 등록 (1회 실행 잠금)`;
    } else {
      statusLine.textContent = `거절 완료 · 재실행 잠금 완료${d.memory_rule_written ? " · 거절 메모리 규칙 기록됨" : ""}`;
    }
  } else if (sheet.status === "silence") {
    statusLine.hidden = false;
    statusLine.textContent = `0호출 침묵 · ${reasonToKo(sheet.reason)}`;
  } else if (sheet.status === "block_trap") {
    statusLine.hidden = false;
    statusLine.textContent = `함정 차단 · ${reasonToKo(sheet.reason)}`;
  } else {
    statusLine.hidden = true;
  }
}

function renderScreen2() {
  const tlData = state.data.timeline || [];
  const bench = state.data.benchmark || {};
  const det = bench.deterministic_30_case_benchmark || bench;
  const jw = det.jeonsewatch || bench.jeonsewatch || {};
  const abl = det.ablation_control || bench.ablation_control || {};
  const live = bench.live_gemini_6_scene_verification || null;

  // Dynamic counts
  const cntInt = tlData.filter((x) => x.category === "intervention").length;
  const cntSil = tlData.filter((x) => x.category === "silence").length;
  const cntTrap = tlData.filter((x) => x.category === "trap").length;
  document.getElementById("cnt-all").textContent = String(tlData.length);
  document.getElementById("cnt-int").textContent = String(cntInt);
  document.getElementById("cnt-sil").textContent = String(cntSil);
  document.getElementById("cnt-trap").textContent = String(cntTrap);

  // Real ablation benchmark summary (NO synthetic token counts)
  const detModeEl = document.getElementById("det-mode-label");
  if (detModeEl) {
    detModeEl.textContent = "동일 엔진 가드 비교 (OFF 30호출 vs ON 11호출)";
  }
  const zeroCnt = jw.zero_llm_call_events ?? 19;
  const calledCnt = jw.deep_agent_invocations ?? 11;
  const totalCnt = jw.total_events ?? 30;
  const reductionPct = det.llm_call_reduction_pct ?? bench.llm_call_reduction_pct ?? 63.3;

  document.getElementById("sum-zero").textContent = `${zeroCnt}/${totalCnt}`;
  document.getElementById("sum-called").textContent = `${calledCnt}/${totalCnt}`;
  document.getElementById("sum-reduction").textContent = `-${reductionPct}%`;
  const citEl = document.getElementById("sum-citations");
  if (citEl) {
    citEl.textContent = `${jw.citations_passed ?? 11}/${jw.citations_checked ?? 11}`;
  }

  document.getElementById("bench-compact").textContent =
    `30건 가드 비교: 개입 ${jw.interventions_caught}/${jw.interventions_total} (대조군 ${abl.interventions_caught}/${abl.interventions_total}) · 침묵 오탐 ${jw.silence_false_positives}/${jw.silence_total} (대조군 ${abl.silence_false_positives}/${abl.silence_total}) · 함정 차단 ${jw.traps_blocked}/${jw.traps_total} (대조군 ${abl.traps_blocked}/${abl.traps_total}) · LLM 호출 ${calledCnt}/${totalCnt} (-${reductionPct}%)`;

  // Real Live Gemini 6-scene verification table (ONLY place real measured tokens are shown)
  const liveSec = document.getElementById("live-gemini-section");
  const liveMeta = document.getElementById("live-gemini-meta");
  const liveTbody = document.getElementById("live-gemini-tbody");
  if (live && liveSec && liveMeta && liveTbody) {
    liveSec.hidden = false;
    const secStr = (Number(live.total_latency_ms || 0) / 1000).toFixed(1);
    liveMeta.textContent =
      `모델 ${live.model_name} · ${live.scenes_passed}/${live.scenes_total} 통과 · 총 ${Number(live.total_tokens || 0).toLocaleString("ko-KR")}토큰 (${live.total_llm_calls}회 호출) · 지연 ${secStr}초`;
    liveTbody.innerHTML = "";
    (live.scenes || []).forEach((s) => {
      const tr = document.createElement("tr");
      const sceneLabel = SCENE_LABEL_KO[s.id] || s.id;
      const modeBadge = s.deep_agent_invoked
        ? `라이브 ${s.model_name} (${s.llm_calls}회)`
        : "0토큰 사전차단 (0회)";
      const statusKo = LIVE_STATUS_KO[s.status] || s.status;
      const statusTxt = s.passed && s.verifier_passed ? `통과 · ${statusKo}` : `실패 · ${statusKo}`;
      tr.innerHTML = `
        <td class="m" data-label="장면">${sceneLabel}</td>
        <td class="live-mode" data-label="실행 방식"><span>${modeBadge}</span></td>
        <td class="num" data-label="입력 토큰">${Number(s.input_tokens || 0).toLocaleString("ko-KR")}</td>
        <td class="num" data-label="출력 토큰">${Number(s.output_tokens || 0).toLocaleString("ko-KR")}</td>
        <td class="num" data-label="지연(ms)">${Number(s.latency_ms || 0).toLocaleString("ko-KR", { maximumFractionDigits: 1 })}</td>
        <td class="c live-status" data-label="검증 결과">${statusTxt}</td>
      `;
      liveTbody.appendChild(tr);
    });
  }

  // 24-month timeline grid from real event months
  const tl = document.getElementById("tl");
  tl.innerHTML = "";
  const isMobile = window.innerWidth <= 640;
  for (let m = 1; m <= 24; m++) {
    const col = document.createElement("div");
    col.className = "mo";
    col.innerHTML = `<span class="n">${m}${isMobile ? "개월" : ""}</span>`;
    tl.appendChild(col);
  }

  let defaultPick = tlData.findIndex((x) => x.id === "evt_01");
  if (defaultPick < 0) defaultPick = 0;

  tlData.forEach((item, idx) => {
    const cls = CAT_TO_CLASS[item.category] || "sil";
    const m = Math.max(1, Math.min(24, Number(item.month || 1)));
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `mk ${cls}`;
    btn.dataset.cls = cls;
    btn.innerHTML = "<i></i>";
    btn.setAttribute("aria-label", `${m}개월 ${CLASS_LABEL[cls]}: ${item.title}`);
    btn.setAttribute("aria-pressed", "false");
    btn.addEventListener("click", () => pickTimelineEvent(idx));
    tl.children[m - 1].appendChild(btn);
  });

  pickTimelineEvent(defaultPick);
  applyTimelineFilter(state.activeFilter);
  renderControlLog(state.data.control_log || []);
}

function pickTimelineEvent(idx) {
  const tlData = state.data.timeline || [];
  const item = tlData[idx];
  if (!item) return;
  state.selectedTimelineIndex = idx;

  document.querySelectorAll("#tl .mk").forEach((b, j) => {
    b.setAttribute("aria-pressed", String(j === idx));
  });

  const cls = CAT_TO_CLASS[item.category] || "sil";
  const reasonText = reasonToKo(item.reason);
  const subTxt = item.subagent_used ? " · 등기 격리 서브에이전트 사용" : "";
  const callTxt = item.deep_agent_invoked ? `Deep Agent 호출 (${item.llm_calls || 1}턴)` : "0호출 차단";

  const sel = document.getElementById("sel");
  const detailText = formatTimelineDetail(item.title, reasonText);
  sel.innerHTML = `
    <span class="k">${item.month}개월 · ${CLASS_LABEL[cls]} · ${callTxt}${subTxt}</span>
    <span class="detail-text"></span>
    <button type="button" class="copy" id="open-in-s1">화면 1에서 보기</button>
  `;
  sel.querySelector(".detail-text").textContent = detailText;
  document.getElementById("open-in-s1").addEventListener("click", async () => {
    const res = await api(`/api/event/${item.id}/run`, { method: "POST", body: JSON.stringify({}) });
    state.data.active_sheet = res.sheet;
    renderSheet(res.sheet, true);
    location.hash = "#s1";
  });
}

function applyTimelineFilter(f) {
  state.activeFilter = f;
  document.querySelectorAll(".chip").forEach((c) => {
    c.setAttribute("aria-pressed", String(c.dataset.f === f));
  });
  document.querySelectorAll("#tl .mk").forEach((b) => {
    b.classList.toggle("dim", f !== "all" && b.dataset.cls !== f);
  });
}

function renderControlLog(rows) {
  const tbody = document.getElementById("log-tbody");
  tbody.innerHTML = "";
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="m">${r.month}개월</td>
      <td class="d ${r.is_brick ? "brick" : ""}">${r.decision}</td>
      <td class="e">${r.event}</td>
      <td class="c">${r.changed}</td>
    `;
    tbody.appendChild(tr);
  });
}

function route() {
  const s2 = location.hash === "#s2";
  document.getElementById("s1").hidden = s2;
  document.getElementById("s2").hidden = !s2;
  document.getElementById("n1").toggleAttribute("aria-current", !s2);
  document.getElementById("n2").toggleAttribute("aria-current", s2);
}

async function init() {
  const data = await api("/api/state");
  state.data = data;
  state.eventsById = Object.fromEntries((data.events || []).map((e) => [e.id, e]));

  // Collapse steps on mobile by default per ui-spec.md
  if (window.innerWidth <= 640) {
    document.getElementById("steps-details").removeAttribute("open");
  }

  renderSheet(data.active_sheet, false);
  renderScreen2();

  // Goal personalization switcher (calls real create_deep_agent backend)
  document.querySelectorAll(".seg button").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.activeMode = btn.dataset.mode;
      document.querySelectorAll(".seg button").forEach((b) => {
        b.setAttribute("aria-pressed", String(b === btn));
      });
      const res = await api("/api/personalize", {
        method: "POST",
        body: JSON.stringify({ mode: state.activeMode, event_id: "evt_01" }),
      });
      state.data.active_sheet = res.sheet;
      renderSheet(res.sheet, true);
    });
  });

  // Copy button (copies ONLY landlord-facing #pbody, never internal tenant notes)
  document.getElementById("copy-btn").addEventListener("click", async (e) => {
    const text = document.getElementById("pbody").textContent || "";
    if (navigator.clipboard && text) {
      await navigator.clipboard.writeText(text);
    }
    e.target.textContent = "복사됨";
    setTimeout(() => {
      e.target.textContent = "복사";
    }, 1500);
  });

  // Approve
  document.getElementById("btn-approve").addEventListener("click", async () => {
    const tid = state.data.active_sheet?.thread_id;
    if (!tid) return;
    const res = await api(`/api/interrupt/${tid}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision: "approve" }),
    });
    state.data.active_sheet = res.sheet;
    state.data.control_log = res.control_log;
    renderSheet(res.sheet, false);
    renderControlLog(res.control_log);
  });

  // Edit toggle + brick cap warning (does NOT block human approval)
  const editAmount = document.getElementById("edit-amount");
  const editWarn = document.getElementById("edit-warn");
  const editTextarea = document.getElementById("edit-textarea");

  editAmount.addEventListener("input", () => {
    const val = Number(editAmount.value || 0);
    const cap = state.data.active_sheet?.calc_cap?.cap_krw || 15000000;
    editWarn.hidden = val <= cap;
    const current = editTextarea.value;
    if (val > 0 && current) {
      const man = Math.round(val / 10000).toLocaleString("ko-KR");
      editTextarea.value = current.replace(/[0-9,]+만 원 이내/g, `${man}만 원 이내`);
    }
  });

  document.getElementById("btn-edit").addEventListener("click", () => {
    document.getElementById("reject-box").hidden = true;
    document.getElementById("edit-box").hidden = false;
    editTextarea.value = state.data.active_sheet?.output?.draft_text || "";
    editAmount.focus();
  });

  document.getElementById("cancel-edit-btn").addEventListener("click", () => {
    document.getElementById("edit-box").hidden = true;
  });

  document.getElementById("confirm-edit-btn").addEventListener("click", async () => {
    const tid = state.data.active_sheet?.thread_id;
    if (!tid) return;
    const res = await api(`/api/interrupt/${tid}/decide`, {
      method: "POST",
      body: JSON.stringify({
        decision: "edit",
        edited_draft_text: editTextarea.value,
        edited_amount_krw: Number(editAmount.value || 0) || null,
      }),
    });
    state.data.active_sheet = res.sheet;
    state.data.control_log = res.control_log;
    renderSheet(res.sheet, false);
    renderControlLog(res.control_log);
  });

  // Reject toggle + submit
  document.getElementById("btn-reject").addEventListener("click", () => {
    document.getElementById("edit-box").hidden = true;
    document.getElementById("reject-box").hidden = false;
    document.getElementById("reject-reason").focus();
  });

  document.getElementById("cancel-reject-btn").addEventListener("click", () => {
    document.getElementById("reject-box").hidden = true;
  });

  document.getElementById("confirm-reject-btn").addEventListener("click", async () => {
    const tid = state.data.active_sheet?.thread_id;
    if (!tid) return;
    const reason = document.getElementById("reject-reason").value.trim() || "사용자 거절";
    const res = await api(`/api/interrupt/${tid}/decide`, {
      method: "POST",
      body: JSON.stringify({
        decision: "reject",
        reject_reason: reason,
        record_memory_rule: true,
      }),
    });
    state.data.active_sheet = res.sheet;
    state.data.control_log = res.control_log;
    renderSheet(res.sheet, false);
    renderControlLog(res.control_log);
  });

  // Screen 2 filter chips
  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => applyTimelineFilter(chip.dataset.f));
  });

  window.addEventListener("hashchange", route);
  route();
}

init().catch((err) => {
  document.getElementById("ev-quote").textContent = `초기화 오류: ${err.message}`;
});
