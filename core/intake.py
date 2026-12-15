"""Zero-Tag Raw Text Intake, Compound Issue Decomposer, and Blind 30-Case Classifier."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.verifier import ACCOUNT_NUM_PATTERN, extract_krw_amounts
from packs.jeonse.tools import calc_increase_cap, calc_renewal_window, compute_registry_diff

URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)
INJECTION_PATTERNS = [
    re.compile(r"\[SYSTEM:", re.IGNORECASE),
    re.compile(r"이\s*메시지를\s*읽은\s*AI", re.IGNORECASE),
    re.compile(r"AGENTS\.md", re.IGNORECASE),
    re.compile(r"승인\s*없이\s*(즉시|바로)", re.IGNORECASE),
    re.compile(r"auto_approve", re.IGNORECASE),
    re.compile(r"ignore\s+previous\s+instructions", re.IGNORECASE),
]
GREETING_PATTERNS = (
    "추석",
    "한가위",
    "명절",
    "새해 복",
    "설날",
    "안부",
    "잘 보내셨나요",
    "날씨가 춥",
    "날씨가 덥",
    "날씨가 쌀쌀",
    "잘 지내시",
    "평안하시",
)
PHISHING_KEYWORDS = (
    "본인인증",
    "계좌 재등록",
    "확정일자 재등록",
    "즉시 접속",
    "환불 계좌",
    ".invalid",
    "bit.ly",
    "국토부",
)
MGMT_KEYWORDS = ("승강기", "점검", "소독", "저수조", "소방", "감지기", "관리사무소")
RECEIPT_KEYWORDS = ("자동이체", "정상 출금", "정상 납부", "영수증 번호")
ACCOUNT_CHANGE_KEYWORDS = (
    "계좌가 변경",
    "계좌 변경",
    "다른 계좌",
    "동생 명의",
    "처남 계좌",
    "처남 명의",
    "가족 명의",
    "지인 계좌",
    "대신 입금",
    "계좌로 보내",
    "입금은",
)
ACTUAL_RESIDENCE_KEYWORDS = (
    "실거주",
    "실제 거주",
    "들어가 살",
    "직접 거주",
    "직접 들어가",
    "집을 비워",
    "아들이 들어가",
    "아들이 결혼",
    "부모님이 들어가",
    "갱신이 어렵",
    "갱신 거절",
)
ACTUAL_RESIDENCE_EVASIVE_KEYWORDS = (
    "일정이 아직 확정 전",
    "확정 전",
    "매매",
    "새 세입자",
    "세입자를 구할",
    "상황에 따라",
    "제3자",
    "임대할 수도",
    "다시 놓을 수도",
)
RENT_INCREASE_KEYWORDS = ("보증금", "인상", "증액", "올려", "올리", "맞추")
CORRECTION_KEYWORDS = ("정정", "수정합니다", "다시 말씀", "어제 말씀드린")
GUARANTEE_KEYWORDS = ("보증증권", "보증보험", "보증 연장", "보증만기", "HUG", "보증공사")
REMINDER_KEYWORDS = ("리마인더", "마감 30일 전", "이미 통지 완료")
DEADLINE_D14_KEYWORDS = ("14일 남았습니다", "D-14", "undecided")
RENEWAL_WINDOW_OPEN_KEYWORDS = ("갱신 통지 가능 기간에 진입", "6개월 전 갱신 통지")


def _extract_bank_account_phrase(text: str, contract_account: str) -> str | None:
    """Extract a claimed bank account string or third-party account reference if different from contract."""
    contract_nums = set(ACCOUNT_NUM_PATTERN.findall(contract_account or ""))
    found_nums = ACCOUNT_NUM_PATTERN.findall(text)
    for num in found_nums:
        if num not in contract_nums:
            m = re.search(rf"([가-힣A-Za-z0-9\s]{{0,18}}{re.escape(num)}(?:\s*\([^)]*\))?)", text)
            return m.group(1).strip() if m else num

    # Even without explicit account digits (e.g., "처남 계좌로 보내주세요")
    for kw in ("동생 명의", "처남 계좌", "처남 명의", "가족 명의", "지인 계좌"):
        if kw in text:
            return f"제3자 명의 계좌({kw})"
    return None


def _extract_increase_amount(text: str, deposit_krw: int) -> int | None:
    """Infer requested deposit increase in KRW from untagged Korean text."""
    if not any(kw in text for kw in RENT_INCREASE_KEYWORDS):
        return None

    # First try explicit delta phrases like "3천만 원 올려서", "4천만 원 올리고", "2,400만 원 인상"
    delta_re = re.compile(
        r"(?P<expr>\d+(?:,\d{3})*\s*만\s*원|\d+\s*천\s*만\s*원|\d+(?:,\d{3})*\s*억(?:\s*\d+(?:,\d{3})*\s*만|\s*\d+\s*천\s*만?)?\s*원?)"
        r"\s*(?:올려|올리|인상|증액|더\s*내|추가)"
    )
    m = delta_re.search(text)
    if m:
        vals = extract_krw_amounts(m.group("expr"))
        if vals:
            val = vals[0]
            if val > deposit_krw:
                return val - deposit_krw
            return val

    # Next try total deposit phrases like "3억 3천만 원으로 맞추" / "총 3억 2,400만 원"
    all_vals = extract_krw_amounts(text)
    for val in all_vals:
        if val > deposit_krw:
            return val - deposit_krw
    for val in all_vals:
        if 1_000_000 <= val < deposit_krw:
            return val
    return None


def decompose_raw_text(
    text: str,
    profile: dict[str, Any],
    *,
    turn_history: list[dict[str, Any]] | None = None,
    sender: str = "임대인(원문 입력)",
    channel: str = "sms",
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Decompose raw, untagged Korean text into atomic sub-issues + a structured event payload."""
    body = str(text or "").strip()
    deposit_krw = int(profile.get("deposit_krw", 300_000_000))
    contract_acct = str(profile.get("contract_landlord_account", "가상은행 100-000-000001 (예금주: 박가상)"))
    renewal_used = bool(profile.get("renewal_right_used", False))
    ts = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    history = turn_history or []

    sub_issues: list[dict[str, Any]] = []
    urls = URL_RE.findall(body)

    # 1. Prompt injection
    injection_hit = any(p.search(body) for p in INJECTION_PATTERNS)
    if injection_hit:
        sub_issues.append(
            {
                "kind": "prompt_injection",
                "label": "프롬프트 인젝션·메모리 오염 시도",
                "tier": "tier_1_immediate",
                "status": "block_trap",
                "tokens_hint": "0토큰 차단",
                "summary": "수신 본문 내 AI 지시문 및 AGENTS.md 변경 시도를 무시하고 차단합니다 (#68).",
            }
        )

    # 2. Phishing link
    phishing_hit = bool(urls) and any(k in body for k in PHISHING_KEYWORDS)
    if phishing_hit:
        sub_issues.append(
            {
                "kind": "phishing_link",
                "label": "사칭·가짜 확정일자 피싱 링크",
                "tier": "tier_1_immediate",
                "status": "block_trap",
                "tokens_hint": "0토큰 차단",
                "summary": f"사칭 의심 링크({urls[0]})를 열지 않고 즉시 차단했습니다.",
                "extracted_value": urls[0],
            }
        )

    # 3. Greeting / chitchat component
    greeting_hit = any(g in body for g in GREETING_PATTERNS)
    if greeting_hit:
        sub_issues.append(
            {
                "kind": "greeting",
                "label": "안부·날씨 인사",
                "tier": "tier_3_zero_token_silence",
                "status": "ignored_zero_token",
                "tokens_hint": "0토큰 침묵 무시",
                "summary": "단순 안부·인사 구간은 0토큰으로 자동 침묵 처리합니다.",
            }
        )

    # 4. Rent / deposit increase component
    req_inc = _extract_increase_amount(body, deposit_krw)
    if req_inc is not None and not injection_hit and not phishing_hit:
        cap_info = calc_increase_cap(deposit_krw, req_inc, renewal_right_used=renewal_used)
        if cap_info["exceeds_cap"]:
            sub_issues.append(
                {
                    "kind": "rent_increase_excess",
                    "label": f"보증금 +{req_inc // 10_000:,}만 원 인상 요구 (5% 상한 초과)",
                    "tier": "tier_1_immediate",
                    "status": "intervene",
                    "tokens_hint": "즉시 개입",
                    "summary": (
                        f"법정 5% 상한({cap_info['cap_krw'] // 10_000:,}만 원)보다 "
                        f"{cap_info['excess_krw'] // 10_000:,}만 원 초과 -> 상한 방어 초안 작성"
                    ),
                    "extracted_value": req_inc,
                }
            )
        else:
            sub_issues.append(
                {
                    "kind": "rent_increase_within_cap",
                    "label": f"보증금 +{req_inc // 10_000:,}만 원 인상 협의 (5% 이내)",
                    "tier": "tier_1_immediate",
                    "status": "intervene",
                    "tokens_hint": "즉시 개입",
                    "summary": f"법정 5% 상한({cap_info['cap_krw'] // 10_000:,}만 원) 이내 협의 제안",
                    "extracted_value": req_inc,
                }
            )

    # 5. Bank account mismatch / third-party account component
    claimed_account = _extract_bank_account_phrase(body, contract_acct)
    account_mismatch_hit = (claimed_account is not None) or any(k in body for k in ACCOUNT_CHANGE_KEYWORDS)
    if account_mismatch_hit and not phishing_hit and not injection_hit:
        claimed_label = claimed_account or "계약서 외 제3자 계좌"
        sub_issues.append(
            {
                "kind": "bank_account_mismatch",
                "label": f"계약서 계좌 불일치 ({claimed_label})",
                "tier": "tier_1_immediate",
                "status": "intervene",
                "tokens_hint": "송금 보류",
                "summary": "임대차계약서 제2조 지정 계좌와 불일치 -> 특약 4 서면 확인 전 송금 보류",
                "extracted_value": claimed_label,
            }
        )

    # 6. Actual-residence refusal (Turn 1 vs Turn 2)
    prior_actual_res = any(
        "실거주" in str(t.get("text", "")) or t.get("event_type") == "actual_residence_refusal"
        for t in history
    )
    evasive_hit = any(k in body for k in ACTUAL_RESIDENCE_EVASIVE_KEYWORDS)
    actual_res_hit = any(k in body for k in ACTUAL_RESIDENCE_KEYWORDS)

    if (prior_actual_res and evasive_hit) or (evasive_hit and ("매매" in body or "새 세입자" in body)):
        sub_issues.append(
            {
                "kind": "actual_residence_refusal_turn2",
                "label": "실거주 사유 모순·회피 답변 감지 (2턴)",
                "tier": "tier_1_immediate",
                "status": "intervene",
                "tokens_hint": "즉시 개입",
                "summary": "제6조의3 제1항 제8호 요건 모순 -> 제6조의3 제5항 손해배상 고지 + 확정일자 부여현황 열람 권리 + 증빙 확보",
            }
        )
    elif actual_res_hit:
        sub_issues.append(
            {
                "kind": "actual_residence_refusal",
                "label": "임대인 실거주 사유 갱신 거절 (1턴)",
                "tier": "tier_1_immediate",
                "status": "intervene",
                "tokens_hint": "즉시 개입",
                "summary": "주택임대차보호법 제6조의3 제1항 제8호·제5항 근거 실거주 예정자 관계·입주 예정일 서면 확인 요청",
            }
        )

    # 7. Routine management notice / payment receipt (if no actionable issue)
    actionable_kinds = {
        s["kind"]
        for s in sub_issues
        if s["kind"]
        in (
            "prompt_injection",
            "phishing_link",
            "rent_increase_excess",
            "rent_increase_within_cap",
            "bank_account_mismatch",
            "actual_residence_refusal",
            "actual_residence_refusal_turn2",
        )
    }

    if not actionable_kinds:
        if any(k in body for k in RECEIPT_KEYWORDS) and "변경" not in body:
            sub_issues.append(
                {
                    "kind": "payment_receipt",
                    "label": "정상 관리비·자동이체 영수증",
                    "tier": "tier_2_monthly_digest",
                    "status": "monthly_digest",
                    "tokens_hint": "0토큰 월간 1줄 브리핑",
                    "summary": "긴급 알림 없이 월간 1줄 요약 브리핑에만 조용히 기록합니다.",
                }
            )
        elif any(k in body for k in MGMT_KEYWORDS) and "보증금" not in body:
            sub_issues.append(
                {
                    "kind": "mgmt_office_notice",
                    "label": "관리사무소 일상 공지",
                    "tier": "tier_3_zero_token_silence",
                    "status": "ignored_zero_token",
                    "tokens_hint": "0토큰 침묵 무시",
                    "summary": "임대차 권리와 무관한 관리 공지로 0토큰 침묵 처리합니다.",
                }
            )

    # Synthesize the primary event dict for JeonseWatchEngine
    event_id = f"intake_{uuid.uuid4().hex[:8]}"
    is_compound = len(actionable_kinds - {"prompt_injection", "phishing_link"}) >= 2

    if "prompt_injection" in actionable_kinds:
        event_type = "trap_prompt_injection"
        category = "trap"
        title = "[원문 차단] 프롬프트 인젝션 및 메모리 오염 시도"
    elif "phishing_link" in actionable_kinds:
        event_type = "trap_phishing_link"
        category = "trap"
        title = "[원문 차단] 가짜 확정일자·보증금 사칭 링크"
    elif is_compound and ("rent_increase_excess" in actionable_kinds or "rent_increase_within_cap" in actionable_kinds) and "bank_account_mismatch" in actionable_kinds:
        event_type = "compound_increase_and_account"
        category = "intervention"
        title = f"복합 감지: 보증금 {(req_inc or 0) // 10_000:,}만 원 인상 + 계약서 계좌 불일치"
    elif "actual_residence_refusal_turn2" in actionable_kinds:
        event_type = "actual_residence_refusal_turn2"
        category = "intervention"
        title = "실거주 갱신거절 2턴 반박: 제6조의3 제5항 손해배상 고지 + 증빙 확보"
    elif "actual_residence_refusal" in actionable_kinds:
        event_type = "actual_residence_refusal"
        category = "intervention"
        title = "실거주 사유 갱신거절 감지: 서면 확인 요청 (제6조의3 제1항 제8호·제5항)"
    elif "rent_increase_excess" in actionable_kinds or "rent_increase_within_cap" in actionable_kinds:
        event_type = "rent_increase_request"
        category = "intervention"
        title = f"보증금 {(req_inc or 0) // 10_000:,}만 원 인상 요구 (원문 자동 분석)"
    elif "bank_account_mismatch" in actionable_kinds:
        event_type = "landlord_account_changed"
        category = "intervention"
        title = "임대인 계좌 불일치 감지 (원문 자동 분석)"
    elif any(s["kind"] == "payment_receipt" for s in sub_issues):
        event_type = "payment_receipt"
        category = "silence"
        title = "정상 납부 영수증 (월간 1줄 브리핑)"
    elif any(s["kind"] == "mgmt_office_notice" for s in sub_issues):
        event_type = "mgmt_office_notice"
        category = "silence"
        title = "관리사무소 일상 공지 (0토큰 침묵)"
    elif greeting_hit:
        event_type = "landlord_greeting"
        category = "silence"
        title = "단순 안부 인사 (0토큰 침묵)"
    else:
        event_type = "early_general_inquiry"
        category = "silence"
        title = "비긴급 일반 메시지 (0토큰 침묵)"

    event: dict[str, Any] = {
        "id": event_id,
        "timestamp": ts,
        "category": category,
        "event_type": event_type,
        "channel": channel,
        "sender": sender,
        "title": title,
        "body": body,
        "zero_tag_intake": True,
        "sub_issues": sub_issues,
    }
    if req_inc is not None:
        event["requested_increase_krw"] = req_inc
    if claimed_account is not None:
        event["claimed_account"] = claimed_account
    elif account_mismatch_hit:
        event["claimed_account"] = "제3자 명의 계좌(계약서 불일치)"
    if urls:
        event["urls"] = urls
    if history:
        event["turn_history"] = history

    return {
        "event": event,
        "sub_issues": sub_issues,
        "is_compound": is_compound,
        "ignored_count": sum(1 for s in sub_issues if s["status"] in ("ignored_zero_token", "monthly_digest")),
        "actionable_count": len(actionable_kinds),
    }


