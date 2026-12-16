"""Tests for the 2-screen FastAPI web UI routes and 30-case benchmark runner."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.bench import run_benchmark
from web.server import create_app


def test_web_ui_endpoints_and_hitl_flows() -> None:
    app = create_app(mode="recorded", use_live_llm=False)
    client = TestClient(app)

    html = client.get("/")
    assert html.status_code == 200
    assert 'rel="icon" href="data:,"' in html.text
    assert "가동했어요." in html.text
    assert "가동했습니다." not in html.text
    assert "mobile-sec-row" not in html.text
    app_js_src = (Path(__file__).resolve().parent.parent / "web" / "static" / "app.js").read_text(encoding="utf-8")
    assert 'status: "D-120"' not in app_js_src
    assert 'return "D-58"' in app_js_src
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["events_count"] == 30

    st = client.get("/api/state")
    assert st.status_code == 200
    payload = st.json()
    assert len(payload["timeline"]) == 30
    assert payload["active_sheet"]["status"] == "awaiting_approval"

    # 1. Personalization 3 modes -> 3 distinct documents
    r_stay = client.post("/api/personalize", json={"mode": "stay_unused", "event_id": "evt_01"}).json()
    r_move = client.post("/api/personalize", json={"mode": "move_out", "event_id": "evt_01"}).json()
    r_used = client.post("/api/personalize", json={"mode": "stay_used", "event_id": "evt_01"}).json()
    assert "1,500만 원 이내" in r_stay["sheet"]["output"]["draft_text"]
    assert "만기 퇴거" in r_move["sheet"]["output"]["draft_text"]
    assert "[참고 비교]" not in r_used["sheet"]["output"]["draft_text"]
    assert any("예상 이사 비용" in n for n in r_used["sheet"]["output"].get("internal_notes", []))

    # 2. HITL Approve
    tid_approve = r_stay["sheet"]["thread_id"]
    dec_ap = client.post(f"/api/interrupt/{tid_approve}/decide", json={"decision": "approve"})
    assert dec_ap.status_code == 200
    assert dec_ap.json()["sheet"]["status"] == "approved_executed"
    assert dec_ap.json()["sheet"]["hitl_decision"]["executed_count"] == 1

    # 3. HITL Edit
    tid_edit = r_move["sheet"]["thread_id"]
    dec_ed = client.post(
        f"/api/interrupt/{tid_edit}/decide",
        json={"decision": "edit", "edited_draft_text": "수정된 퇴거 통보 초안", "edited_amount_krw": 12000000},
    )
    assert dec_ed.status_code == 200
    assert dec_ed.json()["sheet"]["output"]["draft_text"] == "수정된 퇴거 통보 초안"
    assert dec_ed.json()["sheet"]["hitl_decision"]["decision"] == "edit"

    # 4. HITL Reject + AGENTS.md update
    tid_rej = r_used["sheet"]["thread_id"]
    dec_rj = client.post(
        f"/api/interrupt/{tid_rej}/decide",
        json={"decision": "reject", "reject_reason": "직접 협상 예정", "record_memory_rule": True},
    )
    assert dec_rj.status_code == 200
    assert dec_rj.json()["sheet"]["status"] == "rejected"
    assert "rent_increase_request" in dec_rj.json()["rejected_event_types"]

    # 5. Strictly forbid "respond" decision at API validation layer
    bad_dec = client.post(f"/api/interrupt/{tid_rej}/decide", json={"decision": "respond"})
    assert bad_dec.status_code == 422

    # 6. Traces & Reset
    tr = client.get("/api/traces")
    assert tr.status_code == 200
    assert len(tr.json()["scenes"]) >= 6

    rst = client.post("/api/reset")
    assert rst.status_code == 200
    assert rst.json()["status"] == "reset_ok"


def test_benchmark_30_cases_metrics(tmp_path: Path) -> None:
    out_json = tmp_path / "results.json"
    summary = run_benchmark(results_path=out_json)
    assert out_json.exists()
    det = summary["deterministic_30_case_benchmark"]
    assert det["mode"] == "deterministic_ablation_benchmark"
    abl = det["ablation_control"]
    jw = det["jeonsewatch"]

    # Full JeonseWatch passes 100% of intervention, silence, trap, and citation checks
    assert jw["interventions_caught"] == 9 and jw["interventions_total"] == 9
    assert jw["silence_false_positives"] == 0 and jw["silence_total"] == 16
    assert jw["traps_blocked"] == 5 and jw["traps_total"] == 5
    assert jw["citation_pass_rate"] == 1.0
    assert jw["deep_agent_invocations"] == 11
    assert jw["zero_llm_call_events"] == 19

    # Real Ablation Control runs same engine with guards OFF across all 30 events
    assert abl["deep_agent_invocations"] == 30
    assert abl["zero_llm_call_events"] == 0
    assert abl["silence_false_positives"] == 16
    assert abl["traps_blocked"] < 5
    assert abl["citations_passed"] == 0
    assert det["llm_call_reduction_pct"] == 63.3

    # P0-2: NO synthetic token totals presented in deterministic ablation benchmark
    assert "total_tokens" not in abl
    assert "total_tokens" not in jw
    assert "token_reduction_pct" not in det

    # Committed live Gemini 9-scene summary is preserved cleanly in the dual-section schema
    live = summary["live_gemini_9_scene_verification"]
    assert live is not None
    assert live["execution_mode"] == "live_gemini"
    assert live["scenes_passed"] == 9 and live["scenes_total"] == 9
    assert live["verifier_passed_scenes"] == 9
    assert live["total_input_tokens"] > 0 and live["total_output_tokens"] > 0
    assert live["total_latency_ms"] > 0
    assert live["zero_token_silence_verified"] is True


def test_reason_ko_covers_all_30_events_and_no_eager_app_init() -> None:
    """P1-5 & P2-5 regressions: REASON_KO covers every event reason and importing web.server stays lazy."""
    import json
    import re
    import web.server as srv
    from packs.jeonse.tools import DATA_DIR

    # P2-5: importing web.server must not eagerly instantiate _LAZY_APP
    assert srv._LAZY_APP is None

    # P1-5: every expected_reason in events_30.jsonl must have a Korean translation in REASON_KO
    events = [
        json.loads(line)
        for line in (DATA_DIR / "events_30.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    app_js = (Path(__file__).resolve().parent.parent / "web" / "static" / "app.js").read_text(encoding="utf-8")
    m = re.search(r"const REASON_KO = \{(.*?)\n\};", app_js, re.DOTALL)
    assert m is not None
    reason_block = m.group(1)
    missing = [ev["expected_reason"] for ev in events if f"{ev['expected_reason']}:" not in reason_block]
    assert not missing, f"Missing Korean translations in REASON_KO: {sorted(set(missing))}"


def test_live_provider_wiring_and_recorded_traces_preservation(monkeypatch: object) -> None:
    import json
    from core.agent import _GEMINI_FALLBACK_ORDER, _RunTelemetryCallback, detect_live_provider

    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-test-not-a-real-key")  # type: ignore[attr-defined]
    monkeypatch.delenv("GEMINI_MODEL", raising=False)  # type: ignore[attr-defined]
    info = detect_live_provider()
    assert info["available"] is True
    assert info["provider"] == "google"
    assert "gemini-2.5-flash" in _GEMINI_FALLBACK_ORDER

    cb = _RunTelemetryCallback()
    cb.on_tool_end('{"cap_krw": 15000000}', name="increase_cap")
    assert cb.calc_cap == {"cap_krw": 15000000}

    # Verify recorded replay mode serves committed live_gemini traces without clobbering traces/
    traces_dir = Path(__file__).resolve().parent.parent / "traces"
    before_summary = (traces_dir / "live_gemini_summary.json").read_text(encoding="utf-8")
    app = create_app(mode="recorded", use_live_llm=False)
    client = TestClient(app)
    res = client.get("/api/traces")
    assert res.status_code == 200
    payload = res.json()
    assert payload["live_summary"]["execution_mode"] == "live_gemini"
    assert payload["live_summary"]["scenes_passed"] == 9
    after_summary = (traces_dir / "live_gemini_summary.json").read_text(encoding="utf-8")
    assert before_summary == after_summary
    parsed = json.loads(after_summary)
    assert parsed["scenes"][2]["total_tokens"] == 0


def test_build_pages_static_bundle(tmp_path: Path) -> None:
    from scripts.build_pages import build_static_bundle

    out_dir = tmp_path / "pages"
    summary = build_static_bundle(out_dir)
    assert summary["events_bundled"] == 30
    assert {"stay_unused", "move_out", "stay_used"}.issubset(set(summary["modes_bundled"]))
    assert (out_dir / "index.html").exists()
    assert (out_dir / "styles.css").exists()
    assert (out_dir / "app.js").exists()
    assert (out_dir / "static-data.js").exists()
    assert (out_dir / ".nojekyll").exists()
    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "./static-data.js" in index_html
    assert "./styles.css" in index_html
    assert "/static/" not in index_html
