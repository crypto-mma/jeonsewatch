"""1-Click Dispute Evidence Markdown Export builder."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from packs.jeonse.templates import LEGAL_DISCLAIMER, _krw_man
from packs.jeonse.tools import DATA_DIR, LAW_PATH


def build_dispute_evidence_markdown(
    *,
    profile: dict[str, Any],
    active_sheet: dict[str, Any] | None,
    control_log: list[dict[str, Any]],
    agents_md: str,
    monthly_digest: list[dict[str, Any]] | None = None,
    data_dir: Path = DATA_DIR,
    law_path: Path = LAW_PATH,
) -> str:
    """Compile a clean, structured Korean dispute-evidence Markdown bundle."""
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    deposit = int(profile.get("deposit_krw", 300_000_000))
    cap_krw = deposit // 20

    contract_path = data_dir / "docs" / "contract.md"
    contract_lines = contract_path.read_text(encoding="utf-8").splitlines() if contract_path.exists() else []
    law_text = law_path.read_text(encoding="utf-8") if law_path.exists() else ""

    lines: list[str] = [
        "# 전세파수꾼 (JeonseWatch) 분쟁 대비 증빙 정리본",
        "",
        f"- 생성 시각: {now_str}",
        f"- 임차인 / 임대인: {profile.get('tenant_name', '김가상')} / {profile.get('landlord_name', '박가상')}",
        f"- 목적물: {profile.get('property_address', '')}",
        f"- 임대보증금: {_krw_man(deposit)} ({deposit:,}원) · 법정 5% 상한: {_krw_man(cap_krw)} ({cap_krw:,}원)",
        f"- 계약 기간: {profile.get('lease_start', '2025-05-15')} ~ {profile.get('lease_end', '2027-05-14')}",
        f"- 임대인 계약서 계좌: {profile.get('contract_landlord_account', '')}",
        f"- 임차인 반환 계좌: {profile.get('tenant_refund_account', '')}",
        "",
        "## 1. 임대차계약서 핵심 조항 원문 (줄 번호 인용)",
        "",
    ]

    key_line_nos = (13, 16, 19, 20, 21, 24, 25, 26, 27, 28)
    for ln in key_line_nos:
        if 1 <= ln <= len(contract_lines):
            lines.append(f"- `docs/contract.md:L{ln}`: {contract_lines[ln - 1]}")

    lines.extend(["", "## 2. 검증된 주택임대차보호법 원문 발췌 (law.go.kr 대조)", ""])
    for raw_line in law_text.splitlines():
        if raw_line.strip().startswith("- **주택임대차보호법"):
            lines.append(raw_line)

    lines.extend(["", "## 3. 현재 대응 사건 및 회신 초안·계산 내역", ""])
    if active_sheet:
        out = active_sheet.get("output") or {}
        ver = active_sheet.get("verifier") or {}
        cap = active_sheet.get("calc_cap") or {}
        win = active_sheet.get("calc_window") or {}
        lines.append(f"- 사건 ID: `{active_sheet.get('event_id', '-')}`")
        lines.append(f"- 제목: {out.get('title') or active_sheet.get('title', '-')}")
        lines.append(f"- 상태: `{active_sheet.get('status', '-')}` (알림 등급: `{active_sheet.get('notification_tier', 'tier_1_immediate')}`)")
        if cap:
            lines.append(f"- 결정적 상한 계산: {cap.get('formula', '-')}")
        if win:
            lines.append(f"- 갱신 통지 기한: {win.get('formula', '-')} ({win.get('d_day_label', '')})")
        if active_sheet.get("sub_issues"):
            lines.append("- 복합 원문 분해 결과:")
            for si in active_sheet["sub_issues"]:
                lines.append(f"  - [{si.get('tokens_hint', '')}] {si.get('label', '')}: {si.get('summary', '')}")
        if ver:
            repair_note = ""
            if ver.get("self_repair_triggered"):
                repair_note = f", Self-Repair={'성공' if ver.get('self_repair_succeeded') else '미통과'}"
            lines.append(
                f"- 서버 근거 검증: **{'통과 (PASS)' if ver.get('passed') else '미통과'}** "
                f"({ver.get('valid_citations', 0)}/{ver.get('checked_citations', 0)}건 확인{repair_note})"
            )
        if out.get("draft_text"):
            lines.extend(["", "### 준비된 회신 초안", "", "```text", str(out["draft_text"]), "```"])
        if out.get("evidence_rows"):
            lines.extend(["", "### 검증된 근거 목록", ""])
            for row in out["evidence_rows"]:
                lines.append(f"- `{row.get('source', '')}` ({row.get('ref', '')}): {row.get('fact', '')}")
    else:
        lines.append("- 선택된 대응 사건이 없습니다.")

    lines.extend(["", "## 4. 사용자 승인·수정·거절 및 보안 차단 감사 로그", ""])
    if control_log:
        lines.append("| 월 | 결정 | 사건 | 처리 내용 |")
        lines.append("|---:|---|---|---|")
        for row in control_log[:20]:
            lines.append(
                f"| {row.get('month', '-')}개월 | {row.get('decision', '-')} | "
                f"{str(row.get('event', '')).replace('|', '/')} | {str(row.get('changed', '')).replace('|', '/')} |"
            )
    else:
        lines.append("- 기록된 감사 로그가 없습니다.")

    if monthly_digest:
        lines.extend(["", "## 5. 월간 1줄 묶음 브리핑 기록 (Tier 2 · 즉시 알림 0건)", ""])
        for item in monthly_digest:
            lines.append(f"- [{item.get('month_key', '')}] {item.get('one_liner', '')}")

    lines.extend(["", "## 6. 장기 선호·거절 규칙 스냅샷 (AGENTS.md)", "", "```markdown", agents_md.strip(), "```", ""])
    lines.extend(["## 7. 면책 고지", "", f"> {LEGAL_DISCLAIMER}", ""])
    return "\n".join(lines)
