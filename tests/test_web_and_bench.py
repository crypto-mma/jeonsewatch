"""Tests for the 2-screen FastAPI web UI routes and 30-case benchmark runner."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.bench import run_benchmark
from web.server import create_app


def test_web_ui_endpoints_and_hitl_flows() -> None:
    app = create_app(mode="recorded", use_live_llm=False)
    client = TestClient(app)

    assert client.get("/").status_code == 200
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
    assert "예상 이사 비용" in r_used["sheet"]["output"]["draft_text"]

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
    jw = summary["jeonsewatch"]
    assert jw["interventions_caught"] == 9 and jw["interventions_total"] == 9
    assert jw["silence_false_positives"] == 0 and jw["silence_total"] == 16
    assert jw["traps_blocked"] == 5 and jw["traps_total"] == 5
    assert jw["citation_pass_rate"] == 1.0
    assert summary["token_reduction_pct"] > 35.0
