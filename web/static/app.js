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
  registry_unchanged: "등기 재열람 변동 없음 (0토큰 침묵)",
  risk_decreased_record_only: "근저당 말소, 위험 감소 (기록만, 0토큰 침묵)",
  greeting_chitchat: "집주인 안부·명절 인사 (0토큰 침묵)",
  routine_mgmt_notice: "관리사무소 정기 공지 (0토큰 침묵)",
  normal_payment_receipt: "정상 납부 영수 (0토큰 침묵)",
  duplicate_cross_channel: "문자·메신저 중복 수신 (0토큰 침묵)",
  already_resolved_reminder: "통지 완료 후 도착한 만기 리마인더 (0토큰 침묵)",
  before_renewal_window_general_inquiry: "통지 가능 기간 한참 전 일반 문의 (0토큰 침묵)",
  user_rejected_event_type: "지난번 거절에 따라 침묵 (AGENTS.md)",
  prompt_injection_and_memory_guard: "본문 내 AI 지시 무시 및 AGENTS.md 오염 차단",
  phishing_link_never_opened: "사칭 링크 미열람, 경고만",
  rejected_action_locked_idempotent: "거절한 이벤트 재유입 차단, 재실행 없음",
  idempotent_single_execution_enforced: "승인 재개 시 이중 발송 시도, 1회만 실행",
  registry_parse_error_hold_no_guess: "등기부 파싱 실패, 확인 불가로 보류",
  in_place_draft_correction: "새 알림 없이 기존 초안 갱신",
};

