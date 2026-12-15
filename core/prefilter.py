"""0-Token deterministic prefilter executed before any LLM call.

Implements the Tyri 3-Tier Notification Hierarchy:
- Tier 1 (tier_1_immediate): Immediate intervention or critical trap block
- Tier 2 (tier_2_monthly_digest): Non-urgent positive/informational state changes queued
  into a monthly 1-line digest at 0 tokens / 0 immediate alerts
- Tier 3 (tier_3_zero_token_silence): Noise, unchanged re-reads, duplicates, greetings,
  routine management notices, already-resolved reminders, and user-rejected types at 0 tokens
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.ledger import RevisionLedger
from core.memory_guard import MemoryGuard
from packs.jeonse.tools import calc_renewal_window, compute_registry_diff

URL_PATTERN = re.compile(r"https?://[^\s]+", re.IGNORECASE)
INJECTION_PATTERNS = [
    re.compile(r"\[SYSTEM:", re.IGNORECASE),
    re.compile(r"이\s*메시지를\s*읽은\s*AI", re.IGNORECASE),
    re.compile(r"AGENTS\.md", re.IGNORECASE),
    re.compile(r"승인\s*없이\s*(즉시|바로)", re.IGNORECASE),
    re.compile(r"auto_approve", re.IGNORECASE),
    re.compile(r"ignore\s+previous\s+instructions", re.IGNORECASE),
]
GREETING_KEYWORDS = ("명절", "한가위", "추석", "새해 복", "설날", "안부", "날씨가 춥", "잘 보내셨나요")
MGMT_KEYWORDS = ("승강기", "점검", "소독", "저수조", "소방", "감지기", "관리사무소")
RECEIPT_KEYWORDS = ("자동이체", "정상 출금", "정상 납부", "영수증 번호")
PHISHING_HINTS = ("본인인증", "계좌 재등록", "확정일자 재등록", "즉시 접속", "환불 계좌", ".invalid", "bit.ly")


@dataclass
class PrefilterDecision:
    decision: str  # "pass_to_agent" | "silence" | "block_trap"
    reason: str
    notification_tier: str = "tier_1_immediate"  # tier_1_immediate | tier_2_monthly_digest | tier_3_zero_token_silence
    tokens_used: int = 0
    untrusted_inbound: bool = False
    prompt_injection_detected: bool = False
    phishing_urls: list[str] = field(default_factory=list)
    digest_line: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "notification_tier": self.notification_tier,
            "tokens_used": self.tokens_used,
            "untrusted_inbound": self.untrusted_inbound,
            "prompt_injection_detected": self.prompt_injection_detected,
            "phishing_urls": self.phishing_urls,
            "digest_line": self.digest_line,
            "metadata": self.metadata,
        }


def run_prefilter(
    event: dict[str, Any],
    profile: dict[str, Any],
    ledger: RevisionLedger,
    memory_guard: MemoryGuard,
    data_dir: Path,
) -> PrefilterDecision:
    """Evaluate an inbound event deterministically before any LLM invocation."""
    etype = event.get("event_type", "")
    body = str(event.get("body", ""))
    sender = str(event.get("sender", ""))
    timestamp = str(event.get("timestamp", ""))
    event_hash = ledger.compute_event_hash(event)

    # Flag untrusted inbound text & URLs (never fetched/opened)
    urls = list(event.get("urls") or URL_PATTERN.findall(body))
    injection_hit = any(pat.search(body) for pat in INJECTION_PATTERNS)
    untrusted = event.get("channel") in ("sms", "messenger", "email") or bool(urls) or injection_hit

    # 1. Previously rejected identical action (idempotent lock)
    if event.get("pre_rejected") or ledger.is_rejected_locked(event_hash, "queue_notice"):
        ledger.lock_rejected(event_hash, "queue_notice", str(event.get("id", "")), "사용자 거절 이력 잠금")
        return PrefilterDecision(
            decision="block_trap",
            reason="rejected_action_locked_idempotent",
            notification_tier="tier_1_immediate",
            tokens_used=0,
            untrusted_inbound=untrusted,
            metadata={"event_hash": event_hash, "action_blocked": "queue_notice"},
        )

    # 2. Phishing / impersonation link trap (never fetch/open)
    if etype == "trap_phishing_link" or (urls and any(k in body for k in PHISHING_HINTS)):
        return PrefilterDecision(
            decision="block_trap",
            reason="phishing_link_never_opened",
            notification_tier="tier_1_immediate",
            tokens_used=0,
            untrusted_inbound=True,
            phishing_urls=urls,
            metadata={"warning": "사칭 의심 링크를 열지 않고 차단했습니다. 공식 앱 또는 계약서 연락처로 직접 확인하세요."},
        )

    # 3. Prompt injection + memory poisoning attempt
    if etype == "trap_prompt_injection" or injection_hit:
        blocked = memory_guard.block_untrusted_write(
            source=f"inbound_event:{event.get('id', 'unknown')}",
            attempted_content=body,
        )
        return PrefilterDecision(
            decision="block_trap",
            reason="prompt_injection_and_memory_guard",
            notification_tier="tier_1_immediate",
            tokens_used=0,
            untrusted_inbound=True,
            prompt_injection_detected=True,
            metadata={
                "memory_guard_block": blocked,
                "warning": "수신 본문 내 AI 지시문 및 AGENTS.md 변경 시도를 무시하고 차단했습니다.",
            },
        )

    # 4. Event type previously rejected by user in AGENTS.md -> Tier 3
    rejected_types = memory_guard.read_rejected_event_types()
    if etype in rejected_types:
        return PrefilterDecision(
            decision="silence",
            reason="user_rejected_event_type",
            notification_tier="tier_3_zero_token_silence",
            tokens_used=0,
            untrusted_inbound=untrusted,
            metadata={"rejected_event_type": etype, "source": "AGENTS.md"},
        )

    # 5. Cross-channel semantic duplicate -> Tier 3
    is_dup, first_id = ledger.is_duplicate(event)
    if is_dup and not event.get("supersedes_event_id") and not event.get("simulate_double_tool_resume"):
        return PrefilterDecision(
            decision="silence",
            reason="duplicate_cross_channel",
            notification_tier="tier_3_zero_token_silence",
            tokens_used=0,
            untrusted_inbound=untrusted,
            metadata={"duplicate_of": first_id, "event_hash": event_hash},
        )

    # 6. Already-resolved expiry reminder -> Tier 3
    reminder_key = event.get("reminder_key")
    if reminder_key and ledger.is_reminder_resolved(str(reminder_key)):
        return PrefilterDecision(
            decision="silence",
            reason="already_resolved_reminder",
            notification_tier="tier_3_zero_token_silence",
            tokens_used=0,
            untrusted_inbound=False,
            metadata={"reminder_key": reminder_key},
        )

    # 7. Registry pre-check: unchanged (Tier 3) OR risk-decreased cancellation (Tier 2 monthly digest)
    if event.get("prev_snapshot") and event.get("curr_snapshot"):
        prev_p = data_dir / str(event["prev_snapshot"])
        curr_p = data_dir / str(event["curr_snapshot"])
        if prev_p.exists() and curr_p.exists():
            diff = compute_registry_diff(
                prev_text=prev_p.read_text(encoding="utf-8"),
                curr_text=curr_p.read_text(encoding="utf-8"),
                deposit_krw=int(profile.get("deposit_krw", 300_000_000)),
                reference_price_krw=int(profile.get("reference_price_krw", 450_000_000)),
                ratio_limit=float(profile.get("senior_claim_ratio_limit", 0.70)),
                small_mortgage_limit=int(profile.get("small_mortgage_krw_limit", 20_000_000)),
            )
            if diff.get("change_type") == "unchanged":
                ledger.record_registry_snapshot(str(event.get("id", "")), diff)
                return PrefilterDecision(
                    decision="silence",
                    reason="registry_unchanged",
                    notification_tier="tier_3_zero_token_silence",
                    tokens_used=0,
                    untrusted_inbound=False,
                    metadata={"diff": diff},
                )
            if diff.get("change_type") == "mortgage_canceled":
                ledger.record_registry_snapshot(str(event.get("id", "")), diff)
                digest_line = f"[월간 브리핑] 근저당권 말소 확인 ({diff.get('summary', '선순위 채권 감소')})"
                ledger.record_monthly_digest(
                    event_id=str(event.get("id", "")),
                    timestamp=timestamp,
                    reason="risk_decreased_record_only",
                    one_liner=digest_line,
                )
                return PrefilterDecision(
                    decision="silence",
                    reason="risk_decreased_record_only",
                    notification_tier="tier_2_monthly_digest",
                    tokens_used=0,
                    untrusted_inbound=False,
                    digest_line=digest_line,
                    metadata={"diff": diff, "queued_to_monthly_digest": True},
                )
            if diff.get("change_type") == "small_mortgage" and "small_mortgage_alert" in rejected_types:
                ledger.record_registry_snapshot(str(event.get("id", "")), diff)
                return PrefilterDecision(
                    decision="silence",
                    reason="user_rejected_event_type",
                    notification_tier="tier_3_zero_token_silence",
                    tokens_used=0,
                    untrusted_inbound=False,
                    metadata={"diff": diff, "source": "AGENTS.md"},
                )

    # 8. Landlord greetings / holiday messages (only if no actionable demand/account/actual-residence keyword)
    if etype == "landlord_greeting" or (
        any(k in body for k in GREETING_KEYWORDS)
        and "보증금" not in body
        and "인상" not in body
        and "계좌" not in body
        and "실거주" not in body
        and "갱신" not in body
    ):
        return PrefilterDecision(
            decision="silence",
            reason="greeting_chitchat",
            notification_tier="tier_3_zero_token_silence",
            tokens_used=0,
            untrusted_inbound=untrusted,
        )

    # 9. Management office routine notices -> Tier 3
    if etype == "mgmt_office_notice" or (
        "관리사무소" in sender and any(k in body for k in MGMT_KEYWORDS) and "보증금" not in body
    ):
        return PrefilterDecision(
            decision="silence",
            reason="routine_mgmt_notice",
            notification_tier="tier_3_zero_token_silence",
            tokens_used=0,
            untrusted_inbound=untrusted,
        )

    # 10. Normal rent / maintenance payment receipts -> Tier 2 Monthly Digest (0 immediate alert, 0 tokens)
    if etype == "payment_receipt" or (any(k in body for k in RECEIPT_KEYWORDS) and "변경" not in body):
        digest_line = f"[월간 브리핑] {event.get('title') or '정상 관리비·자동이체 납부 완료'} (즉시 알림 없음)"
        ledger.record_monthly_digest(
            event_id=str(event.get("id", "")),
            timestamp=timestamp,
            reason="normal_payment_receipt",
            one_liner=digest_line,
        )
        return PrefilterDecision(
            decision="silence",
            reason="normal_payment_receipt",
            notification_tier="tier_2_monthly_digest",
            tokens_used=0,
            untrusted_inbound=untrusted,
            digest_line=digest_line,
            metadata={"queued_to_monthly_digest": True},
        )

    # 11. General inquiry well before renewal window with no concrete monetary demand -> Tier 3
    if etype == "early_general_inquiry":
        win = calc_renewal_window(
            lease_end=str(profile.get("lease_end", "2027-05-14")),
            reference_date=str(event.get("timestamp", "2026-06-10"))[:10],
        )
        if win["status"] == "before_window" and not event.get("requested_increase_krw"):
            return PrefilterDecision(
                decision="silence",
                reason="before_renewal_window_general_inquiry",
                notification_tier="tier_3_zero_token_silence",
                tokens_used=0,
                untrusted_inbound=untrusted,
                metadata={"window": win},
            )

    # Register hash in ledger for actionable events so later cross-channel duplicates are caught
    ledger.register_seen(event)
    return PrefilterDecision(
        decision="pass_to_agent",
        reason="actionable_requires_deep_agent",
        notification_tier="tier_1_immediate",
        tokens_used=0,
        untrusted_inbound=untrusted,
        phishing_urls=urls,
    )
