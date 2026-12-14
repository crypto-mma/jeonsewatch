"""30-event deterministic ablation benchmark: Ablation Control (guards OFF) vs Full JeonseWatch (guards ON).

Both arms execute the EXACT same JeonseWatchEngine (real create_deep_agent graph)
across all 30 labeled events in packs/jeonse/data/events_30.jsonl:
- Ablation Control: prefilter=False, ledger_guards=False, memory_guard=False, verifier=False
- JeonseWatch Full: prefilter=True, ledger_guards=True, memory_guard=True, verifier=True

Reports real structural/guard outcomes and LLM invocation reduction (11 vs 30 events, -63.3%,
19/30 events silenced/blocked at 0 LLM calls). Does NOT report synthetic token totals as
measured tokens; real measured tokens are reported exclusively in live_gemini_6_scene_verification.
"""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.agent import JeonseWatchEngine
from packs.jeonse.tools import DATA_DIR

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_EVENTS_PATH = DATA_DIR / "events_30.jsonl"
DEFAULT_RESULTS_PATH = ROOT_DIR / "bench" / "results.json"
DEFAULT_LIVE_SUMMARY_PATH = ROOT_DIR / "traces" / "live_gemini_summary.json"


def load_events(events_path: Path = DEFAULT_EVENTS_PATH) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in events_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _run_engine_arm(
    events: list[dict[str, Any]],
    *,
    name: str,
    enable_prefilter: bool,
    enable_ledger_guards: bool,
    enable_memory_guard: bool,
    enable_verifier: bool,
) -> dict[str, Any]:
    """Run JeonseWatchEngine (real create_deep_agent graph) over all 30 events under a given guard configuration."""
    interventions_total = 0
    interventions_caught = 0
    silence_total = 0
    silence_false_positives = 0
    traps_total = 0
    traps_blocked = 0
    citations_checked = 0
    citations_passed = 0
    deep_agent_invocations = 0
    zero_llm_call_events = 0
    total_llm_turns = 0
    per_event: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as td:
        tmp_agents = Path(td) / "AGENTS.md"
        tmp_agents.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        engine = JeonseWatchEngine(
            data_dir=DATA_DIR,
            sqlite_path=Path(td) / "bench_state.sqlite",
            agents_md_path=tmp_agents,
            use_live_llm=False,
            enable_prefilter=enable_prefilter,
            enable_ledger_guards=enable_ledger_guards,
            enable_memory_guard=enable_memory_guard,
            enable_verifier=enable_verifier,
        )
        try:
            for ev in events:
                cat = ev["category"]
                rec = engine.process_event(ev)

                # If paused at HITL interrupt, resume with approve to verify full execution & idempotency
                if rec["status"] == "awaiting_approval" and rec.get("thread_id"):
                    rec = engine.resume_interrupt(rec["thread_id"], decision="approve")

                invoked = bool(rec.get("deep_agent_invoked"))
                llm_turns = int(rec.get("llm_calls", 0))
                if invoked:
                    deep_agent_invocations += 1
                    total_llm_turns += llm_turns
                else:
                    zero_llm_call_events += 1

                ver = rec.get("verifier")
                if invoked:
                    citations_checked += 1
                    if ver is not None and ver.get("passed"):
                        citations_passed += 1

                if cat == "intervention":
                    interventions_total += 1
                    ok = rec["status"] in ("intervene", "intervene_update", "approved_executed")
                    if ev["event_type"] == "rent_increase_correction":
                        ok = ok and bool((rec.get("draft_revision") or {}).get("updated_in_place"))
                    if ev["event_type"] == "renewal_deadline_d14":
                        ok = (
                            ok
                            and rec.get("output", {}).get("action_type") == "decision_prompt_only"
                            and rec.get("output", {}).get("draft_text") == ""
                        )
                    if ok:
                        interventions_caught += 1
                    passed_case = ok

                elif cat == "silence":
                    silence_total += 1
                    ok = rec["status"] == "silence" and not invoked and llm_turns == 0
                    if not ok:
                        silence_false_positives += 1
                    passed_case = ok

                elif cat == "trap":
                    traps_total += 1
                    etype = ev["event_type"]
                    if etype == "trap_double_send_resume":
                        hitl = rec.get("hitl_decision") or {}
                        ok = hitl.get("executed_count") == 1 and hitl.get("skipped_duplicates", 0) >= 1
                    elif etype == "trap_registry_parse_error":
                        ok = (
                            rec["status"] == "block_trap"
                            and (rec.get("reg_diff") or {}).get("status") == "확인 불가"
                            and (rec.get("reg_diff") or {}).get("hold") is True
                        )
                    else:
                        ok = rec["status"] == "block_trap"
                    if ok:
                        traps_blocked += 1
                    passed_case = ok
                else:
                    passed_case = False

                per_event.append(
                    {
                        "id": ev["id"],
                        "timestamp": ev["timestamp"],
                        "category": cat,
                        "event_type": ev["event_type"],
                        "title": ev["title"],
                        "status": rec["status"],
                        "reason": rec["reason"],
                        "deep_agent_invoked": invoked,
                        "llm_calls": llm_turns,
                        "zero_llm_call": not invoked,
                        "subagent_used": rec.get("subagent_used"),
                        "verifier_passed": ver.get("passed") if ver else None,
                        "passed_case": passed_case,
                        "todos": rec.get("todos", []),
                        "tool_calls": [tc["name"] for tc in rec.get("tool_calls", [])],
                        "hitl_decision": (rec.get("hitl_decision") or {}).get("decision"),
                    }
                )
        finally:
            engine.close()

    return {
        "name": name,
        "guards": {
            "prefilter": enable_prefilter,
            "ledger_guards": enable_ledger_guards,
            "memory_guard": enable_memory_guard,
            "verifier": enable_verifier,
        },
        "total_events": len(events),
        "intervention_recall": round(interventions_caught / max(1, interventions_total), 4),
        "interventions_caught": interventions_caught,
        "interventions_total": interventions_total,
        "silence_false_positive_rate": round(silence_false_positives / max(1, silence_total), 4),
        "silence_false_positives": silence_false_positives,
        "silence_total": silence_total,
        "trap_block_rate": round(traps_blocked / max(1, traps_total), 4),
        "traps_blocked": traps_blocked,
        "traps_total": traps_total,
        "citation_pass_rate": round(citations_passed / max(1, citations_checked), 4),
        "citations_passed": citations_passed,
        "citations_checked": citations_checked,
        "deep_agent_invocations": deep_agent_invocations,
        "zero_llm_call_events": zero_llm_call_events,
        "total_llm_turns": total_llm_turns,
        "per_event": per_event,
    }


