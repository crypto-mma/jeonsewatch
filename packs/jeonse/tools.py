"""Deterministic domain tools for the JeonseWatch pack.

All arithmetic, date-window calculations, and registry diffs live here so the
LLM never guesses numbers, deadlines, or legal caps.
"""

from __future__ import annotations

import calendar
import json
from datetime import date
from pathlib import Path
from typing import Any

from langchain_core.tools import tool

PACK_DIR = Path(__file__).resolve().parent
DATA_DIR = PACK_DIR / "data"
LAW_PATH = PACK_DIR / "law" / "housing_lease_act.md"


def _subtract_months(dt: date, months: int) -> date:
    """Subtract calendar months from a date, clamping day to month end."""
    year = dt.year
    month = dt.month - months
    while month <= 0:
        month += 12
        year -= 1
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(dt.day, max_day))


def calc_increase_cap(
    deposit_krw: int,
    requested_increase_krw: int,
    renewal_right_used: bool = False,
) -> dict[str, Any]:
    """Compute the statutory 5% (1/20) rent/deposit increase cap."""
    cap_krw = deposit_krw // 20  # 20분의 1 (5%)
    excess_krw = max(0, requested_increase_krw - cap_krw)
    exceeds_cap = requested_increase_krw > cap_krw
    requested_pct = round((requested_increase_krw / deposit_krw) * 100, 2) if deposit_krw > 0 else 0.0
    max_new_deposit_krw = deposit_krw + cap_krw
    requested_new_deposit_krw = deposit_krw + requested_increase_krw

    if renewal_right_used:
        law_citation = "주택임대차보호법 제6조의3 제2항"
        note = "계약갱신요구권을 이미 1회 사용한 경우 법정 5% 상한을 일방 주장할 수 없어 협상 또는 퇴거 비교가 필요합니다."
    else:
        law_citation = "주택임대차보호법 제6조의3 제3항, 제7조 제2항"
        note = "계약갱신요구권 행사 시 증액 청구는 약정 보증금의 20분의 1(5%)을 초과할 수 없습니다."

    return {
        "deposit_krw": deposit_krw,
        "requested_increase_krw": requested_increase_krw,
        "requested_pct": requested_pct,
        "cap_krw": cap_krw,
        "cap_pct": 5.0,
        "excess_krw": excess_krw,
        "exceeds_cap": exceeds_cap,
        "max_new_deposit_krw": max_new_deposit_krw,
        "requested_new_deposit_krw": requested_new_deposit_krw,
        "renewal_right_used": renewal_right_used,
        "law_citation": law_citation,
        "formula": f"{deposit_krw:,}원 x 5% = {cap_krw:,}원 (요구액 {requested_increase_krw:,}원, 초과액 {excess_krw:,}원)",
        "note": note,
    }


def calc_renewal_window(lease_end: str, reference_date: str) -> dict[str, Any]:
    """Compute statutory renewal notice window (6 months to 2 months before lease end)."""
    end_dt = date.fromisoformat(lease_end[:10])
    ref_dt = date.fromisoformat(reference_date[:10])
    window_start = _subtract_months(end_dt, 6)
    window_end = _subtract_months(end_dt, 2)

    if ref_dt < window_start:
        status = "before_window"
    elif ref_dt <= window_end:
        status = "in_window"
    else:
        status = "past_window"

    days_until_window_start = (window_start - ref_dt).days
    days_until_deadline = (window_end - ref_dt).days
    days_until_lease_end = (end_dt - ref_dt).days

    return {
        "lease_end": end_dt.isoformat(),
        "reference_date": ref_dt.isoformat(),
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat(),
        "status": status,
        "days_until_window_start": days_until_window_start,
        "days_until_deadline": days_until_deadline,
        "days_until_lease_end": days_until_lease_end,
        "d_day_label": f"D-{days_until_deadline}" if days_until_deadline >= 0 else f"D+{abs(days_until_deadline)}",
        "law_citation": "주택임대차보호법 제6조 제1항, 제6조의3 제1항",
        "formula": f"만기({end_dt.isoformat()}) 기준 6개월 전({window_start.isoformat()}) ~ 2개월 전({window_end.isoformat()})",
    }


REQUIRED_REGISTRY_FIELDS = {"snapshot_id", "owner", "senior_claims_krw", "reference_price_krw", "seizures", "mortgages"}


