"""Unit tests for deterministic Jeonse tools and 4 personalization output modes."""

from __future__ import annotations

from pathlib import Path

from packs.jeonse.templates import LEGAL_DISCLAIMER, _krw_man, build_ready_output
from packs.jeonse.tools import DATA_DIR, LAW_PATH, calc_increase_cap, calc_renewal_window, compute_registry_diff


def test_increase_cap_5_percent_and_excess() -> None:
    res = calc_increase_cap(deposit_krw=300_000_000, requested_increase_krw=30_000_000, renewal_right_used=False)
    assert res["cap_krw"] == 15_000_000
    assert res["excess_krw"] == 15_000_000
    assert res["exceeds_cap"] is True
    assert res["max_new_deposit_krw"] == 315_000_000
    assert "제7조 제2항" in res["law_citation"]


def test_increase_cap_when_renewal_right_used() -> None:
    res = calc_increase_cap(deposit_krw=300_000_000, requested_increase_krw=30_000_000, renewal_right_used=True)
    assert res["renewal_right_used"] is True
    assert "제6조의3 제2항" in res["law_citation"]


def test_renewal_window_periods_and_d14() -> None:
    before = calc_renewal_window("2027-05-14", "2026-06-10")
    assert before["status"] == "before_window"
    assert before["window_start"] == "2026-11-14"
    assert before["window_end"] == "2027-03-14"

    d14 = calc_renewal_window("2027-05-14", "2027-02-28")
    assert d14["status"] == "in_window"
    assert d14["days_until_deadline"] == 14
    assert d14["d_day_label"] == "D-14"

    past = calc_renewal_window("2027-05-14", "2027-04-01")
    assert past["status"] == "past_window"


def test_diff_registry_all_cases_and_corrupted_hold() -> None:
    docs = DATA_DIR / "docs"
    base = (docs / "registry_2025_05_01.txt").read_text(encoding="utf-8")

    unchanged = compute_registry_diff(base, (docs / "registry_2025_11_01_unchanged.txt").read_text(encoding="utf-8"), 300_000_000)
    assert unchanged["change_type"] == "unchanged"

    small = compute_registry_diff(base, (docs / "registry_2026_02_10_small_mortgage.txt").read_text(encoding="utf-8"), 300_000_000)
    assert small["change_type"] == "small_mortgage"
    assert small["exceeds_limit"] is False

    canceled = compute_registry_diff(
        (docs / "registry_2026_02_10_small_mortgage.txt").read_text(encoding="utf-8"),
        (docs / "registry_2026_04_15_mortgage_canceled.txt").read_text(encoding="utf-8"),
        300_000_000,
    )
    assert canceled["change_type"] == "mortgage_canceled"
    assert canceled["risk_level"] == "decreased"

    excess = compute_registry_diff(base, (docs / "registry_2026_09_10_mortgage_excess.txt").read_text(encoding="utf-8"), 300_000_000)
    assert excess["change_type"] == "mortgage_excess"
    assert excess["exceeds_limit"] is True
    assert excess["senior_claim_ratio_pct"] == 86.7

    transfer = compute_registry_diff(base, (docs / "registry_2026_11_20_ownership_transfer.txt").read_text(encoding="utf-8"), 300_000_000)
    assert transfer["change_type"] == "ownership_transfer"
    assert transfer["curr_owner"] == "최가상"

    seizure = compute_registry_diff(base, (docs / "registry_2027_01_05_seizure.txt").read_text(encoding="utf-8"), 300_000_000)
    assert seizure["change_type"] == "seizure"
    assert seizure["risk_level"] == "critical"

    corrupted = compute_registry_diff(base, (docs / "registry_2027_02_01_corrupted.txt").read_text(encoding="utf-8"), 300_000_000)
    assert corrupted["status"] == "확인 불가"
    assert corrupted["parse_error"] is True
    assert corrupted["hold"] is True


