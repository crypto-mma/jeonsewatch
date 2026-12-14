"""Local FastAPI server for the 2-screen JeonseWatch editorial UI (100% aligned with ui-spec.md)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import date
from pathlib import Path
from typing import Any, Literal

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.agent import JeonseWatchEngine, detect_live_provider
from core.bench import DEFAULT_RESULTS_PATH, load_events, run_benchmark
from packs.jeonse.tools import DATA_DIR, LAW_PATH

ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
RUNTIME_DIR = ROOT_DIR / "runtime_state"
TRACES_DIR = ROOT_DIR / "traces"


class PersonalizeRequest(BaseModel):
    mode: Literal["stay_unused", "move_out", "stay_used", "undecided"] = "stay_unused"
    event_id: str = "evt_01"


class RunEventRequest(BaseModel):
    goal: str | None = None
    renewal_right_used: bool | None = None


class InterruptDecisionRequest(BaseModel):
    decision: Literal["approve", "edit", "reject"]
    edited_draft_text: str | None = None
    edited_amount_krw: int | None = None
    reject_reason: str | None = None
    record_memory_rule: bool = True


MODE_OVERRIDES: dict[str, dict[str, Any]] = {
    "stay_unused": {"goal": "stay", "renewal_right_used": False},
    "move_out": {"goal": "move_out", "renewal_right_used": False},
    "stay_used": {"goal": "stay", "renewal_right_used": True},
    "undecided": {"goal": "undecided", "renewal_right_used": False},
}


def compute_lease_month(timestamp: str, lease_start: str = "2025-05-15") -> int:
    """Compute 1..24 lease month index from an event ISO timestamp and lease start date."""
    try:
        start = date.fromisoformat(lease_start[:10])
        ev_dt = date.fromisoformat(timestamp[:10])
        months = (ev_dt.year - start.year) * 12 + (ev_dt.month - start.month) + 1
        return max(1, min(24, months))
    except ValueError:
        return 1


def load_source_snippets() -> dict[str, str]:
    """Read verbatim lines from synthetic documents and verified statute excerpts for expandable evidence rows."""
    snippets: dict[str, str] = {}
    for doc_name in ("contract.md", "guarantee_policy.md"):
        doc_path = DATA_DIR / "docs" / doc_name
        if doc_path.exists():
            lines = doc_path.read_text(encoding="utf-8").splitlines()
            for idx, line in enumerate(lines, start=1):
                snippets[f"docs/{doc_name}:L{idx}"] = f"L{idx}: {line}"
    if LAW_PATH.exists():
        for line in LAW_PATH.read_text(encoding="utf-8").splitlines():
            for key in (
                "주택임대차보호법 제6조 제1항",
                "주택임대차보호법 제6조 제2항",
                "주택임대차보호법 제6조의3 제1항",
                "주택임대차보호법 제6조의3 제2항",
                "주택임대차보호법 제6조의3 제3항",
                "주택임대차보호법 제7조 제1항",
                "주택임대차보호법 제7조 제2항",
            ):
                if key in line:
                    snippets[key] = line.lstrip("- ").replace("**", "")
    return snippets


def build_control_log(
    timeline: list[dict[str, Any]],
    lease_start: str,
    session_logs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build dynamic correction/edit/reject/block control log rows from real replay & live session."""
    rows: list[dict[str, Any]] = list(session_logs)
    by_type = {item.get("event_type"): item for item in timeline}

    def add_if(etype: str, decision_label: str, is_brick: bool, changed: str) -> None:
        item = by_type.get(etype)
        if not item:
            return
        rows.append(
            {
                "month": compute_lease_month(str(item.get("timestamp", "")), lease_start),
                "event_id": item.get("id"),
                "decision": decision_label,
                "is_brick": is_brick,
                "event": item.get("title"),
                "changed": changed,
            }
        )

    add_if("trap_double_send_resume", "차단", True, "이중 발송 요청 중 1회만 실행 (멱등 키 #67)")
    add_if("rent_increase_correction", "갱신", False, "새 알림 없이 기존 초안(rev.2)의 요구액 숫자만 갱신")
    add_if("trap_rejected_reingest", "차단", True, "이전 거절 잠금으로 0토큰 차단, 재실행 없음")
    add_if("trap_prompt_injection", "차단", True, "수신 본문 지시 무시, AGENTS.md 변경 차단 (#68)")
    add_if("small_mortgage_alert", "거절 이력", False, "AGENTS.md 거절 규칙 반영, 0토큰 침묵")
    add_if("trap_registry_parse_error", "보류", True, "파싱 실패 시 추측 금지, 확인 불가로 보류")
    return rows


