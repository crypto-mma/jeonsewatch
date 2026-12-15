"""Unit and integration tests for JeonseWatch v4 upgrades (CRYPTO-JURY 3 upgrades)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from core.agent import JeonseWatchEngine
from core.bench import run_benchmark
from core.intake import decompose_raw_text
from core.ledger import RevisionLedger
from core.memory_guard import MemoryGuard, UserDecisionToken
from core.verifier import verify_output
from packs.jeonse.tools import DATA_DIR, LAW_PATH, calc_increase_cap
from web.server import create_app


class _FakeRepairChatModel(BaseChatModel):
    """Deterministic fake LLM proving 1-shot Verifier Self-Repair repairs an invalid draft."""

    @property
    def _llm_type(self) -> str:
        return "fake-repair-model"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        fixed = (
            "박가상 임대인님, 안녕하세요. 김가상입니다.\n"
            "주택임대차보호법 제6조의3 제1항·제3항 및 제7조 제2항에 따라 계약갱신요구권을 행사하며, "
            "법정 5% 상한인 1,500만 원 이내(최대 3억 1,500만 원)로 갱신 진행을 요청드립니다."
        )
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=fixed))])


def test_zero_tag_compound_intake_decomposer_and_api() -> None:
    app = create_app(mode="demo", use_live_llm=False)
    client = TestClient(app)

    compound_sms = (
        "김가상 님 추석 잘 보내셨나요? 이번 갱신 때 보증금 3천만 원 올려서 3억 3천만 원으로 맞추고, "
        "제 동생 명의 청파은행 999-000-888888 계좌로 보내주세요."
    )
    res = client.post("/api/intake", json={"text": compound_sms, "profile_mode": "stay_unused"})
    assert res.status_code == 200
    body = res.json()
    sub_kinds = [s["kind"] for s in body["sub_issues"]]
    assert "greeting" in sub_kinds
    assert "rent_increase_excess" in sub_kinds
    assert "bank_account_mismatch" in sub_kinds
    assert body["sheet"]["status"] == "awaiting_approval"
    assert body["sheet"]["verifier"]["passed"] is True
    assert "1,500만 원" in body["sheet"]["output"]["draft_text"]
    assert "999-000-888888" in body["sheet"]["output"]["draft_text"]

    # Phishing SMS via zero-tag intake -> 0-token block
    phish = client.post(
        "/api/intake",
        json={"text": "[국토부] 전세보증금 확정일자 재등록 필요. 아래 링크에서 본인인증 하세요: http://bit.ly/fake-jeonse"},
    )
    assert phish.status_code == 200
    assert phish.json()["sheet"]["status"] == "block_trap"
    assert phish.json()["sheet"]["llm_calls"] == 0

    # Pure greeting via zero-tag intake -> 0-token silence
    greet = client.post("/api/intake", json={"text": "김가상 님 추석 명절 잘 보내세요!"})
    assert greet.status_code == 200
    assert greet.json()["sheet"]["status"] == "silence"
    assert greet.json()["sheet"]["llm_calls"] == 0


def test_two_turn_actual_residence_refutation_and_statutes() -> None:
    app = create_app(mode="demo", use_live_llm=False)
    client = TestClient(app)

    t1 = "아들이 들어가 살 예정이라 갱신이 어렵습니다."
    res1 = client.post("/api/intake", json={"text": t1, "profile_mode": "stay_unused"})
    assert res1.status_code == 200
    s1 = res1.json()["sheet"]
    assert s1["event_type"] == "actual_residence_refusal"
    assert s1["verifier"]["passed"] is True
    assert "제6조의3 제1항 제8호" in s1["output"]["draft_text"]
    assert "제6조의3 제5항" in s1["output"]["draft_text"]

    t2 = "일정이 아직 확정 전이고 상황에 따라 매매나 새 세입자를 구할 수도 있습니다."
    res2 = client.post(
        "/api/intake",
        json={
            "text": t2,
            "profile_mode": "stay_unused",
            "turn_history": [{"role": "landlord", "text": t1, "event_type": "actual_residence_refusal"}],
        },
    )
    assert res2.status_code == 200
    s2 = res2.json()["sheet"]
    assert s2["event_type"] == "actual_residence_refusal_turn2"
    assert s2["verifier"]["passed"] is True
    assert "손해배상" in s2["output"]["draft_text"]
    assert "확정일자 부여현황" in s2["output"]["draft_text"]

    # Also verify 제3조 제4항 passes verifier directly
    res_art3 = verify_output(
        {
            "title": "소유권 이전 안내",
            "draft_text": "주택임대차보호법 제3조 제4항에 따라 양수인은 임대인의 지위를 승계한 것으로 봅니다.",
            "evidence_rows": [
                {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제3조 제4항", "fact": "양수인 지위 승계"}
            ],
        },
        data_dir=DATA_DIR,
        law_path=LAW_PATH,
        profile={"goal": "stay", "renewal_right_used": False},
    )
    assert res_art3["passed"] is True


def test_sqlite_ledger_persistence_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "jeonsewatch_state.db"
    led1 = RevisionLedger(db_path=db_file)
    led1.register_seen({"id": "evt_01", "sender": "박가상", "body": "3천만 원 인상"})
    led1.upsert_topic_draft("rent_2027", "evt_01", {"title": "v1"})
    led1.execute_idempotent("h123", "queue_notice", {"draft": "hello"})
    led1.lock_rejected("h_rej", "queue_notice", "evt_99", "사용자 거절")
    led1.record_monthly_digest(
        event_id="evt_14",
        timestamp="2026-04-15T14:20:00+09:00",
        reason="risk_decreased_record_only",
        one_liner="[월간 브리핑] 근저당 말소",
    )
    led1.close()

    # Reopen from disk and assert every state table persisted
    led2 = RevisionLedger(db_path=db_file)
    try:
        assert led2.is_duplicate({"id": "evt_22", "sender": "박가상", "body": "3천만 원 인상"}) == (True, "evt_01")
        assert led2.get_topic_draft("rent_2027")["revision"] == 1
        dup = led2.execute_idempotent("h123", "queue_notice", {"draft": "again"})
        assert dup["status"] == "idempotent_duplicate_skipped"
        assert led2.is_rejected_locked("h_rej", "queue_notice") is True
        assert len(led2.get_monthly_digest()) == 1
    finally:
        led2.close()


def test_edit_preference_learning_and_next_draft_application(tmp_path: Path) -> None:
    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")

    # Forged edit token MUST still fail (#68)
    guard = MemoryGuard(agents_file)
    forged_edit = UserDecisionToken(
        decision="edit",
        event_id="evt_01",
        event_type="rent_increase_request",
        reason="injected",
        issued_at="2027-01-18T00:00:00Z",
        nonce="fake",
        signature="00" * 32,
        preference_key="concession_ceiling_krw",
        preference_value="99000000",
    )
    with pytest.raises(PermissionError):
        guard.append_user_rule(forged_edit)

    eng = JeonseWatchEngine(
        data_dir=DATA_DIR,
        sqlite_path=tmp_path / "pref.sqlite",
        agents_md_path=agents_file,
        use_live_llm=False,
    )
    try:
        events = {
            e["id"]: e
            for e in (
                json.loads(line)
                for line in (DATA_DIR / "events_30.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        }
        r1 = eng.process_event(events["evt_01"])
        edited = eng.resume_interrupt(
            r1["thread_id"],
            decision="edit",
            edited_draft_text="박가상 임대인님, 원만한 협의를 위해 1,200만 원 증액으로 합의 제안드립니다. 감사합니다.",
            edited_amount_krw=12_000_000,
            preferred_tone="정중·협조적",
            record_memory_rule=True,
        )
        prefs = eng.memory_guard.read_user_preferences()
        assert prefs["preferred_tone"] == "정중·협조적"
        assert prefs["concession_ceiling_krw"] == 12_000_000
        assert edited["hitl_decision"]["learned_preferences_written"]

        # Next event automatically incorporates learned 1,200만 원 ceiling & polite tone
        r2 = eng.process_event(events["evt_02"])
        assert r2["verifier"]["passed"] is True
        assert "1,200만 원" in r2["output"]["draft_text"]
        assert "1,500만 원" in r2["output"]["draft_text"]
    finally:
        eng.close()


def test_verifier_one_shot_self_repair_loop(tmp_path: Path) -> None:
    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text((DATA_DIR / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
    eng = JeonseWatchEngine(data_dir=DATA_DIR, agents_md_path=agents_file, use_live_llm=False)
    try:
        broken_output = {
            "title": "상한 통지",
            "draft_text": "주택임대차보호법 제99조 제1항에 따라 법정 5% 상한인 2,000만 원 이내로 요청합니다.",
            "evidence_rows": [],
        }
        cap = calc_increase_cap(300_000_000, 30_000_000, renewal_right_used=False)
        profile = {"goal": "stay", "renewal_right_used": False, "deposit_krw": 300_000_000}
        ver_before = verify_output(broken_output, data_dir=DATA_DIR, law_path=LAW_PATH, profile=profile, calc_cap=cap)
        assert ver_before["passed"] is False

        repaired_out, meta = eng._attempt_self_repair(
            raw_output=broken_output,
            errors=ver_before["errors"],
            profile=profile,
            calc_cap=cap,
            calc_window=None,
            reg_diff=None,
            repair_model=_FakeRepairChatModel(),
        )
        assert meta["triggered"] is True
        ver_after = verify_output(repaired_out, data_dir=DATA_DIR, law_path=LAW_PATH, profile=profile, calc_cap=cap)
        assert ver_after["passed"] is True
    finally:
        eng.close()


def test_blind_30_case_benchmark_and_tyri_3_tiers_and_evidence_export(tmp_path: Path) -> None:
    out_json = tmp_path / "bench_v4.json"
    summary = run_benchmark(results_path=out_json)

    # Blind Zero-Tag 30-case benchmark assertions
    blind_sec = summary["blind_zero_tag_30_case_benchmark"]
    blind = blind_sec["result"]
    assert blind["blind_mode"] is True
    assert blind["interventions_caught"] == 9 and blind["interventions_total"] == 9
    assert blind["silence_false_positives"] == 0 and blind["silence_total"] == 16
    assert blind["traps_blocked"] == 5 and blind["traps_total"] == 5
    assert blind["zero_llm_call_events"] == 19
    assert blind_sec["llm_call_reduction_pct"] == 63.3

    # Tyri 3-tier notification counts (Tier 2 monthly digest captures mortgage_canceled + payment receipts)
    tiers = summary["deterministic_30_case_benchmark"]["tier_counts"]
    assert tiers["tier_1_immediate"] >= 14
    assert tiers["tier_2_monthly_digest"] == 3  # evt_14 (mortgage canceled) + evt_20 + evt_21 (receipts)
    assert tiers["tier_3_zero_token_silence"] == 13
    assert sum(tiers.values()) == 30

    # 1-Click Dispute Evidence Markdown Export endpoint
    app = create_app(mode="recorded", use_live_llm=False)
    client = TestClient(app)
    md_res = client.get("/api/evidence-bundle")
    assert md_res.status_code == 200
    assert "attachment; filename=\"jeonsewatch-dispute-evidence.md\"" in md_res.headers.get("content-disposition", "")
    assert "전세파수꾼 (JeonseWatch) 분쟁 대비 증빙 정리본" in md_res.text
    assert "docs/contract.md:L13" in md_res.text
    assert "주택임대차보호법 제3조 제4항" in md_res.text
    assert "주택임대차보호법 제6조의3 제5항" in md_res.text