def parse_registry_snapshot(raw_text: str) -> dict[str, Any]:
    """Strictly parse a synthetic registry snapshot; raise ValueError on corruption."""
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    if not lines or lines[0] != "[등기사항전부증명서-합성스냅샷]":
        raise ValueError("합성 등기부 스냅샷 헤더가 누락되었거나 손상되었습니다.")

    parsed: dict[str, Any] = {}
    for line in lines[1:]:
        if ":" not in line:
            raise ValueError(f"등기부 항목 파싱 실패: {line}")
        key, val = line.split(":", 1)
        parsed[key.strip()] = val.strip()

    missing = REQUIRED_REGISTRY_FIELDS - set(parsed.keys())
    if missing:
        raise ValueError(f"필수 등기부 필드 누락: {sorted(missing)}")

    try:
        parsed["senior_claims_krw"] = int(parsed["senior_claims_krw"])
        parsed["reference_price_krw"] = int(parsed["reference_price_krw"])
        parsed["ownership_transfers"] = int(parsed.get("ownership_transfers", "0"))
    except ValueError as exc:
        raise ValueError(f"금액/숫자 필드 파싱 실패: {exc}") from exc

    if not parsed["owner"] or "?" in parsed["owner"]:
        raise ValueError("소유자 필드가 손상되었습니다.")

    return parsed


def compute_registry_diff(
    prev_text: str,
    curr_text: str,
    deposit_krw: int,
    reference_price_krw: int | None = None,
    ratio_limit: float = 0.70,
    small_mortgage_limit: int = 20_000_000,
) -> dict[str, Any]:
    """Compare previous and current synthetic registry snapshots deterministically.

    Never guesses on parse errors: returns status="확인 불가" with hold=True.
    """
    try:
        prev = parse_registry_snapshot(prev_text)
        curr = parse_registry_snapshot(curr_text)
    except ValueError as exc:
        return {
            "status": "확인 불가",
            "change_type": "parse_error",
            "parse_error": True,
            "hold": True,
            "risk_level": "unknown_hold",
            "reason": f"등기부 스냅샷 파싱 실패({exc}). 추측하지 않고 확인 불가로 보류합니다.",
            "senior_claim_ratio": None,
            "exceeds_limit": None,
        }

    ref_price = reference_price_krw or curr["reference_price_krw"]
    prev_senior = prev["senior_claims_krw"]
    curr_senior = curr["senior_claims_krw"]
    delta_senior = curr_senior - prev_senior
    prev_ratio = round((prev_senior + deposit_krw) / ref_price, 4) if ref_price > 0 else 0.0
    curr_ratio = round((curr_senior + deposit_krw) / ref_price, 4) if ref_price > 0 else 0.0
    exceeds_limit = curr_ratio > ratio_limit

    owner_changed = prev["owner"] != curr["owner"]
    seizure_added = prev["seizures"] == "none" and curr["seizures"] != "none"
    mortgage_changed = prev["mortgages"] != curr["mortgages"]

    # Determine change classification
    if not owner_changed and not seizure_added and not mortgage_changed and delta_senior == 0:
        change_type = "unchanged"
        risk_level = "none"
        summary = "열람 시각 외 실질 권리 변동 없음"
    elif seizure_added:
        change_type = "seizure"
        risk_level = "critical"
        summary = f"갑구 가압류 신규 접수({curr['seizures']}), 즉시 확인 및 전문가 상담 권고"
    elif owner_changed:
        change_type = "ownership_transfer"
        risk_level = "high"
        summary = f"소유권 이전 감지({prev['owner']} -> {curr['owner']}), 새 임대인 및 보증기관 통지 필요"
    elif delta_senior < 0:
        change_type = "mortgage_canceled"
        risk_level = "decreased"
        summary = f"근저당 말소로 선순위 채권 감소({prev_senior:,}원 -> {curr_senior:,}원)"
    elif delta_senior > 0 and exceeds_limit:
        change_type = "mortgage_excess"
        risk_level = "high"
        summary = (
            f"신규 근저당({delta_senior:,}원)으로 선순위 비율 {curr_ratio * 100:.1f}%가 "
            f"허용선({ratio_limit * 100:.0f}%)을 초과함"
        )
    elif delta_senior > 0 and delta_senior <= small_mortgage_limit and not exceeds_limit:
        change_type = "small_mortgage"
        risk_level = "low"
        summary = (
            f"소액 근저당({delta_senior:,}원) 추가, 선순위 비율 {curr_ratio * 100:.1f}%로 "
            f"허용선({ratio_limit * 100:.0f}%) 이내"
        )
    else:
        change_type = "mortgage_added"
        risk_level = "medium"
        summary = f"근저당 변동 감지({prev_senior:,}원 -> {curr_senior:,}원)"

    return {
        "status": "ok",
        "change_type": change_type,
        "parse_error": False,
        "hold": False,
        "risk_level": risk_level,
        "prev_owner": prev["owner"],
        "curr_owner": curr["owner"],
        "owner_changed": owner_changed,
        "seizure_added": seizure_added,
        "seizures": curr["seizures"],
        "mortgages": curr["mortgages"],
        "prev_senior_claims_krw": prev_senior,
        "curr_senior_claims_krw": curr_senior,
        "delta_senior_claims_krw": delta_senior,
        "deposit_krw": deposit_krw,
        "reference_price_krw": ref_price,
        "prev_ratio": prev_ratio,
        "senior_claim_ratio": curr_ratio,
        "senior_claim_ratio_pct": round(curr_ratio * 100, 1),
        "ratio_limit": ratio_limit,
        "ratio_limit_pct": round(ratio_limit * 100, 1),
        "exceeds_limit": exceeds_limit,
        "formula": f"({curr_senior:,} + {deposit_krw:,}) / {ref_price:,} = {curr_ratio * 100:.1f}% (허용선 {ratio_limit * 100:.0f}%)",
        "summary": summary,
    }


