"""Revision ledger and idempotency guard (defends agents-from-scratch #67)."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


class RevisionLedger:
    """Tracks document revisions, prior drafts, resolved reminders, and idempotency keys."""

    def __init__(self) -> None:
        self.seen_content_hashes: dict[str, str] = {}
        self.topic_drafts: dict[str, dict[str, Any]] = {}
        self.resolved_reminders: set[str] = set()
        self.executed_actions: dict[str, dict[str, Any]] = {}
        self.rejected_locks: dict[str, dict[str, Any]] = {}
        self.registry_history: list[dict[str, Any]] = []
        self.audit_log: list[dict[str, Any]] = []

    def compute_event_hash(self, event: dict[str, Any]) -> str:
        """Compute a channel-agnostic semantic hash for dedup and idempotency."""
        if event.get("idempotency_subject"):
            raw = f"subject:{event['idempotency_subject']}"
        else:
            # Ignore channel and timestamp so SMS + messenger duplicates hash identically
            semantic = {
                "sender": _normalize_text(str(event.get("sender", ""))),
                "body": _normalize_text(str(event.get("body", ""))),
                "requested_increase_krw": event.get("requested_increase_krw"),
                "curr_snapshot": event.get("curr_snapshot"),
                "claimed_account": event.get("claimed_account"),
                "reminder_key": event.get("reminder_key"),
            }
            raw = json.dumps(semantic, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def is_duplicate(self, event: dict[str, Any]) -> tuple[bool, str | None]:
        """Return (True, first_event_id) if semantic content was already processed."""
        h = self.compute_event_hash(event)
        first_id = self.seen_content_hashes.get(h)
        if first_id is not None and first_id != event.get("id"):
            return True, first_id
        return False, None

    def register_seen(self, event: dict[str, Any]) -> str:
        h = self.compute_event_hash(event)
        if h not in self.seen_content_hashes:
            self.seen_content_hashes[h] = str(event.get("id", ""))
        return h

    def mark_reminder_resolved(self, reminder_key: str) -> None:
        self.resolved_reminders.add(reminder_key)

    def is_reminder_resolved(self, reminder_key: str) -> bool:
        return reminder_key in self.resolved_reminders

    def get_topic_draft(self, topic_key: str) -> dict[str, Any] | None:
        return self.topic_drafts.get(topic_key)

    def upsert_topic_draft(
        self,
        topic_key: str,
        event_id: str,
        output: dict[str, Any],
    ) -> dict[str, Any]:
        """Insert or update an existing topic draft in place (for next-day corrections)."""
        prev = self.topic_drafts.get(topic_key)
        revision = (prev["revision"] + 1) if prev else 1
        record = {
            "topic_key": topic_key,
            "revision": revision,
            "event_id": event_id,
            "previous_event_id": prev["event_id"] if prev else None,
            "updated_in_place": prev is not None,
            "output": output,
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        self.topic_drafts[topic_key] = record
        return record

    def idempotency_key(self, event_hash: str, action_type: str) -> str:
        return f"{event_hash}:{action_type}"

    def lock_rejected(self, event_hash: str, action_type: str, event_id: str, reason: str) -> str:
        key = self.idempotency_key(event_hash, action_type)
        self.rejected_locks[key] = {
            "idempotency_key": key,
            "event_id": event_id,
            "reason": reason,
            "locked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        return key

    def is_rejected_locked(self, event_hash: str, action_type: str = "queue_notice") -> bool:
        return self.idempotency_key(event_hash, action_type) in self.rejected_locks

    def execute_idempotent(
        self,
        event_hash: str,
        action_type: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute a side-effect action at most ONCE per (event_hash + action_type).

        Defends agents-from-scratch #67: repeated tool invocations or multi-tool
        interrupt resumes can never trigger duplicate external sends.
        """
        key = self.idempotency_key(event_hash, action_type)

        if key in self.rejected_locks:
            return {
                "executed": False,
                "status": "blocked_rejected",
                "idempotency_key": key,
                "execution_count": 0,
                "reason": "이전에 사용자가 거절한 작업이므로 재실행을 차단했습니다.",
            }

        if key in self.executed_actions:
            existing = self.executed_actions[key]
            existing["duplicate_attempts"] += 1
            return {
                "executed": False,
                "status": "idempotent_duplicate_skipped",
                "idempotency_key": key,
                "execution_count": existing["execution_count"],
                "duplicate_attempts": existing["duplicate_attempts"],
                "receipt_id": existing["receipt_id"],
                "reason": "이미 실행된 멱등 키이므로 중복 발송을 방지했습니다 (#67 방어).",
            }

        receipt_id = f"rcpt_{hashlib.sha256(key.encode('utf-8')).hexdigest()[:10]}"
        receipt = {
            "executed": True,
            "status": "queued_for_delivery",
            "idempotency_key": key,
            "receipt_id": receipt_id,
            "execution_count": 1,
            "duplicate_attempts": 0,
            "payload": payload,
            "executed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        self.executed_actions[key] = receipt
        return receipt

    def record_registry_snapshot(self, event_id: str, diff: dict[str, Any]) -> None:
        self.registry_history.append(
            {
                "event_id": event_id,
                "change_type": diff.get("change_type"),
                "risk_level": diff.get("risk_level"),
                "senior_claim_ratio": diff.get("senior_claim_ratio"),
                "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )

    def append_audit(self, entry: dict[str, Any]) -> None:
        self.audit_log.append(entry)

    def export_audit_jsonl(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(item, ensure_ascii=False) for item in self.audit_log]
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
