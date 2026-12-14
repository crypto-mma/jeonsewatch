"""Server-side deterministic citation and calculation verifier.

Verifies that:
1. Cited contract/document line numbers exist and match the underlying file text.
2. Cited Korean Housing Lease Protection Act clauses exist in packs/jeonse/law/housing_lease_act.md.
3. Numeric calculations (increase_cap, renewal_window, senior_claim_ratio) match deterministic tools.
4. Any ungrounded factual claim is removed or blocked before presentation.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

LINE_REF_PATTERN = re.compile(r"L(\d+)(?:\s*-\s*L?(\d+))?")
ARTICLE_PATTERN = re.compile(r"제(\d+조(?:의\d+)?)\s*(?:제(\d+)항)?")


def _extract_line_numbers(ref: str) -> list[int]:
    nums: list[int] = []
    for match in LINE_REF_PATTERN.finditer(ref):
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else start
        nums.extend(range(start, end + 1))
    return nums


def verify_output(
    output: dict[str, Any],
    *,
    data_dir: Path,
    law_path: Path,
    profile: dict[str, Any],
    calc_cap: dict[str, Any] | None = None,
    calc_window: dict[str, Any] | None = None,
    reg_diff: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically verify citations, statute clauses, and calculations."""
    verified = copy.deepcopy(output)
    law_text = law_path.read_text(encoding="utf-8") if law_path.exists() else ""

    checked_citations = 0
    valid_rows: list[dict[str, Any]] = []
    removed_claims: list[str] = []
    errors: list[str] = []

    for row in output.get("evidence_rows", []):
        source = str(row.get("source", ""))
        ref = str(row.get("ref", ""))
        fact = str(row.get("fact", ""))
        checked_citations += 1

        if source.startswith("docs/"):
            doc_path = data_dir / source
            if not doc_path.exists():
                msg = f"근거 파일 미존재: {source}"
                removed_claims.append(msg)
                errors.append(msg)
                continue
            lines = doc_path.read_text(encoding="utf-8").splitlines()
            line_nums = _extract_line_numbers(ref)
            if not line_nums:
                msg = f"줄 번호 형식 오류: {source} ({ref})"
                removed_claims.append(msg)
                errors.append(msg)
                continue
            out_of_bounds = [n for n in line_nums if n < 1 or n > len(lines)]
            if out_of_bounds:
                msg = f"줄 번호 범위 초과: {source} {out_of_bounds} (전체 {len(lines)}행)"
                removed_claims.append(msg)
                errors.append(msg)
                continue
            snippet = " ".join(lines[n - 1] for n in line_nums)
            # Check that at least one salient anchor number or keyword from the snippet matches the fact
            anchors = re.findall(r"[0-9,]+|[가-힣]{2,}", snippet)
            if anchors and not any(tok in fact for tok in anchors if len(tok) >= 2):
                msg = f"인용 줄 내용 불일치: {source}:{ref}"
                removed_claims.append(msg)
                errors.append(msg)
                continue
            valid_rows.append(row)

        elif "housing_lease_act.md" in source:
            # Every cited article+clause must appear in verified law_text
            articles = list(ARTICLE_PATTERN.finditer(ref))
            if not articles:
                msg = f"법령 조문 형식 불명확: {ref}"
                removed_claims.append(msg)
                errors.append(msg)
                continue
            all_found = True
            for m in articles:
                art = f"제{m.group(1)}"
                clause = f"제{m.group(2)}항" if m.group(2) else None
                if art not in law_text:
                    all_found = False
                elif clause and f"{art} {clause}" not in law_text:
                    # Handle compound form like 제6조의3 제1항·제3항
                    if clause not in law_text:
                        all_found = False
            if not all_found:
                msg = f"검증 법령 원문에 없는 조문 인용: {ref}"
                removed_claims.append(msg)
                errors.append(msg)
                continue
            valid_rows.append(row)

        else:
            # Calculation / deterministic tool row
            if ref == "increase_cap" and calc_cap:
                expected_cap = f"{calc_cap['cap_krw']:,}원"
                if expected_cap not in fact:
                    msg = f"증액 상한 계산 불일치: 기대 {expected_cap}, 실제 '{fact}'"
                    removed_claims.append(msg)
                    errors.append(msg)
                    continue
            if ref == "diff_registry" and reg_diff and reg_diff.get("senior_claim_ratio_pct") is not None:
                expected_pct = f"{reg_diff['senior_claim_ratio_pct']}%"
                if expected_pct not in fact:
                    msg = f"선순위 비율 계산 불일치: 기대 {expected_pct}, 실제 '{fact}'"
                    removed_claims.append(msg)
                    errors.append(msg)
                    continue
            if ref == "renewal_window" and calc_window:
                if calc_window["window_end"] not in fact:
                    msg = f"통지 마감일 불일치: 기대 {calc_window['window_end']}, 실제 '{fact}'"
                    removed_claims.append(msg)
                    errors.append(msg)
                    continue
            valid_rows.append(row)

    # Cross-check draft text numeric/legal consistency
    draft = str(verified.get("draft_text", ""))
    draft_compact = re.sub(r"\s+", "", draft)
    if profile.get("renewal_right_used") and profile.get("goal") == "stay":
        if "20분의1" in draft_compact or "계약갱신요구권을행사" in draft_compact:
            errors.append("갱신요구권 기사용 상태에서 법정 5% 상한/갱신요구권 행사 문구가 초안에 포함됨")

    if calc_cap and not profile.get("renewal_right_used") and profile.get("goal") == "stay" and draft:
        cap_krw = int(calc_cap["cap_krw"])
        cap_man_val = cap_krw // 10_000
        acceptable_cap_forms = {
            f"{cap_man_val:,}만원",
            f"{cap_man_val}만원",
            f"{cap_krw:,}원",
            f"{cap_krw}원",
        }
        if not any(form in draft_compact for form in acceptable_cap_forms):
            errors.append(f"초안에 결정적 계산 상한({cap_man_val:,}만 원)이 누락됨")

    if reg_diff and reg_diff.get("parse_error"):
        if "확인 불가" not in str(verified.get("title", "")) and "확인 불가" not in str(verified.get("decision_prompt", "")):
            errors.append("등기부 파싱 실패 시 '확인 불가' 보류 표기가 누락됨")

    verified["evidence_rows"] = valid_rows
    passed = len(errors) == 0
    return {
        "passed": passed,
        "checked_citations": checked_citations,
        "valid_citations": len(valid_rows),
        "removed_claims": removed_claims,
        "errors": errors,
        "verified_output": verified,
    }