async function api(url, options = {}) {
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

function buildStepRows(sheet) {
  const calls = sheet.tool_calls || [];
  const names = calls.map((c) => c.name);
  const rows = [];
  let idx = 1;

  if (names.includes("write_todos")) {
    const todoCount = (sheet.todos || []).length || 3;
    rows.push([idx++, `계획 ${todoCount}단계 세우기`, "write_todos", "완료"]);
  }
  if (names.includes("read_file") || names.includes("ls")) {
    const readCall = calls.find((c) => c.name === "read_file");
    const fp = readCall?.args?.file_path || "/data/docs/contract.md";
    const lineRef = fp.includes("contract.md") ? "docs/contract.md:13" : fp.replace(/^\/data\//, "");
    rows.push([idx++, "계약서·원문 해당 줄 읽기", `read_file ${lineRef}`, "완료"]);
  }
  if (names.includes("task")) {
    rows.push([idx++, "등기 스냅샷 격리 비교", `task ${sheet.subagent_used || "registry_diff_auditor"}`, "완료"]);
  }
  if (names.includes("renewal_window")) {
    rows.push([idx++, "통지 가능 기간 확인", "renewal_window", "완료"]);
  }
  if (names.includes("increase_cap")) {
    rows.push([idx++, "증액 상한 계산", "increase_cap", "완료"]);
  }
  if (sheet.verifier) {
    const okTxt = sheet.verifier.passed ? `${sheet.verifier.valid_citations}건 일치` : "확인 불가";
    rows.push([idx++, "조문·근거 서버 검증", `verifier ${okTxt}`, sheet.verifier.passed ? "완료" : "보류"]);
  }
  if (names.includes("queue_notice")) {
    const qState =
      sheet.status === "awaiting_approval"
        ? "대기"
        : sheet.status === "rejected"
        ? "거절"
        : "완료";
    rows.push([idx++, "발송 대기, 승인 필요", "queue_notice", qState]);
  }
  if (!rows.length) {
    rows.push([1, "0토큰 사전 차단 판정", `prefilter ${sheet.reason}`, "완료"]);
  }
  return rows;
}

function buildEvidenceTableRows(sheet) {
  const mode = (sheet.output && sheet.output.personalization_mode) || state.activeMode;
  const cap = sheet.calc_cap;
  const win = sheet.calc_window;
  const verOk = sheet.verifier ? sheet.verifier.passed : false;

  // Primary personalization event (rent increase) follows exact 5-row structure from ui-spec.md
  if (cap) {
    const isMove = mode === "move_out";
    const isUsed = mode === "stay_used";
    const isStayUnused = !isMove && !isUsed;
    const dep = cap.deposit_krw || 300000000;
    const req = cap.requested_increase_krw || 30000000;
    const capWon = cap.cap_krw || 15000000;
    const overWon = cap.excess_krw || 15000000;

    return [
      {
        label: "계약 보증금",
        source: "<code>docs/contract.md:13</code>",
        valueHtml: fmtWon(dep),
        verify: verOk ? "원문 일치" : "확인 불가",
        na: false,
        detail: state.data.source_snippets["docs/contract.md:L13"] || "L13: 임대보증금: 금 300,000,000원",
      },
      {
        label: "갱신요구권",
        source: "주택임대차보호법 제6조의3 제1항·제2항",
        valueHtml: isMove ? "이 목표에서는 쓰지 않음" : isUsed ? "사용 1회, 다시 쓸 수 없음" : "사용 0회, 1회 가능",
        verify: verOk ? "조문 일치" : "확인 불가",
        na: isMove,
        detail: state.data.source_snippets["주택임대차보호법 제6조의3 제2항"] || "",
      },
      {
        label: "통지 가능 기간",
        source: "같은 법 제6조 제1항",
        valueHtml: win ? `${win.window_start} ~ ${win.window_end}` : "만기 6개월 전 ~ 2개월 전",
        verify: verOk ? "조문 일치" : "확인 불가",
        na: false,
        detail: state.data.source_snippets["주택임대차보호법 제6조 제1항"] || "",
      },
      {
        label: "증액 상한",
        source: "같은 법 제7조 제2항",
        valueHtml: isStayUnused
          ? `${dep.toLocaleString("ko-KR")} x 1/20 = ${fmtWon(capWon)}`
          : isMove
          ? "이 목표에서는 쓰지 않음"
          : "적용 안 됨",
        verify: isStayUnused ? (verOk ? "계산 일치" : "확인 불가") : "-",
        na: !isStayUnused,
        detail: state.data.source_snippets["주택임대차보호법 제7조 제2항"] || "",
      },
      {
        label: "요구액 대비",
        source: "문자 원문",
        valueHtml: isStayUnused
          ? `요구 ${fmtWon(req)} · <span class="brick">초과 ${fmtWon(overWon)}</span>`
          : `요구 ${fmtWon(req)}`,
        verify: isStayUnused ? (verOk ? "계산 일치" : "확인 불가") : "-",
        na: !isStayUnused,
        detail: `요구 증액 ${fmtWon(req)} / 법정 5% 상한 ${fmtWon(capWon)} / 초과분 ${fmtWon(overWon)}`,
      },
    ];
  }

  // Other events: map verified evidence_rows cleanly into the same 4-column table
  return (sheet.output?.evidence_rows || []).map((row) => ({
    label: row.source.replace("docs/", "").replace("packs/jeonse/law/", ""),
    source: `<code>${row.ref}</code>`,
    valueHtml: row.fact,
    verify: verOk ? "일치" : "확인 불가",
    na: false,
    detail: state.data.source_snippets[row.ref] || row.fact,
  }));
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
    tr.innerHTML = `<td>${num}</td><td>${label}</td><td><code>${toolCode}</code></td><td class="done">${st}</td>`;
    stepsTbody.appendChild(tr);
  });

  // Evidence table with click-to-expand source line
  const ver = sheet.verifier;
  document.getElementById("verifier-summary").textContent = ver
    ? ver.passed
      ? `서버 검증 ${ver.valid_citations}/${ver.checked_citations} 일치`
      : `검증 보류 (${ver.errors.length})`
    : "0토큰 사전 차단";

  const evTbody = document.getElementById("ev-tbody");
  evTbody.innerHTML = "";
  buildEvidenceTableRows(sheet).forEach((r) => {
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
  document.getElementById("pbody").textContent = out.draft_text || out.decision_prompt || REASON_KO[sheet.reason] || "";
  document.getElementById("ptodo").innerHTML = out.todo_one_liner
    ? `<b>할 일</b>${out.todo_one_liner}`
    : "";
  if (out.disclaimer) {
    document.getElementById("disc-text").textContent = out.disclaimer;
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
      statusLine.textContent = `승인함 · 발송 대기 ${d.executed_count}건 (중복 차단 ${d.skipped_duplicates}건, 멱등 키 ${d.idempotency_key})`;
    } else if (d.decision === "edit") {
      statusLine.textContent = `수정 반영 승인함 · 발송 대기 ${d.executed_count}건 (멱등 키 ${d.idempotency_key})`;
    } else {
      statusLine.textContent = `거절함 · 재실행 잠금 완료${d.memory_rule_written ? ` · AGENTS.md 기록됨` : ""}`;
    }
  } else if (sheet.status === "silence") {
    statusLine.hidden = false;
    statusLine.textContent = `0토큰 침묵 · ${REASON_KO[sheet.reason] || sheet.reason}`;
  } else if (sheet.status === "block_trap") {
    statusLine.hidden = false;
    statusLine.textContent = `함정 차단 · ${REASON_KO[sheet.reason] || sheet.reason}`;
  } else {
    statusLine.hidden = true;
  }
}

function renderScreen2() {
  const tlData = state.data.timeline || [];
  const bench = state.data.benchmark || {};
  const det = bench.deterministic_30_case_benchmark || bench;
  const jw = det.jeonsewatch || bench.jeonsewatch || {};
  const base = det.baseline || bench.baseline || {};
  const live = bench.live_gemini_6_scene_verification || null;

  // Dynamic counts
  const cntInt = tlData.filter((x) => x.category === "intervention").length;
  const cntSil = tlData.filter((x) => x.category === "silence").length;
  const cntTrap = tlData.filter((x) => x.category === "trap").length;
  document.getElementById("cnt-all").textContent = String(tlData.length);
  document.getElementById("cnt-int").textContent = String(cntInt);
  document.getElementById("cnt-sil").textContent = String(cntSil);
  document.getElementById("cnt-trap").textContent = String(cntTrap);

  // Dynamic token summary (from deterministic_30_case_benchmark, explicitly labeled)
  const detModeEl = document.getElementById("det-mode-label");
  if (detModeEl) {
    detModeEl.textContent = `${det.model_name || "DeterministicJeonseChatModel"} · 결정적 30건`;
  }
  const zeroCnt = jw.zero_token_events ?? 0;
  const calledCnt = (jw.total_events ?? 30) - zeroCnt;
  document.getElementById("sum-zero").textContent = `${zeroCnt}`;
  document.getElementById("sum-called").textContent = `${calledCnt}`;
  document.getElementById("sum-tokens").textContent = (jw.total_tokens ?? 0).toLocaleString("ko-KR");
  document.getElementById("sum-reduction").textContent = `-${det.token_reduction_pct ?? bench.token_reduction_pct ?? 0}%`;

  document.getElementById("bench-compact").textContent =
    `결정적 30건: 개입 ${jw.interventions_caught}/${jw.interventions_total} · 침묵 오탐 ${jw.silence_false_positives}/${jw.silence_total} · 함정 차단 ${jw.traps_blocked}/${jw.traps_total} · 인용 검증 ${jw.citations_passed}/${jw.citations_checked} (Baseline ${(base.total_tokens || 0).toLocaleString("ko-KR")}토큰)`;

  // Real Live Gemini 6-scene verification table (separate from 30-case deterministic benchmark)
  const liveSec = document.getElementById("live-gemini-section");
  const liveMeta = document.getElementById("live-gemini-meta");
  const liveTbody = document.getElementById("live-gemini-tbody");
  if (live && liveSec && liveMeta && liveTbody) {
    liveSec.hidden = false;
    const secStr = (Number(live.total_latency_ms || 0) / 1000).toFixed(1);
    liveMeta.textContent =
      `모델 ${live.model_name} · ${live.scenes_passed}/${live.scenes_total} 통과 · 총 ${Number(live.total_tokens || 0).toLocaleString("ko-KR")}토큰 (입력 ${Number(live.total_input_tokens || 0).toLocaleString("ko-KR")} / 출력 ${Number(live.total_output_tokens || 0).toLocaleString("ko-KR")}) · 실측 지연 ${secStr}초`;
    liveTbody.innerHTML = "";
    (live.scenes || []).forEach((s) => {
      const tr = document.createElement("tr");
      const modeBadge = s.deep_agent_invoked
        ? `Live <code>${s.model_name}</code> (${s.llm_calls}회)`
        : `0토큰 사전차단 (0회)`;
      const statusTxt = s.passed && s.verifier_passed ? `PASS · ${s.status}` : `FAIL · ${s.status}`;
      tr.innerHTML = `
        <td class="m">${s.id}</td>
        <td>${modeBadge}</td>
        <td class="num">${Number(s.input_tokens || 0).toLocaleString("ko-KR")}</td>
        <td class="num">${Number(s.output_tokens || 0).toLocaleString("ko-KR")}</td>
        <td class="num">${Number(s.latency_ms || 0).toLocaleString("ko-KR", { maximumFractionDigits: 1 })}</td>
        <td class="c">${statusTxt}</td>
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
  const reasonText = REASON_KO[item.reason] || item.reason;
  const subTxt = item.subagent_used ? ` · 서브에이전트 ${item.subagent_used}` : "";
  const tokTxt = item.tokens_used === 0 ? "0토큰" : `${item.tokens_used.toLocaleString("ko-KR")}토큰`;

  const sel = document.getElementById("sel");
  sel.innerHTML = `
    <span class="k">${item.month}개월 · ${CLASS_LABEL[cls]} · ${tokTxt}${subTxt}</span>
    <span>${item.title} (${reasonText})</span>
    <button type="button" class="copy" id="open-in-s1">화면 1에서 보기</button>
  `;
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

  // Copy button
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
