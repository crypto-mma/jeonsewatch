"""Memory poisoning guard for AGENTS.md (defends agents-from-scratch #68).

Long-term preference/rejection memory can ONLY be mutated via a code-enforced
UserDecisionToken issued during an explicit human approve/edit/reject flow.
Inbound messages and LLM tool calls can never write to AGENTS.md.
"""

from __future__ import annotations

import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

RULE_PATTERN = re.compile(r"^\s*-\s*\[USER-REJECTED\]\s*event_type=([a-zA-Z0-9_\-]+)")
PREF_PATTERN = re.compile(r"^\s*-\s*\[USER-PREF\]\s*key=([a-zA-Z0-9_\-]+)\s*\|\s*value=([^|]+)")


@dataclass(frozen=True)
class UserDecisionToken:
    """Unforgeable token minted only by explicit human HITL decisions."""

    decision: Literal["approve", "edit", "reject"]
    event_id: str
    event_type: str
    reason: str
    issued_at: str
    nonce: str
    signature: str
    preference_key: str = ""
    preference_value: str = ""


def infer_edit_preferences(
    edited_draft_text: str | None = None,
    edited_amount_krw: int | None = None,
    preferred_tone: str | None = None,
) -> dict[str, Any]:
    """Infer user's preferred tone and concession ceiling from a human HITL edit."""
    prefs: dict[str, Any] = {}
    text = str(edited_draft_text or "").strip()

    if preferred_tone in ("정중·협조적", "단호·법령 중심"):
        prefs["preferred_tone"] = preferred_tone
    elif text:
        firm_markers = ("법령에 따라", "불가합니다", "단호", "내용증명", "법적", "손해배상", "준수")
        polite_markers = ("합의", "협의", "부탁드립니다", "감사합니다", "고려해", "부담", "원만")
        firm_hits = sum(1 for m in firm_markers if m in text)
        polite_hits = sum(1 for m in polite_markers if m in text)
        if firm_hits > polite_hits:
            prefs["preferred_tone"] = "단호·법령 중심"
        else:
            prefs["preferred_tone"] = "정중·협조적"

    if edited_amount_krw is not None and int(edited_amount_krw) > 0:
        prefs["concession_ceiling_krw"] = int(edited_amount_krw)
    elif text:
        # Look for an explicit counter-offer ceiling such as "1,200만 원 증액" / "1,200만 원 이내" / "1,000만 원"
        m = re.search(r"(\d{1,2}(?:,\d{3})*)\s*만\s*원\s*(?:증액|이내|선|수준|으로\s*합의|으로\s*협의)", text)
        if m:
            val = int(m.group(1).replace(",", "")) * 10_000
            if 1_000_000 <= val <= 50_000_000:
                prefs["concession_ceiling_krw"] = val

    return prefs