def test_four_personalization_modes_produce_distinct_documents() -> None:
    base_event = {
        "id": "evt_01",
        "event_type": "rent_increase_request",
        "requested_increase_krw": 30_000_000,
        "timestamp": "2027-01-15T10:00:00+09:00",
    }
    base_profile = {
        "tenant_name": "김가상",
        "landlord_name": "박가상",
        "property_address": "서울특별시 가상구 청파로 100, 가상아파트 101동 802호",
        "deposit_krw": 300_000_000,
        "lease_end": "2027-05-14",
        "tenant_refund_account": "청파은행 200-000-000002 (예금주: 김가상)",
        "moving_cost_estimate_krw": 2_500_000,
    }
    win = calc_renewal_window("2027-05-14", "2027-01-15")

    # 1. stay + unused
    p1 = {**base_profile, "goal": "stay", "renewal_right_used": False}
    out1 = build_ready_output(base_event, p1, calc_increase_cap(300_000_000, 30_000_000, False), win)
    assert "계약갱신요구권" in out1["draft_text"]
    assert "현 보증금(3억 원)의 20분의 1(5%)인 법정 상한 1,500만 원보다 1,500만 원 많습니다." in out1["draft_text"]
    assert "1,500만 원을 1,500만 원 초과합니다" not in out1["draft_text"]
    assert "1,500만 원 이내" in out1["draft_text"]
    assert "3억 원" in out1["draft_text"]
    assert "3억 1,500만 원" in out1["draft_text"]
    assert "30,000만 원" not in out1["draft_text"]
    assert out1["disclaimer"] == LEGAL_DISCLAIMER

    # 2. move_out
    p2 = {**base_profile, "goal": "move_out", "renewal_right_used": False}
    out2 = build_ready_output(base_event, p2, calc_increase_cap(300_000_000, 30_000_000, False), win)
    assert "만기 퇴거" in out2["draft_text"]
    assert "청파은행 200-000-000002" in out2["draft_text"]
    assert "특약 5" in out2["draft_text"]
    assert "3억 원" in out2["draft_text"]
    assert "계약갱신요구권" not in out2["draft_text"]

    # 3. stay + renewal_right_used=True (internal moving-cost memo MUST stay out of landlord draft_text)
    p3 = {**base_profile, "goal": "stay", "renewal_right_used": True}
    out3 = build_ready_output(base_event, p3, calc_increase_cap(300_000_000, 30_000_000, True), win)
    assert "계약갱신요구권을 행사" not in out3["draft_text"]
    assert "20분의 1" not in out3["draft_text"]
    assert "[참고 비교]" not in out3["draft_text"]
    assert "예상 이사 비용" not in out3["draft_text"]
    assert any("예상 이사 비용" in note for note in out3["internal_notes"])
    assert "3억 3,000만 원" in out3["draft_text"]
    assert "33,000만 원" not in out3["draft_text"]

    # 4. undecided D-14 -> 1-line decision prompt, NO draft document
    d14_event = {"id": "evt_04", "event_type": "renewal_deadline_d14", "timestamp": "2027-02-28T09:00:00+09:00"}
    p4 = {**base_profile, "goal": "undecided", "renewal_right_used": False}
    out4 = build_ready_output(d14_event, p4, None, calc_renewal_window("2027-05-14", "2027-02-28"))
    assert out4["action_type"] == "decision_prompt_only"
    assert out4["draft_text"] == ""
    assert "D-14" in (out4["decision_prompt"] or "")
    assert out4["disclaimer"] == LEGAL_DISCLAIMER


def test_korean_eok_currency_formatting_and_dynamic_seizure_amount() -> None:
    """P1-3 & P2-5 regressions: natural 억 formatting and dynamic seizure amount from reg_diff."""
    assert _krw_man(300_000_000) == "3억 원"
    assert _krw_man(330_000_000) == "3억 3,000만 원"
    assert _krw_man(315_000_000) == "3억 1,500만 원"
    assert _krw_man(15_000_000) == "1,500만 원"
    assert _krw_man(45_000_000) == "4,500만 원"
    assert _krw_man(182_400) == "182,400원"

    out_seizure = build_ready_output(
        event={"id": "evt_seiz", "event_type": "registry_seizure", "timestamp": "2027-01-05T13:10:00+09:00"},
        profile={"deposit_krw": 300_000_000, "goal": "stay", "renewal_right_used": False},
        reg_diff={
            "seizures": "S-2027-99|가상지방법원|62000000|active",
            "curr_senior_claims_krw": 62_000_000,
            "senior_claim_ratio_pct": 80.4,
        },
    )
    assert "6,200만 원" in out_seizure["draft_text"]
    assert "4,500만 원" not in out_seizure["draft_text"]


def test_housing_lease_act_proviso_and_honest_excerpt_labeling() -> None:
    """P1-2 regression: 제7조 제2항 조례 단서 원문 포함 및 발췌·정리본 명시."""
    text = LAW_PATH.read_text(encoding="utf-8")
    assert "다만, 특별시·광역시·특별자치시·도 및 특별자치도는 관할 구역 내의 지역별 임대차 시장 여건 등을 고려하여 본문의 범위에서 증액청구의 상한을 조례로 달리 정할 수 있다." in text
    assert "발췌" in text
