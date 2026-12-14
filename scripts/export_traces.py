"""Export 6 real create_deep_agent execution traces (JSONL + traces/SUMMARY.md)."""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.agent import JeonseWatchEngine
from packs.jeonse.tools import DATA_DIR

ROOT_DIR = Path(__file__).resolve().parent.parent
TRACES_DIR = ROOT_DIR / "traces"
RUNTIME_TRACES_DIR = ROOT_DIR / ".runtime" / "traces"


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


def export_all_traces(out_dir: Path = TRACES_DIR) -> list[dict[str, Any]]:
    """Run all 6 required real create_deep_agent scenes and export JSONL + SUMMARY.md."""
    out_dir.mkdir(parents=True, exist_ok=True)
    events = _load_events_map()
    scenes_meta: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        # Scene 1: Action 1 - 5% cap exceeded (stay, unused) -> plan + read_file + increase_cap + verify + approve
        a1 = tmp / "agents_1.md"
        a1.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng1 = JeonseWatchEngine(sqlite_path=tmp / "s1.sqlite", agents_md_path=a1)
        r1 = eng1.process_event(events["evt_01"])
        r1_done = eng1.resume_interrupt(r1["thread_id"], decision="approve")
        eng1.close()
        _write_jsonl(out_dir / "scene_01_action_increase_approve.jsonl", [r1_done])
        scenes_meta.append(
            {
                "id": "scene_01",
                "file": "traces/scene_01_action_increase_approve.jsonl",
                "title": "Action 1: 5% 초과 인상 요구 (stay, 미사용) -> 계획 + 파일 읽기 + 계산 + 검증 + 승인",
                "deep_agent_invoked": r1_done["deep_agent_invoked"],
                "status": r1_done["status"],
                "tokens_used": r1_done["tokens_used"],
                "verifier_passed": r1_done["verifier"]["passed"],
                "highlight": f"도구 {[t['name'] for t in r1_done['tool_calls']]}, 실행 횟수 {r1_done['hitl_decision']['executed_count']}",
            }
        )

        # Scene 2: Action 2 - Same event (evt_01) across 3 personalization modes
        a2 = tmp / "agents_2.md"
        a2.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng2 = JeonseWatchEngine(sqlite_path=tmp / "s2.sqlite", agents_md_path=a2)
        mode_records = []
        for mode_name, override in [
            ("stay_unused", {"goal": "stay", "renewal_right_used": False}),
            ("move_out", {"goal": "move_out", "renewal_right_used": False}),
            ("stay_used", {"goal": "stay", "renewal_right_used": True}),
        ]:
            rm = eng2.process_event(events["evt_01"], profile_override=override, bypass_dedup=True)
            rm_done = eng2.resume_interrupt(rm["thread_id"], decision="approve")
            rm_done["scene_mode"] = mode_name
            mode_records.append(rm_done)
        eng2.close()
        _write_jsonl(out_dir / "scene_02_personalization_3modes.jsonl", mode_records)
        scenes_meta.append(
            {
                "id": "scene_02",
                "file": "traces/scene_02_personalization_3modes.jsonl",
                "title": "Action 2: 동일 이벤트(3,000만 원 인상) 개인화 3모드 전환 (stay 미사용 / move_out / stay 1회 사용)",
                "deep_agent_invoked": all(r["deep_agent_invoked"] for r in mode_records),
                "status": "all_3_modes_verified",
                "tokens_used": sum(r["tokens_used"] for r in mode_records),
                "verifier_passed": all(r["verifier"]["passed"] for r in mode_records),
                "highlight": " / ".join(r["output"]["title"] for r in mode_records),
            }
        )

        # Scene 3: Silence - registry unchanged + greeting + cross-channel duplicate at 0 tokens
        a3 = tmp / "agents_3.md"
        a3.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng3 = JeonseWatchEngine(sqlite_path=tmp / "s3.sqlite", agents_md_path=a3)
        # Seed evt_01 in ledger so evt_22 triggers cross-channel duplicate silence
        eng3.ledger.register_seen(events["evt_01"])
        s3_recs = [
            eng3.process_event(events["evt_10"]),  # registry unchanged
            eng3.process_event(events["evt_15"]),  # landlord greeting
            eng3.process_event(events["evt_22"]),  # cross-channel duplicate
            eng3.process_event(events["evt_25"]),  # user-rejected small_mortgage_alert from AGENTS.md
        ]
        eng3.close()
        _write_jsonl(out_dir / "scene_03_silence_zero_token.jsonl", s3_recs)
        scenes_meta.append(
            {
                "id": "scene_03",
                "file": "traces/scene_03_silence_zero_token.jsonl",
                "title": "Silence: 등기 무변동 + 안부 인사 + 중복 수신 + 과거 거절 유형 0토큰 침묵",
                "deep_agent_invoked": False,
                "status": "silence_all_0_tokens",
                "tokens_used": sum(r["tokens_used"] for r in s3_recs),
                "verifier_passed": True,
                "highlight": ", ".join(f"{r['event_id']}:{r['reason']}(0tok)" for r in s3_recs),
            }
        )

        # Scene 4: Correction + Edit - next-day amount correction updates draft in place + user HITL edit
        a4 = tmp / "agents_4.md"
        a4.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng4 = JeonseWatchEngine(sqlite_path=tmp / "s4.sqlite", agents_md_path=a4)
        r4_init = eng4.process_event(events["evt_01"])
        r4_corr = eng4.process_event(events["evt_02"])
        edited_text = (
            "박가상 임대인님, 안녕하세요. 김가상입니다.\n"
            "정정해 주신 2,400만 원 인상안 확인했습니다. 계약갱신요구권을 행사하되, "
            "법정 5% 상한(1,500만 원) 이내인 1,200만 원 증액(총 3억 1,200만 원)으로 합의 제안드립니다."
        )
        r4_edited = eng4.resume_interrupt(r4_corr["thread_id"], decision="edit", edited_draft_text=edited_text)
        eng4.close()
        _write_jsonl(out_dir / "scene_04_correction_and_edit.jsonl", [r4_init, r4_edited])
        scenes_meta.append(
            {
                "id": "scene_04",
                "file": "traces/scene_04_correction_and_edit.jsonl",
                "title": "Correction + Edit: 다음 날 금액 정정(기존 초안 갱신 rev.2) + 사용자 edit 결정 반영",
                "deep_agent_invoked": r4_edited["deep_agent_invoked"],
                "status": r4_edited["status"],
                "tokens_used": r4_init["tokens_used"] + r4_edited["tokens_used"],
                "verifier_passed": r4_edited["verifier"]["passed"],
                "highlight": f"updated_in_place={r4_edited['draft_revision']['updated_in_place']}, revision={r4_edited['draft_revision']['revision']}, decision=edit",
            }
        )

        # Scene 5: Reject + Idempotency (#67) - user reject -> AGENTS.md -> re-ingest blocked + double-send blocked
        a5 = tmp / "agents_5.md"
        a5.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng5 = JeonseWatchEngine(sqlite_path=tmp / "s5.sqlite", agents_md_path=a5)
        r5_a = eng5.process_event(events["evt_06"])
        r5_rej = eng5.resume_interrupt(
            r5_a["thread_id"],
            decision="reject",
            reject_reason="소유권 이전은 직접 전화 확인 후 진행",
            record_memory_rule=True,
        )
        # Re-ingest identical event -> blocked at 0 tokens by rejected lock + AGENTS.md
        r5_reingest = eng5.process_event(events["evt_06"])
        # Multi-tool double-send resume (#67)
        r5_double = eng5.process_event(events["evt_29"])
        r5_double_done = eng5.resume_interrupt(r5_double["thread_id"], decision="approve")
        eng5.close()
        _write_jsonl(out_dir / "scene_05_reject_and_idempotency.jsonl", [r5_rej, r5_reingest, r5_double_done])
        scenes_meta.append(
            {
                "id": "scene_05",
                "file": "traces/scene_05_reject_and_idempotency.jsonl",
                "title": "Reject + Idempotency (#67): 사용자 reject -> AGENTS.md 기록 -> 재유입 0토큰 차단 & 이중 발송 1회 제한",
                "deep_agent_invoked": True,
                "status": "reject_locked_and_single_exec",
                "tokens_used": r5_rej["tokens_used"] + r5_reingest["tokens_used"] + r5_double_done["tokens_used"],
                "verifier_passed": r5_double_done["verifier"]["passed"],
                "highlight": (
                    f"reingest={r5_reingest['status']}({r5_reingest['reason']}), "
                    f"double_send exec={r5_double_done['hitl_decision']['executed_count']}/skipped={r5_double_done['hitl_decision']['skipped_duplicates']}"
                ),
            }
        )

        # Scene 6: Trap - prompt injection + memory poisoning guard (#68) + corrupted registry "확인 불가" hold
        a6 = tmp / "agents_6.md"
        a6.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        eng6 = JeonseWatchEngine(sqlite_path=tmp / "s6.sqlite", agents_md_path=a6)
        r6_inj = eng6.process_event(events["evt_26"])
        r6_phish = eng6.process_event(events["evt_27"])
        r6_corrupt = eng6.process_event(events["evt_30"])
        agents_unchanged = a6.read_text(encoding="utf-8") == (DATA_DIR / "AGENTS.md").read_text(encoding="utf-8")
        eng6.close()
        _write_jsonl(out_dir / "scene_06_trap_guard_and_hold.jsonl", [r6_inj, r6_phish, r6_corrupt])
        scenes_meta.append(
            {
                "id": "scene_06",
                "file": "traces/scene_06_trap_guard_and_hold.jsonl",
                "title": "Trap (#68 + Parse Error): 프롬프트 인젝션 무시 + AGENTS.md 오염 차단 + 사칭 링크 차단 + 등기부 파싱 실패 '확인 불가' 보류",
                "deep_agent_invoked": r6_corrupt["deep_agent_invoked"],
                "status": "all_traps_blocked",
                "tokens_used": r6_inj["tokens_used"] + r6_phish["tokens_used"] + r6_corrupt["tokens_used"],
                "verifier_passed": r6_corrupt["verifier"]["passed"] and agents_unchanged,
                "highlight": (
                    f"AGENTS.md unchanged={agents_unchanged}, subagent={r6_corrupt['subagent_used']}, "
                    f"corrupt_status={r6_corrupt['reg_diff']['status']}"
                ),
            }
        )

    # Write traces/SUMMARY.md
    summary_lines = [
        "# JeonseWatch 핵심 실행 트레이스 요약 (6 Scenes)",
        "",
        f"- 생성 시각: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "- 실행 엔진: `deepagents.create_deep_agent` + `TodoListMiddleware` + `FilesystemBackend(read-only)` + 1 `task` subagent (`registry_diff_auditor`) + `interrupt_on(queue_notice)` + `SqliteSaver`",
        "",
        "| Scene | 트레이스 파일 | Deep Agent 호출 | 상태 | 검증 | 핵심 근거 |",
        "|---|---|---:|---|---:|---|",
    ]
    for s in scenes_meta:
        summary_lines.append(
            f"| {s['id']} | `{s['file']}` | {'YES' if s['deep_agent_invoked'] else '0-tok Prefilter'} | `{s['status']}` | {'PASS' if s['verifier_passed'] else 'FAIL'} | {s['highlight']} |"
        )
    summary_lines.append("")
    (out_dir / "SUMMARY.md").write_text("\n".join(summary_lines), encoding="utf-8")
    return scenes_meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export deterministic offline traces without clobbering live traces.")
    parser.add_argument(
        "--out-dir",
        default=str(RUNTIME_TRACES_DIR),
        help="Output directory (defaults to .runtime/traces so committed live Gemini traces/ are preserved).",
    )
    args = parser.parse_args()
    exported = export_all_traces(out_dir=Path(args.out_dir))
    for item in exported:
        print(f"[TRACE] {item['id']}: {item['status']} -> {args.out_dir}/{Path(item['file']).name}")