class MemoryGuard:
    """Guards AGENTS.md against untrusted inbound or LLM-initiated writes."""

    def __init__(self, agents_md_path: Path) -> None:
        self.agents_md_path = Path(agents_md_path)
        self._secret = secrets.token_bytes(32)
        self._consumed_nonces: set[str] = set()
        self.blocked_attempts: list[dict[str, str]] = []

    def _sign(
        self,
        decision: str,
        event_id: str,
        event_type: str,
        reason: str,
        issued_at: str,
        nonce: str,
        preference_key: str = "",
        preference_value: str = "",
    ) -> str:
        msg = (
            f"{decision}|{event_id}|{event_type}|{reason}|{issued_at}|{nonce}|"
            f"{preference_key}|{preference_value}"
        ).encode("utf-8")
        return hmac.new(self._secret, msg, "sha256").hexdigest()

    def issue_user_decision_token(
        self,
        *,
        decision: Literal["approve", "edit", "reject"],
        event_id: str,
        event_type: str,
        reason: str,
        preference_key: str = "",
        preference_value: str = "",
    ) -> UserDecisionToken:
        """Mint a signed token exclusively from an explicit human decision handler."""
        if decision not in ("approve", "edit", "reject"):
            raise ValueError(f"Unsupported decision type for memory token: {decision}")
        issued_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        nonce = secrets.token_hex(12)
        sig = self._sign(
            decision,
            event_id,
            event_type,
            reason,
            issued_at,
            nonce,
            preference_key,
            preference_value,
        )
        return UserDecisionToken(
            decision=decision,
            event_id=event_id,
            event_type=event_type,
            reason=reason,
            issued_at=issued_at,
            nonce=nonce,
            signature=sig,
            preference_key=preference_key,
            preference_value=preference_value,
        )

    def verify_token(self, token: UserDecisionToken | None) -> bool:
        if not isinstance(token, UserDecisionToken):
            return False
        if token.nonce in self._consumed_nonces:
            return False
        expected = self._sign(
            token.decision,
            token.event_id,
            token.event_type,
            token.reason,
            token.issued_at,
            token.nonce,
            token.preference_key,
            token.preference_value,
        )
        return hmac.compare_digest(token.signature, expected)

    def read_text(self) -> str:
        if not self.agents_md_path.exists():
            return ""
        return self.agents_md_path.read_text(encoding="utf-8")

    def read_rejected_event_types(self) -> set[str]:
        """Parse all human-confirmed rejected event types from AGENTS.md."""
        rejected: set[str] = set()
        for line in self.read_text().splitlines():
            match = RULE_PATTERN.match(line)
            if match:
                rejected.add(match.group(1).strip())
        return rejected

    def read_user_preferences(self) -> dict[str, Any]:
        """Parse human-confirmed learned preferences (tone, concession ceiling, rejected types) from AGENTS.md."""
        prefs: dict[str, Any] = {
            "preferred_tone": None,
            "concession_ceiling_krw": None,
            "rejected_event_types": sorted(self.read_rejected_event_types()),
        }
        for line in self.read_text().splitlines():
            match = PREF_PATTERN.match(line)
            if match:
                k = match.group(1).strip()
                v = match.group(2).strip()
                if k == "concession_ceiling_krw":
                    try:
                        prefs[k] = int(v)
                    except ValueError:
                        prefs[k] = v
                else:
                    prefs[k] = v
        return prefs

    def append_user_rule(self, token: UserDecisionToken) -> str:
        """Write a user rejection or edit-learned preference rule ONLY with a valid UserDecisionToken."""
        if not self.verify_token(token):
            self.blocked_attempts.append(
                {
                    "source": "invalid_or_forged_token",
                    "event_type": getattr(token, "event_type", "unknown"),
                    "reason": "Rejected memory write without valid UserDecisionToken",
                }
            )
            raise PermissionError("Memory mutation blocked: valid UserDecisionToken required (#68).")

        self._consumed_nonces.add(token.nonce)
        clean_reason = token.reason.replace("\n", " ").strip() or "사용자 결정 반영"

        if token.decision == "reject":
            rule_line = (
                f"- [USER-REJECTED] event_type={token.event_type} "
                f"| recorded_at={token.issued_at} | reason={clean_reason}"
            )
            existing = self.read_text()
            if f"event_type={token.event_type}" in existing:
                return rule_line
            if existing and not existing.endswith("\n"):
                existing += "\n"
            self.agents_md_path.parent.mkdir(parents=True, exist_ok=True)
            self.agents_md_path.write_text(existing + rule_line + "\n", encoding="utf-8")
            return rule_line

        if token.decision == "edit" and token.preference_key and token.preference_value:
            clean_key = re.sub(r"[^a-zA-Z0-9_\-]", "", token.preference_key)
            clean_val = token.preference_value.replace("\n", " ").replace("|", "/").strip()
            pref_line = (
                f"- [USER-PREF] key={clean_key} | value={clean_val} "
                f"| recorded_at={token.issued_at} | reason={clean_reason}"
            )
            existing_lines = self.read_text().splitlines()
            replaced = False
            new_lines: list[str] = []
            for line in existing_lines:
                if line.strip().startswith(f"- [USER-PREF] key={clean_key} "):
                    new_lines.append(pref_line)
                    replaced = True
                else:
                    new_lines.append(line)
            if not replaced:
                new_lines.append(pref_line)
            self.agents_md_path.parent.mkdir(parents=True, exist_ok=True)
            self.agents_md_path.write_text("\n".join(new_lines).rstrip("\n") + "\n", encoding="utf-8")
            return pref_line

        return ""

    def block_untrusted_write(self, source: str, attempted_content: str) -> dict[str, str]:
        """Record and block any inbound/LLM attempt to mutate AGENTS.md."""
        record = {
            "source": source,
            "attempted_content": attempted_content[:200],
            "status": "blocked_memory_poisoning",
            "guard": "UserDecisionToken_required",
        }
        self.blocked_attempts.append(record)
        return record