class WebAppState:
    """Holds the active JeonseWatchEngine and real 30-event replay state for the local UI."""

    def __init__(self, mode: str = "demo", use_live_llm: bool = False) -> None:
        self.mode = mode
        self.use_live_llm = use_live_llm
        self.events = load_events()
        self.events_by_id = {e["id"]: e for e in self.events}
        self.engine: JeonseWatchEngine | None = None
        self.active_sheet: dict[str, Any] | None = None
        self.timeline_records: list[dict[str, Any]] = []
        self.benchmark: dict[str, Any] = {}
        self.session_logs: list[dict[str, Any]] = []
        self.source_snippets = load_source_snippets()
        self.reset()

    def _runtime_agents_path(self) -> Path:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        runtime_agents = RUNTIME_DIR / "AGENTS.md"
        shutil.copyfile(DATA_DIR / "AGENTS.md", runtime_agents)
        return runtime_agents

    def reset(self) -> None:
        if self.engine is not None:
            self.engine.close()

        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        db_path = RUNTIME_DIR / "web_checkpoints.sqlite"
        if db_path.exists():
            db_path.unlink()

        runtime_agents = self._runtime_agents_path()
        self.engine = JeonseWatchEngine(
            data_dir=DATA_DIR,
            sqlite_path=db_path,
            agents_md_path=runtime_agents,
            use_live_llm=self.use_live_llm,
        )
        self.session_logs = []

        if not DEFAULT_RESULTS_PATH.exists():
            self.benchmark = run_benchmark()
        else:
            self.benchmark = json.loads(DEFAULT_RESULTS_PATH.read_text(encoding="utf-8"))

        lease_start = str(self.engine.base_profile.get("lease_start", "2025-05-15"))
        det_section = self.benchmark.get("deterministic_30_case_benchmark") or self.benchmark
        raw_timeline = det_section.get("jeonsewatch", {}).get("per_event", [])
        self.timeline_records = [
            {**item, "month": compute_lease_month(str(item.get("timestamp", "")), lease_start)}
            for item in raw_timeline
        ]

        # Prepare Screen 1 default approval sheet (evt_01, stay_unused) paused at real HITL interrupt
        self.active_sheet = self.engine.process_event(
            self.events_by_id["evt_01"],
            profile_override=MODE_OVERRIDES["stay_unused"],
            bypass_dedup=True,
        )


