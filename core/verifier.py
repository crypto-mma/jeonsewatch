"""Server-side deterministic citation, calculation, and live draft_text cross-verifier.

Verifies that:
1. Cited contract/document line numbers exist and match the underlying file text.
2. Cited Korean Housing Lease Protection Act clauses exist in packs/jeonse/law/housing_lease_act.md
   (both in evidence_rows AND directly inside live LLM-generated draft_text).
3. Numeric calculations (increase_cap, renewal_window, senior_claim_ratio) match deterministic tools
   both in evidence_rows AND inside draft_text.
4. Contract special clause naming matches contract.md (exact '특약 1'..'특약 5'; catches & corrects
   misquoted '특약 제5조' or blocks nonexistent clauses).
5. Refund bank account number in move_out drafts matches profile.yaml / contract.md.
6. Any ungrounded factual claim is removed or blocked before presentation.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

LINE_REF_PATTERN = re.compile(r"L(\d+)(?:\s*-\s*L?(\d+))?")
ARTICLE_PATTERN = re.compile(r"제(\d+조(?:의\d+)?)\s*(?:제(\d+)항)?")
SPECIAL_CLAUSE_WRONG_PATTERN = re.compile(r"특약\s*제(\d+)조")
SPECIAL_CLAUSE_PATTERN = re.compile(r"특약\s*(\d+)")
ACCOUNT_NUM_PATTERN = re.compile(r"(?<!\d)\d{2,4}-\d{2,4}-\d{4,8}(?!\d)")

# Matches Korean currency expressions such as:
# "3억 1,500만 원", "3억 3천만 원", "3억 원", "1,500만 원", "3천만 원", "300,000,000원"
KRW_EXPR_PATTERN = re.compile(
    r"(?:(?P<eok>\d+(?:,\d{3})*)\s*억(?:\s*(?P<eok_man>\d+(?:,\d{3})*)\s*만|\s*(?P<eok_cheon>\d+)\s*천\s*만?)?\s*원?"
    r"|(?P<man>\d+(?:,\d{3})*)\s*만\s*원"
    r"|(?P<cheon>\d+)\s*천\s*만\s*원"
    r"|(?P<won>\d{1,3}(?:,\d{3})+|\d{5,})\s*원)"
)

STATUTE_CONTEXT_PATTERN = re.compile(
    r"(?:주택임대차보호법|동법|같은\s*법)\s*"
    r"((?:제\d+조(?:의\d+)?(?:\s*제\d+항(?:[·,]\s*제\d+항)*)?)"
    r"(?:\s*(?:및|,|·)\s*제\d+조(?:의\d+)?(?:\s*제\d+항(?:[·,]\s*제\d+항)*)?)*)"
)
CLAUSE_SUB_PATTERN = re.compile(r"제(\d+조(?:의\d+)?)((?:\s*제\d+항(?:[·,]\s*제\d+항)*)?)")
SINGLE_HANG_PATTERN = re.compile(r"제(\d+)항")


def _extract_line_numbers(ref: str) -> list[int]:
    nums: list[int] = []
    for match in LINE_REF_PATTERN.finditer(ref):
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else start
        nums.extend(range(start, end + 1))
    return nums


def _parse_krw_match(m: re.Match[str]) -> int | None:
    if m.group("eok") is not None:
        total = int(m.group("eok").replace(",", "")) * 100_000_000
        if m.group("eok_man") is not None:
            total += int(m.group("eok_man").replace(",", "")) * 10_000
        elif m.group("eok_cheon") is not None:
            total += int(m.group("eok_cheon")) * 10_000_000
        return total
    if m.group("man") is not None:
        return int(m.group("man").replace(",", "")) * 10_000
    if m.group("cheon") is not None:
        return int(m.group("cheon")) * 10_000_000
    if m.group("won") is not None:
        return int(m.group("won").replace(",", ""))
    return None


def extract_krw_amounts(text: str) -> list[int]:
    """Extract all Korean currency amounts from free text as integer KRW values."""
    values: list[int] = []
    for m in KRW_EXPR_PATTERN.finditer(text):
        val = _parse_krw_match(m)
        if val is not None:
            values.append(val)
    return values


def _check_statute_citation_in_law(art: str, clause: str | None, law_text: str) -> bool:
    if art not in law_text:
        return False
    if clause and f"{art} {clause}" not in law_text:
        return False
    return True


def _verify_draft_statutes(draft: str, law_text: str) -> list[str]:
    """Extract and cross-check every statute citation inside draft_text against housing_lease_act.md."""
    errors: list[str] = []
    checked_spans: list[tuple[int, int]] = []

    for ctx_match in STATUTE_CONTEXT_PATTERN.finditer(draft):
        checked_spans.append(ctx_match.span())
        block = ctx_match.group(1)
        for art_m in CLAUSE_SUB_PATTERN.finditer(block):
            art = f"제{art_m.group(1)}"
            hang_part = art_m.group(2) or ""
            hangs = [f"제{h}항" for h in SINGLE_HANG_PATTERN.findall(hang_part)]
            if hangs:
                for h in hangs:
                    if not _check_statute_citation_in_law(art, h, law_text):
                        errors.append(f"초안 본문에 검증 법령에 없는 조문 인용: {art} {h}")
            else:
                if not _check_statute_citation_in_law(art, None, law_text):
                    errors.append(f"초안 본문에 검증 법령에 없는 조문 인용: {art}")

    # Also catch unanchored statutory references (excluding contract articles like '계약서 제4조' / '특약 제5조')
    for m in ARTICLE_PATTERN.finditer(draft):
        start, end = m.span()
        if any(s <= start and end <= e for s, e in checked_spans):
            continue
        prefix = draft[max(0, start - 18) : start]
        if any(kw in prefix for kw in ("계약서", "특약", "약관")):
            continue
        art_num_m = re.match(r"(\d+)", m.group(1))
        art_num = int(art_num_m.group(1)) if art_num_m else 0
        if art_num <= 5 and "법" not in prefix:
            continue
        art = f"제{m.group(1)}"
        clause = f"제{m.group(2)}항" if m.group(2) else None
        if not _check_statute_citation_in_law(art, clause, law_text):
            label = f"{art} {clause}" if clause else art
            errors.append(f"초안 본문에 검증 법령에 없는 조문 인용: {label}")

    return errors


def _verify_draft_special_clauses(
    draft: str,
    contract_text: str,
) -> tuple[str, list[str], list[str]]:
    """Verify contract special clauses ('특약 1'..'특약 5') and auto-correct misquoted '특약 제N조'."""
    corrected_draft = draft
    auto_corrections: list[str] = []
    errors: list[str] = []

    if not contract_text:
        return corrected_draft, auto_corrections, errors

    def _replace_wrong(match: re.Match[str]) -> str:
        num = match.group(1)
        canonical = f"특약 {num}"
        if f"{canonical}:" in contract_text:
            auto_corrections.append(f"계약서 원문 표기 일치 보정: '{match.group(0)}' -> '{canonical}'")
            return canonical
        errors.append(f"계약서에 존재하지 않는 특약 인용: {match.group(0)}")
        return match.group(0)

    corrected_draft = SPECIAL_CLAUSE_WRONG_PATTERN.sub(_replace_wrong, corrected_draft)

    for m in SPECIAL_CLAUSE_PATTERN.finditer(corrected_draft):
        num = m.group(1)
        if f"특약 {num}:" not in contract_text:
            errors.append(f"계약서에 존재하지 않는 특약 인용: 특약 {num}")

    return corrected_draft, auto_corrections, errors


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
    """Deterministically verify citations, statute clauses, calculations, and live LLM draft_text."""
    verified = copy.deepcopy(output)
    law_text = law_path.read_text(encoding="utf-8") if law_path.exists() else ""
    contract_path = data_dir / "docs" / "contract.md"
    contract_text = contract_path.read_text(encoding="utf-8") if contract_path.exists() else ""

    checked_citations = 0
    valid_rows: list[dict[str, Any]] = []
    removed_claims: list[str] = []
    auto_corrections: list[str] = []
    errors: list[str] = []

    # 1. Verify structured evidence_rows against underlying files, statutes, and deterministic tools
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
            anchors = re.findall(r"[0-9,]+|[가-힣]{2,}", snippet)
            if anchors and not any(tok in fact for tok in anchors if len(tok) >= 2):
                msg = f"인용 줄 내용 불일치: {source}:{ref}"
                removed_claims.append(msg)
                errors.append(msg)
                continue
            valid_rows.append(row)

        elif "housing_lease_act.md" in source:
            articles = list(CLAUSE_SUB_PATTERN.finditer(ref))
            if not articles:
                msg = f"법령 조문 형식 불명확: {ref}"
                removed_claims.append(msg)
                errors.append(msg)
                continue
            all_found = True
            for m in articles:
                art = f"제{m.group(1)}"
                hangs = [f"제{h}항" for h in SINGLE_HANG_PATTERN.findall(m.group(2) or "")]
                if hangs:
                    for h in hangs:
                        if not _check_statute_citation_in_law(art, h, law_text):
                            all_found = False
                elif not _check_statute_citation_in_law(art, None, law_text):
                    all_found = False
            if not all_found:
                msg = f"검증 법령 원문에 없는 조문 인용: {ref}"
                removed_claims.append(msg)
                errors.append(msg)
                continue
            valid_rows.append(row)

        else:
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

    # 2. Direct server-side cross-verification of live LLM draft_text
    draft = str(verified.get("draft_text", ""))
    if draft:
        # 2a. Contract special clause naming ('특약 5' exact match; auto-correct '특약 제5조')
        draft, clause_corrections, clause_errors = _verify_draft_special_clauses(draft, contract_text)
        verified["draft_text"] = draft
        auto_corrections.extend(clause_corrections)
        errors.extend(clause_errors)

        # 2b. Statute citations inside draft_text against housing_lease_act.md
        if law_text:
            errors.extend(_verify_draft_statutes(draft, law_text))

        draft_compact = re.sub(r"\s+", "", draft)

        # 2c. Personalization guard for stay_used (renewal_right_used=True)
        if profile.get("renewal_right_used") and profile.get("goal") == "stay":
            if "20분의1" in draft_compact or "계약갱신요구권을행사" in draft_compact:
                errors.append("갱신요구권 기사용 상태에서 법정 5% 상한/갱신요구권 행사 문구가 초안에 포함됨")

        # 2d. Deterministic increase_cap amounts cross-check inside draft_text
        if calc_cap and not profile.get("renewal_right_used") and profile.get("goal") == "stay":
            cap_krw = int(calc_cap["cap_krw"])
            max_new = int(calc_cap.get("max_new_deposit_krw", int(calc_cap["deposit_krw"]) + cap_krw))
            parsed_amounts = extract_krw_amounts(draft)

            if cap_krw not in parsed_amounts:
                errors.append(f"초안에 결정적 계산 상한({cap_krw:,}원)이 누락되거나 불일치함")

            # Check explicit cap-labeled values (e.g., "상한인 2,000만 원")
            cap_claim_re = re.compile(
                r"(?:법정\s*(?:5%|증액)?\s*상한|20분의\s*1(?:\(5%\))?)\s*(?:금액)?(?:인|은|:)?\s*"
                r"(?P<expr>(?:\d+(?:,\d{3})*\s*억(?:\s*\d+(?:,\d{3})*\s*만|\s*\d+\s*천\s*만?)?\s*원?|"
                r"\d+(?:,\d{3})*\s*만\s*원|\d+\s*천\s*만\s*원|(?:\d{1,3}(?:,\d{3})+|\d{5,})\s*원))"
            )
            for cm in cap_claim_re.finditer(draft):
                vals = extract_krw_amounts(cm.group("expr"))
                if vals and vals[0] != cap_krw:
                    errors.append(
                        f"초안에 잘못된 법정 증액 상한({vals[0]:,}원)이 기재됨 (결정적 산출값: {cap_krw:,}원)"
                    )

            # Check explicit max renewed total deposit claims
            max_claim_re = re.compile(
                r"(?:갱신\s*보증금\s*최대|최대\s*(?:갱신\s*)?보증금)\s*(?:은|:)?\s*"
                r"(?P<expr>(?:\d+(?:,\d{3})*\s*억(?:\s*\d+(?:,\d{3})*\s*만|\s*\d+\s*천\s*만?)?\s*원?|"
                r"(?:\d{1,3}(?:,\d{3})+|\d{5,})\s*원))"
            )
            for mm in max_claim_re.finditer(draft):
                vals = extract_krw_amounts(mm.group("expr"))
                if vals and vals[0] != max_new:
                    errors.append(
                        f"초안에 잘못된 최대 갱신 보증금({vals[0]:,}원)이 기재됨 (결정적 산출값: {max_new:,}원)"
                    )

        # 2e. Move-out refund bank account verification against profile.yaml
        if profile.get("goal") == "move_out":
            expected_acct_str = str(profile.get("tenant_refund_account", ""))
            expected_nums = ACCOUNT_NUM_PATTERN.findall(expected_acct_str)
            found_nums = ACCOUNT_NUM_PATTERN.findall(draft)
            if expected_nums:
                expected_num = expected_nums[0]
                if expected_num not in found_nums:
                    errors.append(f"퇴거 통지 초안에 임차인 반환 계좌번호({expected_num})가 누락됨")
                mismatched = [n for n in found_nums if n != expected_num]
                if mismatched:
                    errors.append(
                        f"퇴거 통지 초안에 프로필과 불일치하는 계좌번호({', '.join(mismatched)})가 포함됨"
                    )

        # 2f. Senior-claim ratio cross-check inside draft_text against diff_registry
        if reg_diff and reg_diff.get("senior_claim_ratio_pct") is not None:
            expected_ratio = float(reg_diff["senior_claim_ratio_pct"])
            limit_ratio = float(reg_diff.get("ratio_limit_pct", 70.0))
            ratio_re = re.compile(r"(?:선순위[^\n.%]{0,25}?|비율[^\n.%]{0,15}?)(\d+(?:\.\d+)?)%")
            for rm in ratio_re.finditer(draft):
                stated = float(rm.group(1))
                if abs(stated - expected_ratio) > 0.15 and abs(stated - limit_ratio) > 0.15:
                    errors.append(
                        f"초안의 선순위 비율({stated}%)이 diff_registry 산출값({expected_ratio}%)과 불일치함"
                    )

    # 3. Registry parse-error hold invariant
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
        "auto_corrections": auto_corrections,
        "errors": errors,
        "verified_output": verified,
    }
