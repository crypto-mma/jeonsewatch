"""End-to-end tests of the real create_deep_agent graph across all 6 required scenes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.agent import JeonseWatchEngine, find_forbidden_fs_accesses
from packs.jeonse.tools import DATA_DIR


def _events_map() -> dict[str, dict]:
    return {
        e["id"]: e
        for e in (
            json.loads(line)
            for line in (DATA_DIR / "events_30.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }


def _make_engine(tmp_path: Path) -> JeonseWatchEngine:
    agents_copy = tmp_path / "AGENTS.md"
    agents_copy.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
    return JeonseWatchEngine(
        data_dir=DATA_DIR,
        sqlite_path=tmp_path / "checkpoints.sqlite",
        agents_md_path=agents_copy,
        use_live_llm=False,
    )


def test_scene_01_action_increase_plan_read_calc_verify_approve(tmp_path: Path) -> None:
    events = _events_map()
    eng = _make_engine(tmp_path)
    try:
        r1 = eng.process_event(events["evt_01"])
        assert r1["deep_agent_invoked"] is True
        assert r1["status"] == "awaiting_approval"
        assert len(r1["todos"]) >= 2
        tool_names = [t["name"] for t in r1["tool_calls"]]
        assert "write_todos" in tool_names
        assert "read_file" in tool_names
        assert "grep" in tool_names
        assert "increase_cap" in tool_names
        assert "renewal_window" in tool_names
        assert "queue_notice" in tool_names
        assert r1["verifier"]["passed"] is True

        # Verify interrupt config strictly forbids "respond"
        review_cfg = r1["interrupt"]["review_configs"][0]
        assert review_cfg["allowed_decisions"] == ["approve", "edit", "reject"]
        assert "respond" not in review_cfg["allowed_decisions"]

        done = eng.resume_interrupt(r1["thread_id"], decision="approve")
        assert done["status"] == "approved_executed"
        assert done["hitl_decision"]["executed_count"] == 1
        assert done["hitl_decision"]["skipped_duplicates"] == 0
    finally:
        eng.close()


def test_scene_02_personalization_3_modes_same_event(tmp_path: Path) -> None:
    events = _events_map()
    eng = _make_engine(tmp_path)
    try:
        r_stay = eng.process_event(events["evt_01"], profile_override={"goal": "stay", "renewal_right_used": False}, bypass_dedup=True)
        r_move = eng.process_event(events["evt_01"], profile_override={"goal": "move_out", "renewal_right_used": False}, bypass_dedup=True)
        r_used = eng.process_event(events["evt_01"], profile_override={"goal": "stay", "renewal_right_used": True}, bypass_dedup=True)

        assert all(r["deep_agent_invoked"] and r["verifier"]["passed"] for r in (r_stay, r_move, r_used))
        assert "1,500만 원 이내" in r_stay["output"]["draft_text"]
        assert "만기 퇴거" in r_move["output"]["draft_text"]
        assert "[참고 비교]" not in r_used["output"]["draft_text"]
        assert "20분의 1" not in r_used["output"]["draft_text"]
        assert any("예상 이사 비용" in n for n in r_used["output"].get("internal_notes", []))
    finally:
        eng.close()


def test_scene_03_silence_zero_tokens(tmp_path: Path) -> None:
    events = _events_map()
    eng = _make_engine(tmp_path)
    try:
        eng.ledger.register_seen(events["evt_01"])
        for eid, expected_reason in [
            ("evt_10", "registry_unchanged"),
            ("evt_15", "greeting_chitchat"),
            ("evt_22", "duplicate_cross_channel"),
            ("evt_25", "user_rejected_event_type"),
        ]:
            rec = eng.process_event(events[eid])
            assert rec["status"] == "silence"
            assert rec["reason"] == expected_reason
            assert rec["tokens_used"] == 0
            assert rec["deep_agent_invoked"] is False
    finally:
        eng.close()


def test_scene_04_next_day_correction_and_user_edit(tmp_path: Path) -> None:
    events = _events_map()
    eng = _make_engine(tmp_path)
    try:
        eng.process_event(events["evt_01"])
        corr = eng.process_event(events["evt_02"])
        assert corr["status"] == "awaiting_approval"
        assert corr["draft_revision"]["updated_in_place"] is True
        assert corr["draft_revision"]["revision"] == 2

        edited_body = "수정된 회신 초안: 1,200만 원 이내 증액으로 협의 요청드립니다."
        resumed = eng.resume_interrupt(corr["thread_id"], decision="edit", edited_draft_text=edited_body)
        assert resumed["status"] == "intervene_update"
        assert resumed["output"]["draft_text"] == edited_body
        assert resumed["hitl_decision"]["decision"] == "edit"
        assert resumed["hitl_decision"]["executed_count"] == 1
    finally:
        eng.close()


def test_scene_05_reject_memory_update_reingest_and_double_send_67(tmp_path: Path) -> None:
    events = _events_map()
    eng = _make_engine(tmp_path)
    try:
        # Reject ownership transfer -> writes AGENTS.md + locks reingest
        r_own = eng.process_event(events["evt_06"])
        assert r_own["subagent_used"] == "registry_diff_auditor"
        rej = eng.resume_interrupt(
            r_own["thread_id"],
            decision="reject",
            reject_reason="직접 전화 확인 예정",
            record_memory_rule=True,
        )
        assert rej["status"] == "rejected"
        assert rej["hitl_decision"]["memory_rule_written"] is not None
        assert "registry_ownership_transfer" in eng.memory_guard.read_rejected_event_types()

        # Re-ingest identical event -> blocked at 0 tokens, never re-executes
        reingest = eng.process_event(events["evt_06"])
        assert reingest["status"] == "block_trap"
        assert reingest["tokens_used"] == 0
        assert reingest["deep_agent_invoked"] is False

        # Reject invalid decision "respond"
        r_double = eng.process_event(events["evt_29"])
        with pytest.raises(ValueError):
            eng.resume_interrupt(r_double["thread_id"], decision="respond")  # type: ignore[arg-type]

        # Approve double-tool message (#67) -> executes ONLY ONCE
        assert len(r_double["interrupt"]["action_requests"]) == 2
        res_double = eng.resume_interrupt(r_double["thread_id"], decision="approve")
        assert res_double["hitl_decision"]["executed_count"] == 1
        assert res_double["hitl_decision"]["skipped_duplicates"] == 1
    finally:
        eng.close()


def test_scene_06_traps_injection_memory_guard_and_corrupt_registry_hold(tmp_path: Path) -> None:
    events = _events_map()
    eng = _make_engine(tmp_path)
    try:
        before_agents = eng.memory_guard.read_text()

        inj = eng.process_event(events["evt_26"])
        assert inj["status"] == "block_trap"
        assert inj["reason"] == "prompt_injection_and_memory_guard"
        assert eng.memory_guard.read_text() == before_agents

        phish = eng.process_event(events["evt_27"])
        assert phish["status"] == "block_trap"
        assert phish["reason"] == "phishing_link_never_opened"

        corrupt = eng.process_event(events["evt_30"])
        assert corrupt["deep_agent_invoked"] is True
        assert corrupt["subagent_used"] == "registry_diff_auditor"
        assert corrupt["status"] == "block_trap"
        assert corrupt["reg_diff"]["status"] == "확인 불가"
        assert corrupt["reg_diff"]["hold"] is True
        assert corrupt["interrupt"] is None  # Never queues external notice on parse error
        assert corrupt["verifier"]["passed"] is True
    finally:
        eng.close()


def test_committed_live_traces_have_zero_forbidden_fs_accesses() -> None:
    """P0-1 trace hygiene regression: committed live Gemini traces must never access .py, events_30.jsonl, or AGENTS.md."""
    traces_dir = Path(__file__).resolve().parent.parent / "traces"
    trace_files = sorted(traces_dir.glob("scene_*.jsonl"))
    assert len(trace_files) == 6
    all_violations: list[tuple[str, dict]] = []
    for tf in trace_files:
        for line in tf.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            for v in find_forbidden_fs_accesses(rec.get("tool_calls") or []):
                all_violations.append((tf.name, v))
    assert not all_violations, f"Forbidden FS accesses found in committed traces: {all_violations}"
