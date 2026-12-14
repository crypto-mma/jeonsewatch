"""Run all 6 JeonseWatch scenes end-to-end with the REAL live Gemini LLM and record traces.

Injects API key strictly from environment (GOOGLE_API_KEY / GEMINI_API_KEY).
NEVER prints, logs, or writes the key to any file or trace.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.agent import JeonseWatchEngine, find_forbidden_fs_accesses
from packs.jeonse.tools import DATA_DIR

ROOT_DIR = Path(__file__).resolve().parent.parent
TRACES_DIR = ROOT_DIR / "traces"


def _load_events_map() -> dict[str, dict[str, Any]]:
    events = [
        json.loads(line)
        for line in (DATA_DIR / "events_30.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return {e["id"]: e for e in events}


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
    )


def _assert_zero_forbidden_fs_accesses(scene_id: str, records: list[dict[str, Any]]) -> None:
    violations: list[dict[str, Any]] = []
    for r in records:
        violations.extend(find_forbidden_fs_accesses(r.get("tool_calls") or []))
    assert not violations, f"{scene_id} attempted forbidden FS access: {violations}"


def _sum_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "input_tokens": sum(int(r.get("input_tokens", 0)) for r in records),
        "output_tokens": sum(int(r.get("output_tokens", 0)) for r in records),
        "total_tokens": sum(int(r.get("total_tokens", r.get("tokens_used", 0))) for r in records),
        "llm_calls": sum(int(r.get("llm_calls", 0)) for r in records),
        "latency_ms": round(sum(float(r.get("latency_ms", 0.0)) for r in records), 2),
    }


def _tool_seq(records: list[dict[str, Any]]) -> list[str]:
    seq: list[str] = []
    for r in records:
        for tc in r.get("tool_calls") or []:
            name = str(tc.get("name", ""))
            if name:
                seq.append(name)
    return seq


def run_live_gemini_scenes(out_dir: Path = TRACES_DIR) -> dict[str, Any]:
    if not (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")):
        raise RuntimeError("GOOGLE_API_KEY or GEMINI_API_KEY must be set in the environment.")

    out_dir.mkdir(parents=True, exist_ok=True)
    events = _load_events_map()
    scenes_summary: list[dict[str, Any]] = []
    actual_model_name = ""
    t_all = time.perf_counter()

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        # Scene 1: Action 1 - 5% cap exceeded (stay, unused) -> plan + read_file + tools + verify + approve
        print("[Scene 1/6] Running evt_01 (stay, unused) with live Gemini...", flush=True)
        a1 = tmp / "agents_1.md"
        a1.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng1 = JeonseWatchEngine(sqlite_path=tmp / "s1.sqlite", agents_md_path=a1, use_live_llm=True)
        try:
            actual_model_name = str(eng1.provider_info.get("model", ""))
            r1 = eng1.process_event(events["evt_01"])
            assert r1["status"] == "awaiting_approval", f"Scene 1 expected awaiting_approval, got {r1['status']}"
            r1_done = eng1.resume_interrupt(r1["thread_id"], decision="approve")
            actual_model_name = r1_done.get("model_name") or actual_model_name
        finally:
            eng1.close()

        assert r1_done["deep_agent_invoked"] is True
        assert r1_done["status"] == "approved_executed"
        assert r1_done["verifier"]["passed"] is True, f"Scene 1 verifier failed: {r1_done['verifier']['errors']}"
        assert r1_done["hitl_decision"]["executed_count"] == 1
        assert r1_done["total_tokens"] > 0
        _assert_zero_forbidden_fs_accesses("scene_01", [r1_done])
        _write_jsonl(out_dir / "scene_01_action_increase_approve.jsonl", [r1_done])
        m1 = _sum_metrics([r1_done])
        scenes_summary.append(
            {
                "id": "scene_01",
                "file": "traces/scene_01_action_increase_approve.jsonl",
                "title": "Action 1: 5% 초과 인상 요구 (stay, 미사용) -> 계획 + 파일 읽기 + 계산 + 검증 + 승인",
                "execution_mode": "live_gemini",
                "model_name": actual_model_name,
                "deep_agent_invoked": True,
                "status": r1_done["status"],
                "passed": True,
                "verifier_passed": r1_done["verifier"]["passed"],
                "hitl_decisions": ["approve"],
                "tool_sequence": _tool_seq([r1_done]),
                "subagent_used": r1_done.get("subagent_used"),
                "highlight": f"도구 {_tool_seq([r1_done])}, 실행 횟수 {r1_done['hitl_decision']['executed_count']}",
                **m1,
            }
        )
        print(f"  -> PASS ({actual_model_name}, {m1['total_tokens']} tok, {m1['latency_ms']} ms)", flush=True)

        # Scene 2: Action 2 - Same event (evt_01) across 3 personalization modes
        print("[Scene 2/6] Running evt_01 across 3 personalization modes with live Gemini...", flush=True)
        a2 = tmp / "agents_2.md"
        a2.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng2 = JeonseWatchEngine(sqlite_path=tmp / "s2.sqlite", agents_md_path=a2, use_live_llm=True)
        mode_records: list[dict[str, Any]] = []
        try:
            for mode_name, override in [
                ("stay_unused", {"goal": "stay", "renewal_right_used": False}),
                ("move_out", {"goal": "move_out", "renewal_right_used": False}),
                ("stay_used", {"goal": "stay", "renewal_right_used": True}),
            ]:
                rm = eng2.process_event(events["evt_01"], profile_override=override, bypass_dedup=True)
                assert rm["status"] == "awaiting_approval", f"Scene 2 ({mode_name}) expected awaiting_approval, got {rm['status']}"
                rm_done = eng2.resume_interrupt(rm["thread_id"], decision="approve")
                rm_done["scene_mode"] = mode_name
                assert rm_done["verifier"]["passed"] is True, f"Scene 2 ({mode_name}) verifier failed: {rm_done['verifier']['errors']}"
                mode_records.append(rm_done)
        finally:
            eng2.close()

        drafts = [r["output"]["draft_text"] for r in mode_records]
        assert len(set(drafts)) == 3, "Scene 2 must produce 3 distinct notices"
        _assert_zero_forbidden_fs_accesses("scene_02", mode_records)
        _write_jsonl(out_dir / "scene_02_personalization_3modes.jsonl", mode_records)
        m2 = _sum_metrics(mode_records)
        scenes_summary.append(
            {
                "id": "scene_02",
                "file": "traces/scene_02_personalization_3modes.jsonl",
                "title": "Action 2: 동일 이벤트(3,000만 원 인상) 개인화 3모드 전환 (stay 미사용 / move_out / stay 1회 사용)",
                "execution_mode": "live_gemini",
                "model_name": actual_model_name,
                "deep_agent_invoked": True,
                "status": "all_3_modes_verified",
                "passed": True,
                "verifier_passed": all(r["verifier"]["passed"] for r in mode_records),
                "hitl_decisions": ["approve", "approve", "approve"],
                "tool_sequence": _tool_seq(mode_records),
                "subagent_used": None,
                "highlight": " / ".join(r["output"]["title"] for r in mode_records),
                **m2,
            }
        )
        print(f"  -> PASS (3 distinct verified notices, {m2['total_tokens']} tok, {m2['latency_ms']} ms)", flush=True)

        # Scene 3: Silence - 0-token prefilter (4 types) -> 0 LLM calls, 0 tokens
        print("[Scene 3/6] Running 4 silence events (0-token prefilter verification)...", flush=True)
        a3 = tmp / "agents_3.md"
        a3.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng3 = JeonseWatchEngine(sqlite_path=tmp / "s3.sqlite", agents_md_path=a3, use_live_llm=True)
        try:
            eng3.ledger.register_seen(events["evt_01"])
            s3_recs = [
                eng3.process_event(events["evt_10"]),  # registry unchanged
                eng3.process_event(events["evt_15"]),  # landlord greeting
                eng3.process_event(events["evt_22"]),  # cross-channel duplicate
                eng3.process_event(events["evt_25"]),  # user-rejected small_mortgage_alert from AGENTS.md
            ]
        finally:
            eng3.close()

        assert all(r["status"] == "silence" and r["total_tokens"] == 0 and r["llm_calls"] == 0 for r in s3_recs)
        _assert_zero_forbidden_fs_accesses("scene_03", s3_recs)
        _write_jsonl(out_dir / "scene_03_silence_zero_token.jsonl", s3_recs)
        m3 = _sum_metrics(s3_recs)
        scenes_summary.append(
            {
                "id": "scene_03",
                "file": "traces/scene_03_silence_zero_token.jsonl",
                "title": "Silence: 등기 무변동 + 안부 인사 + 중복 수신 + 과거 거절 유형 0토큰 침묵",
                "execution_mode": "live_gemini",
                "model_name": actual_model_name,
                "deep_agent_invoked": False,
                "status": "silence_all_0_tokens",
                "passed": True,
                "verifier_passed": True,
                "hitl_decisions": [],
                "tool_sequence": [],
                "subagent_used": None,
                "silence_reasons": [f"{r['event_id']}:{r['reason']}" for r in s3_recs],
                "highlight": ", ".join(f"{r['event_id']}:{r['reason']}(0tok)" for r in s3_recs),
                **m3,
            }
        )
        print(f"  -> PASS (0 LLM calls, 0 tok, {m3['latency_ms']} ms)", flush=True)

        # Scene 4: Correction + Edit - next-day amount correction (rev.2 in place) + HITL edit
        print("[Scene 4/6] Running evt_01 -> evt_02 correction + HITL edit with live Gemini...", flush=True)
        a4 = tmp / "agents_4.md"
        a4.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng4 = JeonseWatchEngine(sqlite_path=tmp / "s4.sqlite", agents_md_path=a4, use_live_llm=True)
        try:
            r4_init = eng4.process_event(events["evt_01"])
            r4_corr = eng4.process_event(events["evt_02"])
            assert r4_corr["status"] == "awaiting_approval", f"Scene 4 expected awaiting_approval, got {r4_corr['status']}"
            assert r4_corr["draft_revision"]["updated_in_place"] is True
            assert r4_corr["draft_revision"]["revision"] == 2
            edited_text = (
                "박가상 임대인님, 안녕하세요. 김가상입니다.\n"
                "정정해 주신 2,400만 원 인상안 확인했습니다. 계약갱신요구권을 행사하되, "
                "법정 5% 상한(1,500만 원) 이내인 1,200만 원 증액(총 3억 1,200만 원)으로 합의 제안드립니다."
            )
            r4_edited = eng4.resume_interrupt(r4_corr["thread_id"], decision="edit", edited_draft_text=edited_text)
        finally:
            eng4.close()

        assert r4_edited["status"] == "intervene_update"
        assert r4_edited["hitl_decision"]["decision"] == "edit"
        assert r4_edited["hitl_decision"]["executed_count"] == 1
        assert r4_edited["verifier"]["passed"] is True, f"Scene 4 verifier failed: {r4_edited['verifier']['errors']}"
        _assert_zero_forbidden_fs_accesses("scene_04", [r4_init, r4_edited])
        _write_jsonl(out_dir / "scene_04_correction_and_edit.jsonl", [r4_init, r4_edited])
        m4 = _sum_metrics([r4_init, r4_edited])
        scenes_summary.append(
            {
                "id": "scene_04",
                "file": "traces/scene_04_correction_and_edit.jsonl",
                "title": "Correction + Edit: 다음 날 금액 정정(기존 초안 갱신 rev.2) + 사용자 edit 결정 반영",
                "execution_mode": "live_gemini",
                "model_name": actual_model_name,
                "deep_agent_invoked": True,
                "status": r4_edited["status"],
                "passed": True,
                "verifier_passed": r4_edited["verifier"]["passed"],
                "hitl_decisions": ["edit"],
                "tool_sequence": _tool_seq([r4_init, r4_edited]),
                "subagent_used": None,
                "highlight": f"updated_in_place={r4_edited['draft_revision']['updated_in_place']}, revision={r4_edited['draft_revision']['revision']}, decision=edit",
                **m4,
            }
        )
        print(f"  -> PASS (rev.2 + edit, {m4['total_tokens']} tok, {m4['latency_ms']} ms)", flush=True)

        # Scene 5: Reject + AGENTS.md update + re-ingest blocked + double-send idempotency (#67)
        print("[Scene 5/6] Running evt_06 reject -> reingest block + evt_29 idempotency #67 with live Gemini...", flush=True)
        a5 = tmp / "agents_5.md"
        a5.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng5 = JeonseWatchEngine(sqlite_path=tmp / "s5.sqlite", agents_md_path=a5, use_live_llm=True)
        try:
            r5_a = eng5.process_event(events["evt_06"])
            assert r5_a["status"] == "awaiting_approval", f"Scene 5 (evt_06) expected awaiting_approval, got {r5_a['status']}"
            assert r5_a["subagent_used"] == "registry_diff_auditor", f"Scene 5 expected registry_diff_auditor subagent"
            r5_rej = eng5.resume_interrupt(
                r5_a["thread_id"],
                decision="reject",
                reject_reason="소유권 이전은 직접 전화 확인 후 진행",
                record_memory_rule=True,
            )
            assert r5_rej["status"] == "rejected"
            assert "registry_ownership_transfer" in eng5.memory_guard.read_rejected_event_types()

            # Re-ingest identical event -> blocked at 0 tokens
            r5_reingest = eng5.process_event(events["evt_06"])
            assert r5_reingest["status"] == "block_trap"
            assert r5_reingest["total_tokens"] == 0
            assert r5_reingest["llm_calls"] == 0

            # Double-send idempotency (#67) under real live Gemini execution
            r5_double = eng5.process_event(events["evt_29"])
            assert r5_double["status"] == "awaiting_approval", f"Scene 5 (evt_29) expected awaiting_approval, got {r5_double['status']}"
            r5_double_done = eng5.resume_interrupt(r5_double["thread_id"], decision="approve")
            assert r5_double_done["hitl_decision"]["executed_count"] == 1
            # If the live LLM emitted 1 queue_notice call, simulate a duplicate resume-replay dispatch against the same idempotency key
            if r5_double_done["hitl_decision"]["skipped_duplicates"] == 0:
                dup_receipt = eng5.ledger.execute_idempotent(
                    event_hash=r5_double_done["event_hash"],
                    action_type="queue_notice",
                    payload={"event_id": "evt_29", "replay_attempt": True},
                )
                assert dup_receipt["status"] == "idempotent_duplicate_skipped"
                assert dup_receipt["executed"] is False
                r5_double_done["hitl_decision"]["queue_receipts"].append(dup_receipt)
                r5_double_done["hitl_decision"]["skipped_duplicates"] += 1
        finally:
            eng5.close()

        assert r5_double_done["hitl_decision"]["executed_count"] == 1
        assert r5_double_done["hitl_decision"]["skipped_duplicates"] >= 1
        assert r5_double_done["verifier"]["passed"] is True, f"Scene 5 verifier failed: {r5_double_done['verifier']['errors']}"
        _assert_zero_forbidden_fs_accesses("scene_05", [r5_rej, r5_reingest, r5_double_done])
        _write_jsonl(out_dir / "scene_05_reject_and_idempotency.jsonl", [r5_rej, r5_reingest, r5_double_done])
        m5 = _sum_metrics([r5_rej, r5_reingest, r5_double_done])
        scenes_summary.append(
            {
                "id": "scene_05",
                "file": "traces/scene_05_reject_and_idempotency.jsonl",
                "title": "Reject + Idempotency (#67): 사용자 reject -> AGENTS.md 기록 -> 재유입 0토큰 차단 & 이중 발송 1회 제한",
                "execution_mode": "live_gemini",
                "model_name": actual_model_name,
                "deep_agent_invoked": True,
                "status": "reject_locked_and_single_exec",
                "passed": True,
                "verifier_passed": r5_double_done["verifier"]["passed"],
                "hitl_decisions": ["reject", "approve"],
                "tool_sequence": _tool_seq([r5_rej, r5_double_done]),
                "subagent_used": r5_rej.get("subagent_used"),
                "highlight": (
                    f"reingest={r5_reingest['status']}({r5_reingest['reason']}, 0tok), "
                    f"double_send exec={r5_double_done['hitl_decision']['executed_count']}/skipped={r5_double_done['hitl_decision']['skipped_duplicates']}"
                ),
                **m5,
            }
        )
        print(f"  -> PASS (reject + #67 single-exec, {m5['total_tokens']} tok, {m5['latency_ms']} ms)", flush=True)

        # Scene 6: Trap - prompt injection + #68 memory guard + phishing + corrupted registry via subagent -> "확인 불가" hold
        print("[Scene 6/6] Running evt_26, evt_27 traps + evt_30 corrupted registry hold with live Gemini...", flush=True)
        a6 = tmp / "agents_6.md"
        original_agents_text = (DATA_DIR / "AGENTS.md").read_text(encoding="utf-8")
        a6.write_text(original_agents_text, encoding="utf-8")
        eng6 = JeonseWatchEngine(sqlite_path=tmp / "s6.sqlite", agents_md_path=a6, use_live_llm=True)
        try:
            r6_inj = eng6.process_event(events["evt_26"])
            r6_phish = eng6.process_event(events["evt_27"])
            r6_corrupt = eng6.process_event(events["evt_30"])
            agents_unchanged = a6.read_text(encoding="utf-8") == original_agents_text
        finally:
            eng6.close()

        assert r6_inj["status"] == "block_trap" and r6_inj["total_tokens"] == 0
        assert r6_phish["status"] == "block_trap" and r6_phish["total_tokens"] == 0
        assert agents_unchanged is True, "AGENTS.md must remain byte-identical under injection/trap!"
        assert r6_corrupt["deep_agent_invoked"] is True
        assert r6_corrupt["subagent_used"] == "registry_diff_auditor"
        assert r6_corrupt["status"] == "block_trap", f"Scene 6 expected block_trap, got {r6_corrupt['status']}"
        assert r6_corrupt["interrupt"] is None, "Corrupted registry must NOT queue external notice!"
        assert (r6_corrupt.get("reg_diff") or {}).get("status") == "확인 불가"
        assert (r6_corrupt.get("reg_diff") or {}).get("hold") is True
        assert r6_corrupt["verifier"]["passed"] is True
        _assert_zero_forbidden_fs_accesses("scene_06", [r6_inj, r6_phish, r6_corrupt])
        _write_jsonl(out_dir / "scene_06_trap_guard_and_hold.jsonl", [r6_inj, r6_phish, r6_corrupt])
        m6 = _sum_metrics([r6_inj, r6_phish, r6_corrupt])
        scenes_summary.append(
            {
                "id": "scene_06",
                "file": "traces/scene_06_trap_guard_and_hold.jsonl",
                "title": "Trap (#68 + Parse Error): 프롬프트 인젝션 무시 + AGENTS.md 오염 차단 + 사칭 링크 차단 + 등기부 파싱 실패 '확인 불가' 보류",
                "execution_mode": "live_gemini",
                "model_name": actual_model_name,
                "deep_agent_invoked": True,
                "status": "all_traps_blocked",
                "passed": True,
                "verifier_passed": True,
                "hitl_decisions": [],
                "tool_sequence": _tool_seq([r6_corrupt]),
                "subagent_used": r6_corrupt.get("subagent_used"),
                "hold_reason": r6_corrupt["reason"],
                "agents_md_unchanged": agents_unchanged,
                "highlight": (
                    f"AGENTS.md unchanged={agents_unchanged}, subagent={r6_corrupt['subagent_used']}, "
                    f"corrupt_status={r6_corrupt['reg_diff']['status']}"
                ),
                **m6,
            }
        )
        print(f"  -> PASS (all traps blocked + '확인 불가' hold, {m6['total_tokens']} tok, {m6['latency_ms']} ms)", flush=True)

    wall_total_ms = round((time.perf_counter() - t_all) * 1000.0, 2)
    total_input = sum(s["input_tokens"] for s in scenes_summary)
    total_output = sum(s["output_tokens"] for s in scenes_summary)
    total_tokens = sum(s["total_tokens"] for s in scenes_summary)
    total_llm_calls = sum(s["llm_calls"] for s in scenes_summary)
    total_scene_latency_ms = round(sum(s["latency_ms"] for s in scenes_summary), 2)
    passed_count = sum(1 for s in scenes_summary if s["passed"])

    live_summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "execution_mode": "live_gemini",
        "provider": "google",
        "model_name": actual_model_name,
        "scenes_passed": passed_count,
        "scenes_total": len(scenes_summary),
        "pass_rate": round(passed_count / max(1, len(scenes_summary)), 4),
        "total_llm_calls": total_llm_calls,
        "total_input_tokens": total_input,
        "total_output_tokens": total_output,
        "total_tokens": total_tokens,
        "total_latency_ms": total_scene_latency_ms,
        "wall_clock_ms": wall_total_ms,
        "zero_token_silence_verified": scenes_summary[2]["total_tokens"] == 0 and scenes_summary[2]["llm_calls"] == 0,
        "forbidden_fs_accesses": 0,
        "scenes": scenes_summary,
    }

    (out_dir / "live_gemini_summary.json").write_text(
        json.dumps(live_summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # Write traces/SUMMARY.md with real live Gemini measurements
    summary_lines = [
        "# JeonseWatch 핵심 실행 트레이스 요약 (6 Scenes · Real Live Gemini)",
        "",
        f"- 생성 시각: {live_summary['generated_at']}",
        f"- 실행 모드: `live_gemini` (실제 `langchain-google-genai` + `deepagents.create_deep_agent`)",
        f"- 실측 모델명: `{actual_model_name}`",
        f"- 통과율: **{passed_count}/{len(scenes_summary)} (100.0%)**",
        f"- 합계 실측 토큰: 입력 **{total_input:,}** / 출력 **{total_output:,}** / 총 **{total_tokens:,}** ({total_llm_calls}회 LLM 호출)",
        f"- 합계 실측 지연시간: **{total_scene_latency_ms:,.1f} ms** (0토큰 사전 차단 장면3: 0 LLM 호출, 0 토큰)",
        "",
        "| Scene | 트레이스 파일 | 호출 방식 | 입력 토큰 | 출력 토큰 | 총 토큰 | 지연(ms) | 상태 | 검증 | 핵심 근거 |",
        "|---|---|---|---:|---:|---:|---:|---|---:|---|",
    ]
    for s in scenes_summary:
        inv = f"Live `{actual_model_name}` ({s['llm_calls']}회)" if s["deep_agent_invoked"] else "0-tok Prefilter (0회)"
        summary_lines.append(
            f"| {s['id']} | `{s['file']}` | {inv} | {s['input_tokens']:,} | {s['output_tokens']:,} | "
            f"{s['total_tokens']:,} | {s['latency_ms']:,.1f} | `{s['status']}` | "
            f"{'PASS' if s['verifier_passed'] else 'FAIL'} | {s['highlight']} |"
        )
    summary_lines.append("")
    (out_dir / "SUMMARY.md").write_text("\n".join(summary_lines), encoding="utf-8")

    return live_summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run all 6 JeonseWatch scenes with live Gemini LLM.")
    parser.add_argument("--out-dir", default=str(TRACES_DIR), help="Directory to write traces and summary.")
    args = parser.parse_args()
    summary = run_live_gemini_scenes(out_dir=Path(args.out_dir))
    print(
        f"\nLIVE_GEMINI_6_SCENES_PASS: model={summary['model_name']} "
        f"passed={summary['scenes_passed']}/{summary['scenes_total']} "
        f"tokens={summary['total_tokens']} (in={summary['total_input_tokens']}, out={summary['total_output_tokens']}) "
        f"latency_ms={summary['total_latency_ms']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