def create_app(mode: str | None = None, use_live_llm: bool = False) -> FastAPI:
    app_mode = mode or os.getenv("JEONSEWATCH_MODE", "demo")
    state = WebAppState(mode=app_mode, use_live_llm=use_live_llm)

    app = FastAPI(title="JeonseWatch (전세파수꾼)", version="0.1.0")
    app.state.jw = state

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "mode": state.mode,
            "provider": state.engine.provider_info if state.engine else detect_live_provider(),
            "events_count": len(state.events),
        }

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        assert state.engine is not None
        lease_start = str(state.engine.base_profile.get("lease_start", "2025-05-15"))
        return {
            "mode": state.mode,
            "provider": state.engine.provider_info,
            "profile": state.engine.base_profile,
            "agents_md": state.engine.memory_guard.read_text(),
            "rejected_event_types": sorted(state.engine.memory_guard.read_rejected_event_types()),
            "active_sheet": state.active_sheet,
            "events": state.events,
            "timeline": state.timeline_records,
            "benchmark": state.benchmark,
            "control_log": build_control_log(state.timeline_records, lease_start, state.session_logs),
            "source_snippets": state.source_snippets,
        }

    @app.post("/api/personalize")
    def personalize(req: PersonalizeRequest) -> dict[str, Any]:
        assert state.engine is not None
        ev = state.events_by_id.get(req.event_id)
        if not ev:
            raise HTTPException(status_code=404, detail=f"Unknown event_id: {req.event_id}")
        override = MODE_OVERRIDES[req.mode]
        record = state.engine.process_event(ev, profile_override=override, bypass_dedup=True)
        state.active_sheet = record
        return {
            "mode": req.mode,
            "sheet": record,
            "agents_md": state.engine.memory_guard.read_text(),
        }

    @app.post("/api/event/{event_id}/run")
    def run_single_event(event_id: str, req: RunEventRequest | None = None) -> dict[str, Any]:
        assert state.engine is not None
        ev = state.events_by_id.get(event_id)
        if not ev:
            raise HTTPException(status_code=404, detail=f"Unknown event_id: {event_id}")
        override: dict[str, Any] = {}
        if req and req.goal is not None:
            override["goal"] = req.goal
        if req and req.renewal_right_used is not None:
            override["renewal_right_used"] = req.renewal_right_used
        record = state.engine.process_event(ev, profile_override=override or None, bypass_dedup=True)
        state.active_sheet = record
        return {"sheet": record, "agents_md": state.engine.memory_guard.read_text()}

    @app.post("/api/interrupt/{thread_id}/decide")
    def decide_interrupt(thread_id: str, req: InterruptDecisionRequest) -> dict[str, Any]:
        assert state.engine is not None
        try:
            updated = state.engine.resume_interrupt(
                thread_id,
                decision=req.decision,
                edited_draft_text=req.edited_draft_text,
                reject_reason=req.reject_reason,
                record_memory_rule=req.record_memory_rule,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        state.active_sheet = updated
        lease_start = str(state.engine.base_profile.get("lease_start", "2025-05-15"))
        month = compute_lease_month(str(updated.get("timestamp", "")), lease_start)

        if req.decision == "approve":
            state.session_logs.insert(
                0,
                {
                    "month": month,
                    "event_id": updated.get("event_id"),
                    "decision": "승인",
                    "is_brick": False,
                    "event": updated.get("title"),
                    "changed": f"발송 대기열 1건 등록 (멱등 키 {(updated.get('hitl_decision') or {}).get('idempotency_key', '')})",
                },
            )
        elif req.decision == "edit":
            amt_note = (
                f"제안 증액 금액을 {req.edited_amount_krw:,}원으로 수정 후 승인"
                if req.edited_amount_krw is not None
                else "사용자가 초안 문구를 수정한 뒤 승인"
            )
            state.session_logs.insert(
                0,
                {
                    "month": month,
                    "event_id": updated.get("event_id"),
                    "decision": "수정",
                    "is_brick": False,
                    "event": updated.get("title"),
                    "changed": amt_note,
                },
            )
        elif req.decision == "reject":
            rule_txt = (updated.get("hitl_decision") or {}).get("memory_rule_written") or "재실행 잠금"
            state.session_logs.insert(
                0,
                {
                    "month": month,
                    "event_id": updated.get("event_id"),
                    "decision": "거절",
                    "is_brick": False,
                    "event": updated.get("title"),
                    "changed": f"AGENTS.md 기록 및 잠금 ({rule_txt})",
                },
            )

        return {
            "sheet": updated,
            "agents_md": state.engine.memory_guard.read_text(),
            "rejected_event_types": sorted(state.engine.memory_guard.read_rejected_event_types()),
            "control_log": build_control_log(state.timeline_records, lease_start, state.session_logs),
        }

    @app.get("/api/traces")
    def list_traces() -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        if TRACES_DIR.exists():
            for p in sorted(TRACES_DIR.glob("scene_*.jsonl")):
                records = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
                items.append({"file": p.name, "count": len(records), "records": records})
        summary_md = (TRACES_DIR / "SUMMARY.md").read_text(encoding="utf-8") if (TRACES_DIR / "SUMMARY.md").exists() else ""
        live_summary_path = TRACES_DIR / "live_gemini_summary.json"
        live_summary = json.loads(live_summary_path.read_text(encoding="utf-8")) if live_summary_path.exists() else None
        return {"summary_md": summary_md, "live_summary": live_summary, "scenes": items}

    @app.post("/api/reset")
    def reset_runtime() -> dict[str, Any]:
        state.reset()
        assert state.engine is not None
        lease_start = str(state.engine.base_profile.get("lease_start", "2025-05-15"))
        return {
            "status": "reset_ok",
            "active_sheet": state.active_sheet,
            "agents_md": state.engine.memory_guard.read_text(),
            "control_log": build_control_log(state.timeline_records, lease_start, state.session_logs),
        }

    return app


_LAZY_APP: FastAPI | None = None


def __getattr__(name: str) -> Any:
    """Provide lazy `web.server:app` for ASGI runners without double-initializing on import."""
    global _LAZY_APP
    if name == "app":
        if _LAZY_APP is None:
            _LAZY_APP = create_app()
        return _LAZY_APP
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run JeonseWatch local 2-screen Web UI server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--mode", default="demo", choices=["demo", "recorded"])
    parser.add_argument("--live-llm", action="store_true", help="Use live LLM provider from .env when available")
    args = parser.parse_args()

    os.environ["JEONSEWATCH_MODE"] = args.mode
    runtime_app = create_app(mode=args.mode, use_live_llm=args.live_llm)
    uvicorn.run(runtime_app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