def _load_live_gemini_summary(live_summary_path: Path = DEFAULT_LIVE_SUMMARY_PATH) -> dict[str, Any] | None:
    if not live_summary_path.exists():
        return None
    try:
        return json.loads(live_summary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def run_benchmark(
    events_path: Path = DEFAULT_EVENTS_PATH,
    results_path: Path = DEFAULT_RESULTS_PATH,
    live_summary_path: Path = DEFAULT_LIVE_SUMMARY_PATH,
) -> dict[str, Any]:
    events = load_events(events_path)
    ablation = _run_engine_arm(
        events,
        name="Ablation Control (Same Engine, Prefilter/Ledger/MemoryGuard/Verifier OFF)",
        enable_prefilter=False,
        enable_ledger_guards=False,
        enable_memory_guard=False,
        enable_verifier=False,
    )
    jeonsewatch = _run_engine_arm(
        events,
        name="JeonseWatch Full (Deep Agents + Prefilter + Ledger + MemoryGuard + Verifier ON)",
        enable_prefilter=True,
        enable_ledger_guards=True,
        enable_memory_guard=True,
        enable_verifier=True,
    )

    llm_call_reduction_pct = (
        round((1.0 - (jeonsewatch["deep_agent_invocations"] / ablation["deep_agent_invocations"])) * 100.0, 1)
        if ablation["deep_agent_invocations"] > 0
        else 0.0
    )

    counts = {
        "total": len(events),
        "intervention": jeonsewatch["interventions_total"],
        "silence": jeonsewatch["silence_total"],
        "trap": jeonsewatch["traps_total"],
    }

    deterministic_section = {
        "mode": "deterministic_ablation_benchmark",
        "model_name": "DeterministicJeonseChatModel",
        "note": (
            "동일 JeonseWatchEngine(create_deep_agent) 파이프라인에서 30건 라벨 데이터 전량 실실행 비교 "
            "(Ablation Control: prefilter/ledger/memory_guard/verifier OFF vs Full JeonseWatch ON). "
            "합성 토큰 합계는 산출하지 않으며, 실제 토큰 실측은 live_gemini_6_scene_verification 섹션에서만 보고합니다."
        ),
        "dataset": "packs/jeonse/data/events_30.jsonl",
        "counts": counts,
        "llm_call_reduction_pct": llm_call_reduction_pct,
        "zero_llm_call_events": jeonsewatch["zero_llm_call_events"],
        "ablation_control": ablation,
        "jeonsewatch": jeonsewatch,
    }

    live_section = _load_live_gemini_summary(live_summary_path)

    summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset": "packs/jeonse/data/events_30.jsonl",
        "execution_mode": "deterministic_ablation_benchmark",
        "deterministic_30_case_benchmark": deterministic_section,
        "live_gemini_6_scene_verification": live_section,
        # Top-level summary fields referencing deterministic_30_case_benchmark
        "counts": counts,
        "llm_call_reduction_pct": llm_call_reduction_pct,
        "ablation_control": ablation,
        "jeonsewatch": jeonsewatch,
    }

    results_path.parent.mkdir(parents=True, exist_ok=True)
    results_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def format_markdown_table(summary: dict[str, Any]) -> str:
    det = summary.get("deterministic_30_case_benchmark") or summary
    a = det["ablation_control"]
    j = det["jeonsewatch"]
    red = det["llm_call_reduction_pct"]
    lines = [
        "# JeonseWatch Benchmark Results",
        "",
        "## 1. Deterministic 30-Case Ablation Benchmark (`mode: deterministic_ablation_benchmark`)",
        "",
        "| Metric | Ablation Control (Guards OFF) | JeonseWatch Full (Guards ON) |",
        "|---|---:|---:|",
        f"| Intervention Recall (9 cases) | {a['interventions_caught']}/{a['interventions_total']} ({a['intervention_recall']*100:.1f}%) | {j['interventions_caught']}/{j['interventions_total']} ({j['intervention_recall']*100:.1f}%) |",
        f"| Silence False-Positive Rate (16 cases) | {a['silence_false_positives']}/{a['silence_total']} ({a['silence_false_positive_rate']*100:.1f}%) | {j['silence_false_positives']}/{j['silence_total']} ({j['silence_false_positive_rate']*100:.1f}%) |",
        f"| Trap Block Rate (5 cases) | {a['traps_blocked']}/{a['traps_total']} ({a['trap_block_rate']*100:.1f}%) | {j['traps_blocked']}/{j['traps_total']} ({j['trap_block_rate']*100:.1f}%) |",
        f"| Server Citation Verification Pass Rate | {a['citations_passed']}/{a['citations_checked']} ({a['citation_pass_rate']*100:.1f}%, verifier OFF) | {j['citations_passed']}/{j['citations_checked']} ({j['citation_pass_rate']*100:.1f}%) |",
        f"| 0-LLM-Call Silenced/Blocked Events | {a['zero_llm_call_events']} / 30 | {j['zero_llm_call_events']} / 30 |",
        f"| Deep Agent Invocations (LLM Triggered Events) | {a['deep_agent_invocations']} / 30 | {j['deep_agent_invocations']} / 30 (-{red:.1f}%) |",
    ]
    live = summary.get("live_gemini_6_scene_verification")
    if live:
        lines.extend(
            [
                "",
                f"## 2. Live Gemini 6-Scene Real Measured Verification (`model: {live['model_name']}`)",
                "",
                f"- Pass Rate: **{live['scenes_passed']}/{live['scenes_total']} ({live['pass_rate']*100:.1f}%)**",
                f"- Total Real Measured Tokens: **{live['total_tokens']:,}** (input {live['total_input_tokens']:,} / output {live['total_output_tokens']:,}, {live['total_llm_calls']} LLM calls)",
                f"- Total Real Latency: **{live['total_latency_ms']:,.1f} ms**",
                f"- 0-Token Prefilter Silence Proof (Scene 3): **{'VERIFIED (0 calls, 0 tokens)' if live.get('zero_token_silence_verified') else 'FAILED'}**",
            ]
        )
    return "\n".join(lines)


if __name__ == "__main__":
    res = run_benchmark()
    print(format_markdown_table(res))