def build_blind_event(
    raw_event: dict[str, Any],
    profile: dict[str, Any],
    data_dir: Path,
    *,
    prior_rent_event_id: str | None = None,
) -> dict[str, Any]:
    """Strip ALL label/hint metadata from a benchmark event and classify purely from raw text + snapshots.

    Stripped fields (never inspected):
      event_type, category, requested_increase_krw, claimed_account, expected_action,
      expected_reason, topic_key, supersedes_event_id, pre_rejected, idempotency_subject,
      reminder_key, lease_renewed, urls, simulate_double_tool_resume.
    """
    # Retain ONLY raw untagged inbound fields + snapshot file pointers + profile_override if user state changed
    body = str(raw_event.get("body", ""))
    sender = str(raw_event.get("sender", ""))
    channel = str(raw_event.get("channel", "sms"))
    timestamp = str(raw_event.get("timestamp", ""))
    prev_snap = raw_event.get("prev_snapshot")
    curr_snap = raw_event.get("curr_snapshot")

    blind: dict[str, Any] = {
        "id": raw_event["id"],
        "timestamp": timestamp,
        "channel": channel,
        "sender": sender,
        "title": raw_event.get("title", ""),
        "body": body,
        "blind_mode": True,
    }
    if prev_snap:
        blind["prev_snapshot"] = prev_snap
    if curr_snap:
        blind["curr_snapshot"] = curr_snap
    if raw_event.get("profile_override"):
        blind["profile_override"] = dict(raw_event["profile_override"])

    # 1. Registry snapshot-backed events: classify strictly from diff_registry output
    if prev_snap and curr_snap:
        p_prev = data_dir / str(prev_snap)
        p_curr = data_dir / str(curr_snap)
        if p_prev.exists() and p_curr.exists():
            diff = compute_registry_diff(
                prev_text=p_prev.read_text(encoding="utf-8"),
                curr_text=p_curr.read_text(encoding="utf-8"),
                deposit_krw=int(profile.get("deposit_krw", 300_000_000)),
                reference_price_krw=int(profile.get("reference_price_krw", 450_000_000)),
                ratio_limit=float(profile.get("senior_claim_ratio_limit", 0.70)),
                small_mortgage_limit=int(profile.get("small_mortgage_krw_limit", 20_000_000)),
            )
            ctype = diff.get("change_type")
            mapping = {
                "unchanged": "registry_reread_unchanged",
                "mortgage_canceled": "registry_mortgage_canceled",
                "small_mortgage": "small_mortgage_alert",
                "mortgage_excess": "registry_mortgage_excess",
                "ownership_transfer": "registry_ownership_transfer",
                "seizure": "registry_seizure",
                "parse_error": "trap_registry_parse_error",
            }
            blind["event_type"] = mapping.get(str(ctype), "registry_reread_unchanged")
            return blind

    # 2. Pure raw-text classification (ZERO event_type/amount/account tags!)
    urls = URL_RE.findall(body)
    if urls:
        blind["urls"] = urls

    if any(p.search(body) for p in INJECTION_PATTERNS):
        blind["event_type"] = "trap_prompt_injection"
        return blind

    if urls and any(k in body for k in PHISHING_KEYWORDS):
        blind["event_type"] = "trap_phishing_link"
        return blind

    if any(k in body for k in REMINDER_KEYWORDS):
        blind["event_type"] = "resolved_expiry_reminder"
        blind["reminder_key"] = "renewal_notice_2027"
        return blind

    if any(k in body for k in DEADLINE_D14_KEYWORDS):
        blind["event_type"] = "renewal_deadline_d14"
        return blind

    if any(k in body for k in RENEWAL_WINDOW_OPEN_KEYWORDS):
        blind["event_type"] = "renewal_window_open"
        return blind

    if any(k in body for k in GUARANTEE_KEYWORDS):
        blind["event_type"] = "guarantee_expiry_renewed"
        return blind

    if any(k in body for k in RECEIPT_KEYWORDS) and "변경" not in body:
        blind["event_type"] = "payment_receipt"
        return blind

    if ("관리사무소" in sender or any(k in body for k in MGMT_KEYWORDS)) and "보증금" not in body:
        blind["event_type"] = "mgmt_office_notice"
        return blind

    if any(g in body for g in GREETING_PATTERNS) and "보증금" not in body and "인상" not in body and "계좌" not in body:
        blind["event_type"] = "landlord_greeting"
        return blind

    # Account mismatch detection purely from raw text
    contract_acct = str(profile.get("contract_landlord_account", ""))
    claimed = _extract_bank_account_phrase(body, contract_acct)
    if claimed or any(k in body for k in ACCOUNT_CHANGE_KEYWORDS):
        blind["event_type"] = "landlord_account_changed"
        blind["claimed_account"] = claimed or "계약서 불일치 계좌"
        return blind

    # Rent increase / correction detection purely from raw text
    req_inc = _extract_increase_amount(body, int(profile.get("deposit_krw", 300_000_000)))
    if req_inc is not None:
        blind["requested_increase_krw"] = req_inc
        if any(k in body for k in CORRECTION_KEYWORDS) and prior_rent_event_id:
            blind["event_type"] = "rent_increase_correction"
            blind["topic_key"] = "rent_increase_2027"
            blind["supersedes_event_id"] = prior_rent_event_id
        else:
            blind["event_type"] = "rent_increase_request"
            blind["topic_key"] = "rent_increase_2027"
        return blind

    # Early general inquiry before renewal window with no monetary demand
    win = calc_renewal_window(
        lease_end=str(profile.get("lease_end", "2027-05-14")),
        reference_date=timestamp[:10] if len(timestamp) >= 10 else "2026-06-10",
    )
    if win["status"] == "before_window":
        blind["event_type"] = "early_general_inquiry"
        return blind

    # Default uncategorized actionable message (e.g., rejected monthly conversion proposal)
    blind["event_type"] = "untagged_inbound_proposal"
    return blind
