"""Memory poisoning guard for AGENTS.md (defends agents-from-scratch #68).

Long-term preference/rejection memory can ONLY be mutated via a code-enforced
UserDecisionToken issued during an explicit human approve/reject flow.
Inbound messages and LLM tool calls can never write to AGENTS.md.
"""

from __future__ import annotations

import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

RULE_PATTERN = re.compile(r"^\s*-\s*\[USER-REJECTED\]\s*event_type=([a-zA-Z0-9_\-]+)")


@dataclass(frozen=True)
class UserDecisionToken:
    """Unforgeable token minted only by explicit human HITL decisions."""

    decision: Literal["approve", "reject"]
    event_id: str
    event_type: str
    reason: str
    issued_at: str
    nonce: str
    signature: str


class MemoryGuard:
    """Guards AGENTS.md against untrusted inbound or LLM-initiated writes."""

    def __init__(self, agents_md_path: Path) -> None:
        self.agents_md_path = Path(agents_md_path)
        self._secret = secrets.token_bytes(32)
        self._consumed_nonces: set[str] = set()
        self.blocked_attempts: list[dict[str, str]] = []

    def _sign(self, decision: str, event_id: str, event_type: str, reason: str, issued_at: str, nonce: str) -> str:
        msg = f"{decision}|{event_id}|{event_type}|{reason}|{issued_at}|{nonce}".encode("utf-8")
        return hmac.new(self._secret, msg, "sha256").hexdigest()

    def issue_user_decision_token(
        self,
        *,
        decision: Literal["approve", "reject"],
        event_id: str,
        event_type: str,
        reason: str,
    ) -> UserDecisionToken:
        """Mint a signed token exclusively from an explicit human decision handler."""
        if decision not in ("approve", "reject"):
            raise ValueError(f"Unsupported decision type for memory token: {decision}")
        issued_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        nonce = secrets.token_hex(12)
        sig = self._sign(decision, event_id, event_type, reason, issued_at, nonce)
        return UserDecisionToken(
            decision=decision,
            event_id=event_id,
            event_type=event_type,
            reason=reason,
            issued_at=issued_at,
            nonce=nonce,
            signature=sig,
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

    def append_user_rule(self, token: UserDecisionToken) -> str:
        """Write a user rejection rule ONLY when a valid UserDecisionToken is supplied."""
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
        if token.decision != "reject":
            return ""

        clean_reason = token.reason.replace("\n", " ").strip() or "사용자 승인 거절"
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