def _resolve_doc_path(path_str: str, base_dir: Path | None = None) -> Path:
    root = base_dir or DATA_DIR
    cleaned = path_str.lstrip("/")
    candidate = root / cleaned
    if candidate.exists():
        return candidate
    if cleaned.startswith("data/"):
        alt = root / cleaned[len("data/"):]
        if alt.exists():
            return alt
    alt_docs = root / "docs" / Path(cleaned).name
    if alt_docs.exists():
        return alt_docs
    return candidate


def make_jeonse_tools(data_dir: Path | None = None) -> list[Any]:
    """Bind deterministic Jeonse tools to a data directory for LangChain Deep Agents."""
    root = data_dir or DATA_DIR

    @tool
    def increase_cap(
        deposit_krw: int,
        requested_increase_krw: int,
        renewal_right_used: bool = False,
    ) -> str:
        """보증금 대비 5%(20분의 1) 법정 증액 상한과 초과 금액을 결정적으로 계산합니다."""
        res = calc_increase_cap(
            deposit_krw=deposit_krw,
            requested_increase_krw=requested_increase_krw,
            renewal_right_used=renewal_right_used,
        )
        return json.dumps(res, ensure_ascii=False)

    @tool
    def renewal_window(lease_end: str, reference_date: str) -> str:
        """만기일 기준 6개월 전~2개월 전 갱신 통지 가능 기간과 마감 D-day를 계산합니다."""
        res = calc_renewal_window(lease_end=lease_end, reference_date=reference_date)
        return json.dumps(res, ensure_ascii=False)

    @tool
    def diff_registry(
        prev_snapshot_path: str,
        curr_snapshot_path: str,
        deposit_krw: int = 300000000,
        reference_price_krw: int = 450000000,
        ratio_limit: float = 0.70,
        small_mortgage_limit: int = 20000000,
    ) -> str:
        """이전·현재 등기부 스냅샷을 비교하고 선순위 채권 비율 및 권리 변동을 계산합니다. 파싱 실패 시 확인 불가로 보류합니다."""
        p_prev = _resolve_doc_path(prev_snapshot_path, root)
        p_curr = _resolve_doc_path(curr_snapshot_path, root)
        if not p_prev.exists() or not p_curr.exists():
            return json.dumps(
                {
                    "status": "확인 불가",
                    "change_type": "parse_error",
                    "parse_error": True,
                    "hold": True,
                    "reason": f"등기부 파일을 찾을 수 없습니다: {prev_snapshot_path}, {curr_snapshot_path}",
                },
                ensure_ascii=False,
            )
        res = compute_registry_diff(
            prev_text=p_prev.read_text(encoding="utf-8"),
            curr_text=p_curr.read_text(encoding="utf-8"),
            deposit_krw=deposit_krw,
            reference_price_krw=reference_price_krw,
            ratio_limit=ratio_limit,
            small_mortgage_limit=small_mortgage_limit,
        )
        return json.dumps(res, ensure_ascii=False)

    return [increase_cap, renewal_window, diff_registry]
