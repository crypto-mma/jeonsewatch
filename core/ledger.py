"""SQLite-backed revision ledger, monthly digest store, and idempotency guard (defends agents-from-scratch #67)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


class RevisionLedger:
    """Tracks document revisions, prior drafts, resolved reminders, monthly digests, and idempotency keys.

    Backed by SQLite (`:memory:` for unit tests, or a persistent file path such as
    `data/jeonsewatch_state.db`) so state survives process restarts.
    """

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path: str = ":memory:" if db_path is None else str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

        self.seen_content_hashes: dict[str, str] = {}
        self.topic_drafts: dict[str, dict[str, Any]] = {}
        self.resolved_reminders: set[str] = set()
        self.executed_actions: dict[str, dict[str, Any]] = {}
        self.rejected_locks: dict[str, dict[str, Any]] = {}
        self.registry_history: list[dict[str, Any]] = []
        self.monthly_digest: list[dict[str, Any]] = []
        self.audit_log: list[dict[str, Any]] = []
        self._load_from_sqlite()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS seen_hashes (
                    event_hash TEXT PRIMARY KEY,
                    first_event_id TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS topic_drafts (
                    topic_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS resolved_reminders (
                    reminder_key TEXT PRIMARY KEY
                );
                CREATE TABLE IF NOT EXISTS executed_actions (
                    idempotency_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rejected_locks (
                    idempotency_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS registry_history (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS monthly_digest (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload_json TEXT NOT NULL
                );
                """
            )

    def _load_from_sqlite(self) -> None:
        cur = self._conn.cursor()
        for row in cur.execute("SELECT event_hash, first_event_id FROM seen_hashes"):
            self.seen_content_hashes[str(row["event_hash"])] = str(row["first_event_id"])
        for row in cur.execute("SELECT topic_key, payload_json FROM topic_drafts"):
            self.topic_drafts[str(row["topic_key"])] = json.loads(row["payload_json"])
        for row in cur.execute("SELECT reminder_key FROM resolved_reminders"):
            self.resolved_reminders.add(str(row["reminder_key"]))
        for row in cur.execute("SELECT idempotency_key, payload_json FROM executed_actions"):
            self.executed_actions[str(row["idempotency_key"])] = json.loads(row["payload_json"])
        for row in cur.execute("SELECT idempotency_key, payload_json FROM rejected_locks"):
            self.rejected_locks[str(row["idempotency_key"])] = json.loads(row["payload_json"])
        for row in cur.execute("SELECT payload_json FROM registry_history ORDER BY seq ASC"):
            self.registry_history.append(json.loads(row["payload_json"]))
        for row in cur.execute("SELECT payload_json FROM monthly_digest ORDER BY seq ASC"):
            self.monthly_digest.append(json.loads(row["payload_json"]))
        for row in cur.execute("SELECT payload_json FROM audit_log ORDER BY seq ASC"):
            self.audit_log.append(json.loads(row["payload_json"]))

    def _exec_write(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(sql, params)

    def close(self) -> None:
        with self._lock:
            if getattr(self, "_conn", None) is not None:
                self._conn.close()
                self._conn = None  # type: ignore[assignment]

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
        with self._lock:
            if h not in self.seen_content_hashes:
                first_id = str(event.get("id", ""))
                self.seen_content_hashes[h] = first_id
                self._exec_write(
                    "INSERT OR IGNORE INTO seen_hashes (event_hash, first_event_id) VALUES (?, ?)",
                    (h, first_id),
                )
        return h

    def mark_reminder_resolved(self, reminder_key: str) -> None:
        with self._lock:
            self.resolved_reminders.add(reminder_key)
            self._exec_write(
                "INSERT OR IGNORE INTO resolved_reminders (reminder_key) VALUES (?)",
                (reminder_key,),
            )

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
        with self._lock:
            self.topic_drafts[topic_key] = record
            self._exec_write(
                "INSERT OR REPLACE INTO topic_drafts (topic_key, payload_json) VALUES (?, ?)",
                (topic_key, json.dumps(record, ensure_ascii=False)),
            )
        return record

    def idempotency_key(self, event_hash: str, action_type: str) -> str:
        return f"{event_hash}:{action_type}"

    def lock_rejected(self, event_hash: str, action_type: str, event_id: str, reason: str) -> str:
        key = self.idempotency_key(event_hash, action_type)
        rec = {
            "idempotency_key": key,
            "event_id": event_id,
            "reason": reason,
            "locked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        with self._lock:
            self.rejected_locks[key] = rec
            self._exec_write(
                "INSERT OR REPLACE INTO rejected_locks (idempotency_key, payload_json) VALUES (?, ?)",
                (key, json.dumps(rec, ensure_ascii=False)),
            )
        return key

    def is_rejected_locked(self, event_hash: str, action_type: str = "queue_notice") -> bool:
        with self._lock:
            return self.idempotency_key(event_hash, action_type) in self.rejected_locks

    def execute_idempotent(
        self,
        event_hash: str,
        action_type: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute a side-effect action at most ONCE per (event_hash + action_type).

        Defends agents-from-scratch #67: repeated tool invocations or multi-tool
        interrupt resumes can never trigger duplicate external sends (thread-safe).
        """
        key = self.idempotency_key(event_hash, action_type)
        with self._lock:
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
                self._exec_write(
                    "INSERT OR REPLACE INTO executed_actions (idempotency_key, payload_json) VALUES (?, ?)",
                    (key, json.dumps(existing, ensure_ascii=False)),
                )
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
            self._exec_write(
                "INSERT OR REPLACE INTO executed_actions (idempotency_key, payload_json) VALUES (?, ?)",
                (key, json.dumps(receipt, ensure_ascii=False)),
            )
            return receipt

    def record_registry_snapshot(self, event_id: str, diff: dict[str, Any]) -> None:
        entry = {
            "event_id": event_id,
            "change_type": diff.get("change_type"),
            "risk_level": diff.get("risk_level"),
            "senior_claim_ratio": diff.get("senior_claim_ratio"),
            "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        with self._lock:
            self.registry_history.append(entry)
            self._exec_write(
                "INSERT INTO registry_history (payload_json) VALUES (?)",
                (json.dumps(entry, ensure_ascii=False),),
            )

    def record_monthly_digest(
        self,
        *,
        event_id: str,
        timestamp: str,
        reason: str,
        one_liner: str,
        category: str = "tier_2_monthly_digest",
    ) -> dict[str, Any]:
        """Record a non-urgent positive/informational event into the monthly 1-line digest queue (0 immediate alert)."""
        entry = {
            "event_id": event_id,
            "month_key": str(timestamp or "")[:7] or datetime.now(timezone.utc).strftime("%Y-%m"),
            "timestamp": timestamp,
            "reason": reason,
            "tier": category,
            "one_liner": one_liner,
            "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        with self._lock:
            self.monthly_digest.append(entry)
            self._exec_write(
                "INSERT INTO monthly_digest (payload_json) VALUES (?)",
                (json.dumps(entry, ensure_ascii=False),),
            )
        return entry

    def get_monthly_digest(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self.monthly_digest)

    def append_audit(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self.audit_log.append(entry)
            self._exec_write(
                "INSERT INTO audit_log (payload_json) VALUES (?)",
                (json.dumps(entry, ensure_ascii=False),),
            )

    def export_audit_jsonl(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(item, ensure_ascii=False) for item in self.audit_log]
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
