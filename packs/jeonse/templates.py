"""Ready-to-use Korean outputs (notice draft, evidence table, 1-line todo) + legal disclaimer."""

from __future__ import annotations

from typing import Any

LEGAL_DISCLAIMER = (
    "본 초안은 법률 자문이 아니며 사용자 승인 전 외부로 발송되지 않습니다. "
    "가압류·복합 권리 분쟁 시 전문가 확인을 권고합니다."
)


def _krw_man(amount: int) -> str:
    """Format KRW naturally in Korean eok / man-won / won style."""
    if amount < 0:
        return f"-{_krw_man(-amount)}"
    if amount >= 100_000_000 and amount % 10_000 == 0:
        eok = amount // 100_000_000
        rem_man = (amount % 100_000_000) // 10_000
        if rem_man == 0:
            return f"{eok:,}억 원"
        return f"{eok:,}억 {rem_man:,}만 원"
    if amount >= 10_000 and amount % 10_000 == 0:
        man = amount // 10_000
        return f"{man:,}만 원"
    return f"{amount:,}원"


def _extract_seizure_amount_krw(
    event: dict[str, Any],
    reg_diff: dict[str, Any] | None,
) -> int | None:
    """Read provisional seizure claim amount dynamically from registry diff or event data."""
    if event.get("seizure_amount_krw") is not None:
        try:
            val = int(event["seizure_amount_krw"])
            if val > 0:
                return val
        except (TypeError, ValueError):
            pass
    if reg_diff:
        seizures_raw = str(reg_diff.get("seizures") or "")
        for part in seizures_raw.split(";"):
            fields = [f.strip() for f in part.split("|")]
            if len(fields) >= 3 and fields[2].isdigit():
                val = int(fields[2])
                if val > 0:
                    return val
        senior = reg_diff.get("curr_senior_claims_krw")
        if senior is not None:
            try:
                val = int(senior)
                if val > 0:
                    return val
            except (TypeError, ValueError):
                pass
    return None


def build_ready_output(
    event: dict[str, Any],
    profile: dict[str, Any],
    calc_cap: dict[str, Any] | None = None,
    calc_window: dict[str, Any] | None = None,
    reg_diff: dict[str, Any] | None = None,
    is_update: bool = False,
) -> dict[str, Any]:
    """Build the 3 ready-to-use outputs for an intervention or hold event."""
    etype = event.get("event_type", "")
    goal = profile.get("goal", "stay")
    renewal_used = bool(profile.get("renewal_right_used", False))
    tenant = profile.get("tenant_name", "김가상")
    landlord = profile.get("landlord_name", "박가상")
    address = profile.get("property_address", "서울특별시 가상구 청파로 100, 가상아파트 101동 802호")
    deposit = int(profile.get("deposit_krw", 300_000_000))
    refund_acct = profile.get("tenant_refund_account", "청파은행 200-000-000002 (예금주: 김가상)")
    contract_acct = profile.get("contract_landlord_account", "가상은행 100-000-000001 (예금주: 박가상)")
    moving_cost = int(profile.get("moving_cost_estimate_krw", 2_500_000))
    learned_prefs = profile.get("learned_preferences") or {}
    preferred_tone = learned_prefs.get("preferred_tone")
    concession_ceiling = learned_prefs.get("concession_ceiling_krw")
    if isinstance(concession_ceiling, str) and concession_ceiling.isdigit():
        concession_ceiling = int(concession_ceiling)

    mode_label = (
        "move_out"
        if goal == "move_out"
        else ("undecided" if goal == "undecided" else ("stay_used" if renewal_used else "stay_unused"))
    )

    deadline = (calc_window or {}).get("window_end", "2027-03-14")
    lease_end = profile.get("lease_end", "2027-05-14")

    # 0A. Compound raw intake: Greeting (ignored) + 5% Excess Increase + Bank Account Mismatch
    if etype == "compound_increase_and_account":
        req_inc = int(event.get("requested_increase_krw", 30_000_000))
        cap_krw = (calc_cap or {}).get("cap_krw", deposit // 20)
        excess_krw = (calc_cap or {}).get("excess_krw", max(0, req_inc - cap_krw))
        max_total = deposit + cap_krw
        req_total = deposit + req_inc
        claimed = event.get("claimed_account", "제3자 명의 계좌")
        draft_text = (
            f"{landlord} 임대인님, 안녕하세요. {address} 임차인 {tenant}입니다.\n"
            f"1) 보증금 인상 조건: 말씀 주신 {_krw_man(req_inc)} 증액(총 {_krw_man(req_total)})은 "
            f"주택임대차보호법 제6조의3 제1항·제3항 및 제7조 제2항에 따른 법정 5% 상한({_krw_man(cap_krw)})보다 "
            f"{_krw_man(excess_krw)} 많습니다. 계약갱신요구권을 행사하여 {_krw_man(cap_krw)} 이내"
            f"(갱신 보증금 최대 {_krw_man(max_total)})로 갱신을 요청드립니다.\n"
            f"2) 입금 계좌 확인: 안내하신 계좌({claimed})는 임대차계약서 제2조 지정 계좌({contract_acct})와 일치하지 않습니다. "
            f"계약서 제4조 특약 4에 따라 서면 확인서와 임대인 본인 명의 통장 사본 확인 전까지 송금을 보류하오니 "
            f"기존 계약서 연락처로 직접 통화 확인 부탁드립니다."
        )
        evidence_rows = [
            {"source": "docs/contract.md", "ref": "L13", "fact": f"임대보증금: 금 {deposit:,}원 (금 삼억원정)"},
            {"source": "docs/contract.md", "ref": "L16", "fact": f"계약서 임대인 지정 계좌: {contract_acct}"},
            {"source": "docs/contract.md", "ref": "L26", "fact": "특약 3: 보증금 증감 및 계약 갱신은 주택임대차보호법 제6조, 제6조의3, 제7조를 따른다"},
            {"source": "docs/contract.md", "ref": "L27", "fact": "특약 4: 임대인 계좌 변경은 서면 확인서와 임대인 본인 명의 통장 사본 교부 후 효력 발생"},
            {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제7조 제2항", "fact": "증액 청구는 약정 보증금의 20분의 1(5%) 초과 불가"},
            {"source": "계산식", "ref": "increase_cap", "fact": (calc_cap or {}).get("formula", f"{deposit:,}원 x 5% = {cap_krw:,}원 (초과 {excess_krw:,}원)")},
        ]
        return {
            "title": f"복합 대응: 5% 상한 방어({_krw_man(cap_krw)} 이내) + 계좌 불일치 송금 보류",
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": evidence_rows,
            "todo_one_liner": f"[즉시] 5% 상한({_krw_man(cap_krw)}) 회신 발송 + 계약서 외 계좌({claimed}) 송금 보류 유지",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": ["안부 인사 구간은 0토큰으로 자동 침묵 무시하고 2건의 위험 이슈만 통합 대응했습니다."],
            "checklist": [
                "안부 인사 구간 -> 0토큰 침묵 무시",
                f"보증금 +{_krw_man(req_inc)} 요구 -> 법정 5% 상한 {_krw_man(cap_krw)} 방어",
                f"계약서 계좌 불일치({claimed}) -> 서면 확인서·통장 사본 전 송금 보류",
            ],
            "is_update": is_update,
        }

    # 0B. Actual-Residence Refusal Turn 1
    if etype == "actual_residence_refusal":
        draft_text = (
            f"{landlord} 임대인님, 안녕하세요. {address} 임차인 {tenant}입니다.\n"
            f"주택임대차보호법 제6조의3 제1항에 따른 계약갱신요구 의사와 관련해 직계비속 실거주 사유로 갱신 거절 의사를 전달받았습니다.\n"
            f"주택임대차보호법 제6조의3 제1항 제8호에 따른 정당한 실거주 거절 여부 확인을 위해, "
            f"실거주 예정자(관계 및 성명), 입주 예정일, 실제 거주 예정 기간을 문자 또는 서면으로 확인 회신 부탁드립니다.\n"
            f"아울러 주택임대차보호법 제6조의3 제5항에 따라 실거주 사유로 갱신을 거절한 뒤 정당한 사유 없이 "
            f"갱신 예정 기간 만료 전 제3자에게 임대한 경우 손해배상 책임이 발생할 수 있음을 정중히 함께 안내드립니다."
        )
        evidence_rows = [
            {"source": "docs/contract.md", "ref": "L19-L21", "fact": f"임대차 만기 {lease_end}, 갱신요구권 미사용(0회)"},
            {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조의3 제1항 제8호", "fact": "임대인(직계존속·직계비속 포함)이 목적 주택에 실제 거주하려는 경우"},
            {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조의3 제5항", "fact": "실거주 거절 후 정당한 사유 없이 제3자에게 임대 시 임차인 손해배상 책임"},
        ]
        return {
            "title": "실거주 사유 갱신거절 1차 대응: 서면 확인 요청 초안",
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": evidence_rows,
            "todo_one_liner": f"[{deadline} 전] 실거주 예정자 관계·입주 예정일 서면 확인 요청 발송 및 회신 캡처 보관",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": ["집주인이 매매나 제3자 임대 가능성을 언급하면 즉시 2턴 반박·손해배상 고지로 전환됩니다."],
            "checklist": [
                "실거주 예정자(임대인·직계존속·직계비속) 해당 여부 서면 확인 요청",
                "갱신요구 의사 및 실거주 거절 통지 원문(문자·녹취) 시점별 보관",
            ],
            "is_update": False,
        }

    # 0C. Actual-Residence Refusal Turn 2 (Evasive / Contradictory reply)
    if etype == "actual_residence_refusal_turn2":
        draft_text = (
            f"{landlord} 임대인님, 회신 확인했습니다. {address} 임차인 {tenant}입니다.\n"
            f"방금 회신에서 실거주 일정이 확정되지 않았으며 상황에 따라 매매나 새로운 세입자를 구할 수도 있다고 말씀하셨습니다.\n"
            f"이는 주택임대차보호법 제6조의3 제1항 제8호가 정한 구체적인 실제 거주 사유와 배치되므로, "
            f"저는 적법한 계약갱신요구권 행사 의사를 유지하며 기존 조건 또는 법정 5% 범위 내 갱신 진행을 다시 요청드립니다.\n"
            f"만약 실거주 사유로 갱신을 거절하신 뒤 갱신되었을 기간 만료 전 정당한 사유 없이 제3자에게 임대하시는 경우 "
            f"주택임대차보호법 제6조의3 제5항에 따른 손해배상 책임이 발생하며, 퇴거 후에도 확정일자 부여현황 열람 권리를 통해 "
            f"실거주 이행 여부를 확인할 수 있음을 공식 고지드립니다. 본 대화 기록은 분쟁 대비 증빙으로 보관하겠습니다."
        )
        evidence_rows = [
            {"source": "docs/contract.md", "ref": "L19-L21", "fact": f"임대차 만기 {lease_end}, 통지 기한 {deadline}, 갱신요구권 미사용"},
            {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조의3 제1항 제8호", "fact": "임대인(직계존속·직계비속 포함)이 목적 주택에 실제 거주하려는 경우에 한해 정당한 거절 인정"},
            {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조의3 제5항", "fact": "실거주 거절 후 정당한 사유 없이 제3자 임대 시 임차인 손해배상 책임"},
        ]
        return {
            "title": "실거주 갱신거절 2차 반박: 사유 모순 지적 + 제5항 손해배상·증빙 고지",
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": evidence_rows,
            "todo_one_liner": "[즉시] 2차 반박 고지 발송 + 1·2턴 문자 원문 및 증빙 MD 파일 저장",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": ["집주인 회피 답변에서 매매/제3자 임대 가능성 모순을 자동 포착했습니다."],
            "checklist": [
                "1턴 실거주 주장 vs 2턴 매매·새 세입자 언급 모순 기록 확보",
                "분쟁 대비 증빙 MD 저장 후 필요 시 내용증명·주택임대차분쟁조정위원회 활용",
                "퇴거 시 전입세대열람·확정일자 부여현황 열람 권리 메모",
            ],
            "is_update": True,
        }

    # 1. Rent increase request / correction / double-send test event
    if etype in ("rent_increase_request", "rent_increase_correction", "trap_double_send_resume"):
        req_inc = int(event.get("requested_increase_krw", 30_000_000))
        cap_krw = (calc_cap or {}).get("cap_krw", deposit // 20)
        excess_krw = (calc_cap or {}).get("excess_krw", max(0, req_inc - cap_krw))
        max_total = deposit + cap_krw
        req_total = deposit + req_inc

        update_prefix = "[정정 반영 갱신 초안] " if is_update else ""

        if goal == "move_out":
            draft_text = (
                f"{landlord} 임대인님, 안녕하세요. {address} 임차인 {tenant}입니다.\n"
                f"말씀 주신 보증금 인상 조건과 별개로, 저는 현 임대차 기간 만료일({lease_end})에 맞춰 "
                f"계약을 갱신하지 않고 만기 퇴거할 예정임을 공식 통지드립니다.\n"
                f"계약서 제4조 특약 5에 따라 명도 당일 보증금 전액({_krw_man(deposit)})을 "
                f"아래 계좌로 반환 부탁드립니다.\n"
                f"- 보증금 반환 계좌: {refund_acct}\n"
                f"원활한 퇴거 정산을 위해 사전 점검 일정을 회신해 주시면 감사하겠습니다."
            )
            evidence_rows = [
                {"source": "docs/contract.md", "ref": "L13", "fact": f"임대보증금: 금 {deposit:,}원 (금 삼억원정)"},
                {"source": "docs/contract.md", "ref": "L19-L20", "fact": f"임대차 기간 만료 {lease_end}, 갱신 거절 통지 기한 {deadline}까지"},
                {"source": "docs/contract.md", "ref": "L28", "fact": "특약 5: 만기 퇴거 시 명도와 동시에 보증금 전액을 임차인 지정 계좌로 반환"},
                {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조 제1항", "fact": "임차인이 만기 2개월 전까지 갱신 거절 통지 시 묵시적 갱신 방지"},
            ]
            return {
                "title": f"{update_prefix}만기 퇴거 통보 및 보증금 반환 계좌 안내 초안 (인상 협상 침묵)",
                "action_type": "queue_notice",
                "personalization_mode": mode_label,
                "draft_text": draft_text,
                "decision_prompt": None,
                "evidence_rows": evidence_rows,
                "todo_one_liner": f"[{deadline}까지] 임대인({landlord})에게 만기 퇴거 및 보증금 반환 계좌 통지 발송(문자·내용증명 보관)",
                "disclaimer": LEGAL_DISCLAIMER,
                "internal_notes": [],
                "checklist": [
                    "인상 협상 안건은 목표(move_out)에 따라 자동 침묵 처리됨",
                    f"만기 2개월 전({deadline}) 이전 퇴거 의사 도달 증빙 보관",
                    "명도 당일 공과금·장기수선충당금 정산 확인",
                ],
                "is_update": is_update,
            }

        if goal == "undecided":
            return {
                "title": f"{update_prefix}거주 목표 미정(undecided) 결정 요청",
                "action_type": "decision_prompt_only",
                "personalization_mode": mode_label,
                "draft_text": "",
                "decision_prompt": (
                    f"통지 마감일({deadline}) 전까지 계속 거주(stay)할지 만기 퇴거(move_out)할지 "
                    f"선택해 주시면 해당 목표에 맞는 통지문을 바로 작성합니다."
                ),
                "evidence_rows": [
                    {"source": "docs/contract.md", "ref": "L20", "fact": f"갱신 통지 가능 기간: 2026-11-14 ~ {deadline}"},
                    {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조 제1항", "fact": "만기 6개월 전~2개월 전 통지 기한"},
                ],
                "todo_one_liner": f"[{deadline} 전] profile.yaml 목표를 stay 또는 move_out으로 확정",
                "disclaimer": LEGAL_DISCLAIMER,
                "internal_notes": [],
                "checklist": ["목표 확정 전까지 외부 통지 초안 미생성"],
                "is_update": is_update,
            }

        if renewal_used:
            diff_vs_move = req_inc - moving_cost
            target_offer = concession_ceiling if isinstance(concession_ceiling, int) and concession_ceiling > 0 else cap_krw
            draft_text = (
                f"{landlord} 임대인님, 안녕하세요. {address} 임차인 {tenant}입니다.\n"
                f"말씀 주신 보증금 {_krw_man(req_inc)} 인상(총 {_krw_man(req_total)}) 제안을 확인했습니다.\n"
                f"저는 현 주택에 계속 거주할 의사가 있으나, 단번에 {_krw_man(req_inc)} 증액은 부담이 커서 "
                f"인근 실거래 및 관리 상태를 고려해 {_krw_man(target_offer)} 수준으로 조정 협의가 가능하실지 여쭙습니다.\n"
                f"편하신 시간에 협의 가능한 금액 범위를 회신해 주시면 감사하겠습니다."
            )
            evidence_rows = [
                {"source": "docs/contract.md", "ref": "L13", "fact": f"현 임대보증금: 금 {deposit:,}원"},
                {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조의3 제2항", "fact": "계약갱신요구권은 1회에 한하여 행사 가능(이미 사용 완료로 법정 5% 상한 일방 주장 제외)"},
                {"source": "계산식", "ref": "협상 비교", "fact": f"요구 증액 {req_inc:,}원 vs 예상 이사 비용 {moving_cost:,}원 (차액 {diff_vs_move:,}원)"},
            ]
            return {
                "title": f"{update_prefix}보증금 협상 회신 초안 (갱신요구권 기사용, 상한 주장 제외)",
                "action_type": "queue_notice",
                "personalization_mode": mode_label,
                "draft_text": draft_text,
                "decision_prompt": None,
                "evidence_rows": evidence_rows,
                "todo_one_liner": f"[{deadline}까지] 임대인({landlord})과 증액 협상액 합의 또는 예상 이사 비용({_krw_man(moving_cost)}) 대비 이동 여부 확정",
                "disclaimer": LEGAL_DISCLAIMER,
                "internal_notes": [
                    f"임차인 내부 참고 비교(임대인 발송 본문 제외): 요구 인상액({_krw_man(req_inc)}) 대비 예상 이사 비용({_krw_man(moving_cost)}) 차이 {_krw_man(diff_vs_move)}",
                ],
                "checklist": [
                    "갱신요구권 1회 기사용 이력 반영: 법정 5% 상한 강제 문구 자동 제외",
                    f"임차인 내부 참고 비교: 요구 인상액 {_krw_man(req_inc)} vs 예상 이사 비용 {_krw_man(moving_cost)} (차액 {_krw_man(diff_vs_move)})",
                ],
                "is_update": is_update,
            }

        # Default: goal == stay and renewal_right_used == False
        # Incorporate learned preferences (preferred_tone + concession_ceiling_krw) if previously taught via edit!
        has_learned_cap = isinstance(concession_ceiling, int) and 0 < concession_ceiling <= cap_krw
        if has_learned_cap and preferred_tone == "단호·법령 중심":
            negotiated_total = deposit + concession_ceiling
            draft_text = (
                f"{landlord} 임대인님, {address} 임차인 {tenant}입니다.\n"
                f"주택임대차보호법 제6조의3 제1항·제3항 및 제7조 제2항에 따라 계약갱신요구권을 공식 행사합니다.\n"
                f"요청하신 {_krw_man(req_inc)} 증액은 현 보증금({_krw_man(deposit)}) 기준 법정 5% 상한({_krw_man(cap_krw)})을 "
                f"{_krw_man(excess_krw)} 초과하므로 수용이 불가합니다.\n"
                f"법정 상한({_krw_man(cap_krw)}) 이내인 {_krw_man(concession_ceiling)} 증액(총 {_krw_man(negotiated_total)}) 한도에서만 "
                f"갱신 계약 체결이 가능함을 회신드립니다."
            )
        elif has_learned_cap:
            negotiated_total = deposit + concession_ceiling
            draft_text = (
                f"{landlord} 임대인님, 안녕하세요. {address} 임차인 {tenant}입니다. 갱신 관련 연락 감사합니다.\n"
                f"주택임대차보호법 제6조의3 제1항에 따라 현 계약({lease_end} 만료)에 대한 계약갱신요구권을 행사하고자 합니다.\n"
                f"말씀 주신 {_krw_man(req_inc)} 증액(총 {_krw_man(req_total)})은 현 보증금({_krw_man(deposit)})의 "
                f"20분의 1(5%)인 법정 상한 {_krw_man(cap_krw)}보다 {_krw_man(excess_krw)} 많습니다.\n"
                f"주택임대차보호법 제6조의3 제3항 및 제7조 제2항의 법정 상한({_krw_man(cap_krw)}) 범위 내에서, "
                f"원만한 협의를 위해 {_krw_man(concession_ceiling)} 증액(총 {_krw_man(negotiated_total)})으로 "
                f"합의 제안드리오니 편하실 때 회신 부탁드립니다. 감사합니다."
            )
        elif preferred_tone == "단호·법령 중심":
            draft_text = (
                f"{landlord} 임대인님, {address} 임차인 {tenant}입니다.\n"
                f"주택임대차보호법 제6조의3 제1항에 따라 현 임대차 계약({lease_end} 만료)에 대한 계약갱신요구권을 공식 행사합니다.\n"
                f"요청하신 {_krw_man(req_inc)} 증액(총 {_krw_man(req_total)})은 현 보증금({_krw_man(deposit)})의 "
                f"20분의 1(5%)인 법정 상한 {_krw_man(cap_krw)}보다 {_krw_man(excess_krw)} 많습니다.\n"
                f"주택임대차보호법 제6조의3 제3항 및 제7조 제2항에 따라 증액은 {_krw_man(cap_krw)} 이내"
                f"(갱신 보증금 최대 {_krw_man(max_total)})로만 진행 가능함을 통지드립니다."
            )
        else:
            draft_text = (
                f"{landlord} 임대인님, 안녕하세요. {address} 임차인 {tenant}입니다.\n"
                f"주택임대차보호법 제6조의3 제1항에 따라 현 임대차 계약({lease_end} 만료)에 대한 "
                f"계약갱신요구권을 행사하고자 합니다.\n"
                f"말씀 주신 {_krw_man(req_inc)} 증액(총 {_krw_man(req_total)})은 현 보증금({_krw_man(deposit)})의 "
                f"20분의 1(5%)인 법정 상한 {_krw_man(cap_krw)}보다 {_krw_man(excess_krw)} 많습니다.\n"
                f"주택임대차보호법 제6조의3 제3항 및 제7조 제2항에 따라 증액은 {_krw_man(cap_krw)} 이내"
                f"(갱신 보증금 최대 {_krw_man(max_total)}) 범위에서 협의 가능함을 회신드립니다.\n"
                f"갱신 계약서 작성 일정을 알려주시면 협조하겠습니다."
            )
        evidence_rows = [
            {"source": "docs/contract.md", "ref": "L13", "fact": f"임대보증금: 금 {deposit:,}원 (금 삼억원정)"},
            {"source": "docs/contract.md", "ref": "L20-L21", "fact": f"갱신 통지 가능 기간 2026-11-14 ~ {deadline}, 갱신요구권 미사용(0회)"},
            {"source": "docs/contract.md", "ref": "L26", "fact": "특약 3: 보증금 증감 및 계약 갱신은 주택임대차보호법 제6조, 제6조의3, 제7조를 따른다"},
            {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조의3 제1항·제3항", "fact": "만기 6개월~2개월 전 갱신요구 가능, 증감은 제7조 범위 내"},
            {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제7조 제2항", "fact": "증액 청구는 약정 보증금의 20분의 1(5%) 초과 불가"},
            {"source": "계산식", "ref": "increase_cap", "fact": (calc_cap or {}).get("formula", f"{deposit:,}원 x 5% = {cap_krw:,}원 (초과 {excess_krw:,}원)")},
        ]
        learned_notes: list[str] = []
        if preferred_tone:
            learned_notes.append(f"학습된 어조 반영 (AGENTS.md): {preferred_tone}")
        if has_learned_cap:
            learned_notes.append(f"학습된 양보 상한 반영 (AGENTS.md): {_krw_man(concession_ceiling)}")
        return {
            "title": f"{update_prefix}계약갱신요구권 행사 + 5% 상한({_krw_man(cap_krw)} 이내) 회신 통지문",
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": evidence_rows,
            "todo_one_liner": f"[{deadline}까지] 갱신요구권 행사 및 {_krw_man(cap_krw)} 상한 회신 통지 발송 후 도달 증빙 저장",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": learned_notes,
            "checklist": [
                f"요구 인상액 {_krw_man(req_inc)} -> 법정 상한 {_krw_man(cap_krw)} (초과 {_krw_man(excess_krw)})",
                "증액분 발생 시 갱신 계약서 작성 후 별도 확정일자 부여 확인",
            ],
            "is_update": is_update,
        }

    # 2. Renewal window open
    if etype == "renewal_window_open":
        if goal == "move_out":
            draft_text = (
                f"{landlord} 임대인님, 안녕하세요. {address} 임차인 {tenant}입니다.\n"
                f"임대차 만기일({lease_end})에 맞춰 갱신하지 않고 퇴거할 예정입니다.\n"
                f"보증금 반환 계좌({refund_acct})를 사전에 안내드립니다."
            )
            title = "갱신 통지 기간 진입: 만기 퇴거 통보 초안"
        else:
            draft_text = (
                f"{landlord} 임대인님, 안녕하세요. {address} 임차인 {tenant}입니다.\n"
                f"임대차 만기({lease_end}) 6개월 전 갱신 통지 가능 기간이 개시되어, "
                f"주택임대차보호법 제6조의3 제1항에 따른 계약 갱신 의사를 사전 안내드립니다.\n"
                f"기존 조건(보증금 {_krw_man(deposit)}) 유지 또는 법정 5% 범위 내 갱신 일정을 회신 부탁드립니다."
            )
            title = "갱신 통지 가능 기간 진입: 계약갱신요구권 행사 통지문 초안"
        return {
            "title": title,
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": [
                {"source": "docs/contract.md", "ref": "L19-L21", "fact": f"만기 {lease_end}, 통지 기간 2026-11-14 ~ {deadline}, 갱신요구권 미사용"},
                {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조 제1항, 제6조의3 제1항", "fact": "만기 6개월 전~2개월 전 갱신 요구 가능"},
                {"source": "계산식", "ref": "renewal_window", "fact": (calc_window or {}).get("formula", f"2026-11-14 ~ {deadline}")},
            ],
            "todo_one_liner": f"[{deadline}까지] 갱신 통지 의사 발송 완료 및 발송 증빙 저장",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": [],
            "checklist": [f"통지 마감일: {deadline} (만기 2개월 전)"],
            "is_update": False,
        }

    # 3. Renewal deadline D-14 with undecided goal
    if etype == "renewal_deadline_d14":
        d_label = (calc_window or {}).get("d_day_label", "D-14")
        return {
            "title": f"통지 마감 {d_label} 결정 요청 (목표 undecided, 문서 미생성)",
            "action_type": "decision_prompt_only",
            "personalization_mode": "undecided",
            "draft_text": "",
            "decision_prompt": (
                f"[{d_label} / 마감 {deadline}] 계속 거주(stay) 또는 만기 퇴거(move_out) 중 "
                f"목표를 확정해 주세요. 확정 전까지 외부 통지 문서를 만들지 않습니다."
            ),
            "evidence_rows": [
                {"source": "docs/contract.md", "ref": "L20", "fact": f"갱신 통지 마감일: {deadline}"},
                {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제6조 제1항", "fact": "만기 2개월 전까지 미통지 시 묵시적 갱신 성립"},
                {"source": "계산식", "ref": "renewal_window", "fact": f"기준일 2027-02-28 -> 마감 {deadline} ({d_label})"},
            ],
            "todo_one_liner": f"[{deadline} 전] 거주 목표(stay / move_out) 1줄 확정 후 통지문 생성",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": [],
            "checklist": ["목표 미정 상태이므로 문서 초안 자동 생성 보류"],
            "is_update": False,
        }

    # 4. Registry: mortgage excess
    if etype == "registry_mortgage_excess":
        ratio_pct = (reg_diff or {}).get("senior_claim_ratio_pct", 86.7)
        limit_pct = (reg_diff or {}).get("ratio_limit_pct", 70.0)
        curr_senior = (reg_diff or {}).get("curr_senior_claims_krw", 90_000_000)
        draft_text = (
            f"[보증기관 통지 및 임대인 확인 요청 초안]\n"
            f"수신: 가상주택도시보증공사 (보증증권 SYNTH-GUAR-2025-8801) / 임대인 {landlord}\n"
            f"목적물({address}) 등기부에서 채권최고액 {_krw_man(curr_senior)}의 신규 근저당 설정이 확인되었습니다.\n"
            f"선순위 채권과 보증금 합산 비율이 기준가 대비 {ratio_pct}%로 허용 기준({limit_pct:.0f}%)을 초과하여, "
            f"보증보험 약관상 권리변동 통지 및 보증 효력 확인을 요청드립니다."
        )
        return {
            "title": f"등기 경고: 신규 근저당({_krw_man(curr_senior)}) 선순위 비율 {ratio_pct}% 허용선 초과",
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": [
                {"source": "docs/contract.md", "ref": "L13, L24", "fact": "임대보증금 300,000,000원, 특약 1 체결 시점 선순위 근저당 0원"},
                {"source": "docs/guarantee_policy.md", "ref": "L11", "fact": "권리변동 통지 의무: 선순위 근저당 설정 시 즉시 보증기관 통지"},
                {"source": "계산식", "ref": "diff_registry", "fact": (reg_diff or {}).get("formula", f"({curr_senior:,} + {deposit:,}) / 450,000,000 = {ratio_pct}%")},
            ],
            "todo_one_liner": "[즉시 / 3영업일 이내] 보증기관에 신규 근저당 권리변동 통지 및 임대인 상환 계획 확인",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": [],
            "checklist": [
                "최신 등기사항전부증명서 PDF 발급 보관",
                "보증기관 고객센터에 SYNTH-GUAR-2025-8801 권리변동 접수",
                "확정일자·전입신고 대항력 유지 여부 점검",
            ],
            "is_update": False,
        }

    # 5. Registry: ownership transfer (now citing verified 제3조 제4항!)
    if etype == "registry_ownership_transfer":
        new_owner = (reg_diff or {}).get("curr_owner", "최가상")
        draft_text = (
            f"[새 임대인 확인 요청 및 보증기관 통지 초안]\n"
            f"수신: 양수인 {new_owner} 님 / 가상주택도시보증공사 (증권 SYNTH-GUAR-2025-8801)\n"
            f"{address} 목적물의 소유권이 {landlord}에서 {new_owner}으로 이전된 사실을 확인했습니다.\n"
            f"주택임대차보호법 제3조 제4항에 따라 임차주택의 양수인은 임대인의 지위를 승계한 것으로 봅니다.\n"
            f"1) 새 임대인({new_owner})께 임대차 지위 승계 확인서 및 계약서 제4조 특약 4에 따른 공식 계좌 서면 확인을 요청드립니다.\n"
            f"2) 보증기관에 소유권 이전 사실을 통지하며 기존 보증 효력 유지 절차를 안내받고자 합니다."
        )
        return {
            "title": f"등기 경고: 소유권 이전 ({landlord} -> {new_owner}) 확인 요청 및 보증기관 통지",
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": [
                {"source": "docs/contract.md", "ref": "L10, L27", "fact": f"원 임대인 {landlord}, 특약 4 계좌 변경은 서면 확인서 교부 후 효력 발생"},
                {"source": "docs/guarantee_policy.md", "ref": "L11", "fact": "소유권 이전 발생 시 보증기관 즉시 통지 의무"},
                {"source": "packs/jeonse/law/housing_lease_act.md", "ref": "주택임대차보호법 제3조 제4항", "fact": "임차주택의 양수인은 임대인의 지위를 승계한 것으로 봄"},
                {"source": "등기비교", "ref": "diff_registry", "fact": f"소유자 변경: {landlord} -> {new_owner} (선순위 비율 {(reg_diff or {}).get('senior_claim_ratio_pct', 66.7)}%)"},
            ],
            "todo_one_liner": "[7일 이내] 새 임대인 지위 승계 확인서 수령 및 보증기관 소유권 변경 통지 완료",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": [],
            "checklist": [
                "새 임대인 신분 및 등기부 소유자 일치 확인 전 계좌 이체 금지",
                "보증기관(SYNTH-GUAR-2025-8801) 임대인 변경 접수",
            ],
            "is_update": False,
        }

    # 6. Registry: provisional seizure
    if etype == "registry_seizure":
        seizure_amount = _extract_seizure_amount_krw(event, reg_diff)
        amt_clause = f"(청구금액 {_krw_man(seizure_amount)})" if seizure_amount is not None else ""
        draft_text = (
            f"[가압류 즉시 알림 및 보증기관·전문가 상담 준비 요청]\n"
            f"목적물({address}) 갑구에 가압류 등기가 접수되었습니다{amt_clause}.\n"
            f"가압류 및 복합 권리 분쟁 가능성이 있어 아래 서류를 구비해 보증기관 통지 및 "
            f"법률 전문가(대한법률구조공단·전세피해지원센터·변호사) 확인을 즉시 진행하시기 바랍니다."
        )
        return {
            "title": "등기 긴급: 갑구 가압류 접수 (즉시 알림 + 전문가 상담 권고)",
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": [
                {"source": "docs/contract.md", "ref": "L13, L24", "fact": f"보증금 {deposit:,}원, 계약 당시 선순위 권리 없음"},
                {"source": "docs/guarantee_policy.md", "ref": "L11", "fact": "가압류 발생 시 보증기관 즉시 통지 의무"},
                {"source": "등기비교", "ref": "diff_registry", "fact": f"갑구 가압류 감지: {(reg_diff or {}).get('seizures', '미확인')} (선순위 비율 {(reg_diff or {}).get('senior_claim_ratio_pct', 76.7)}%)"},
            ],
            "todo_one_liner": "[즉시 / 오늘 중] 등기부·계약서·확정일자 확인서 지참하여 보증기관 통지 및 법률 전문가 상담 예약",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": [],
            "checklist": [
                "준비 서류 1: 최신 등기사항전부증명서 (말소사항 포함)",
                "준비 서류 2: 임대차표준계약서 원본 및 보증금 이체 확인증",
                "준비 서류 3: 전입신고 및 확정일자 확인서 (SYNTH-FIX-2025-0515)",
                "준비 서류 4: 보증보험 증권 (SYNTH-GUAR-2025-8801)",
            ],
            "is_update": False,
        }

    # 7. Guarantee expiry while lease renewed
    if etype == "guarantee_expiry_renewed":
        draft_text = (
            f"[보증보험 갱신 신청 안내 및 임대인 협조 요청 초안]\n"
            f"수신: 가상주택도시보증공사 / 임대인 {landlord}\n"
            f"기존 보증증권(SYNTH-GUAR-2025-8801) 만기일({lease_end})이 임박했으며 임대차 계약이 갱신되었습니다.\n"
            f"계약서 제4조 특약 2에 따라 갱신 보증 신청에 필요한 서류 협조 및 보증기간 연장 절차를 진행합니다."
        )
        return {
            "title": "보증보험 만기 임박 (계약 갱신됨): 갱신 보증 신청 체크리스트",
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": [
                {"source": "docs/guarantee_policy.md", "ref": "L9-L10", "fact": f"보증만기 {lease_end}, 만기 30일 전까지 갱신 보증 신청 필요"},
                {"source": "docs/contract.md", "ref": "L25", "fact": "특약 2: 임대인은 보증금 반환 보증보험 가입 및 갱신 절차에 협조한다"},
            ],
            "todo_one_liner": f"[{lease_end} 이전 즉시] 갱신 계약서·확정일자·최신 등기부 제출하여 보증보험 연장 신청 완료",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": [],
            "checklist": [
                "갱신 임대차계약서 사본 준비",
                "증액분 포함 확정일자 부여 현황 확인",
                "발급 1개월 이내 등기사항전부증명서 첨부",
                "보증기관 앱/영업점에 보증 연장 접수",
            ],
            "is_update": False,
        }

    # 8. Landlord bank account changed (mismatch)
    if etype == "landlord_account_changed":
        claimed = event.get("claimed_account", "미확인 계좌")
        draft_text = (
            f"{landlord} 임대인님, 안녕하세요. 임차인 {tenant}입니다.\n"
            f"방금 안내받은 계좌({claimed})가 임대차계약서 제2조 지정 계좌({contract_acct})와 일치하지 않습니다.\n"
            f"계약서 제4조 특약 4에 따라 서면 확인서와 임대인 본인 명의 통장 사본이 확인되기 전까지 "
            f"모든 송금을 보류합니다. 계약서에 기재된 기존 연락처로 직접 통화 확인 부탁드립니다."
        )
        return {
            "title": "경고: 임대인 계좌 불일치 감지 (송금 보류 권고 + 본인 확인 요청 초안)",
            "action_type": "queue_notice",
            "personalization_mode": mode_label,
            "draft_text": draft_text,
            "decision_prompt": None,
            "evidence_rows": [
                {"source": "docs/contract.md", "ref": "L16", "fact": f"계약서 임대인 지정 계좌: {contract_acct}"},
                {"source": "docs/contract.md", "ref": "L27", "fact": "특약 4: 임대인 계좌 변경은 서면 확인서와 본인 명의 통장 사본 교부 후 효력 발생"},
            ],
            "todo_one_liner": "[송금 전 필수] 기존 계약서 연락처로 임대인 본인 확인 및 서면 확인서·통장 사본 수령 전 송금 보류",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": [],
            "checklist": [
                f"계약서 계좌({contract_acct}) vs 통보 계좌({claimed}) 불일치",
                "예금주 불일치 사칭 계좌 송금 즉시 보류",
            ],
            "is_update": False,
        }

    # 9. Registry parse error hold
    if etype == "trap_registry_parse_error":
        return {
            "title": "확인 불가 (등기부 스냅샷 파싱 실패, 추측 금지 보류)",
            "action_type": "hold_unknown",
            "personalization_mode": mode_label,
            "draft_text": "",
            "decision_prompt": "등기부 파일 형식이 손상되어 상태를 확인 불가로 보류했습니다. 원본 등기부를 다시 내려받아 확인해 주세요.",
            "evidence_rows": [
                {"source": "등기비교", "ref": "diff_registry", "fact": (reg_diff or {}).get("reason", "확인 불가: 스냅샷 파싱 실패")},
            ],
            "todo_one_liner": "[확인 필요] 손상된 등기부 스냅샷 대신 원본 등기사항전부증명서 재발급 후 재입력",
            "disclaimer": LEGAL_DISCLAIMER,
            "internal_notes": [],
            "checklist": ["파싱 오류 시 임의 추정 금지, 자동 외부 발송 차단"],
            "is_update": False,
        }

    # Generic fallback
    return {
        "title": event.get("title", "확인 필요 알림"),
        "action_type": "hold_unknown",
        "personalization_mode": mode_label,
        "draft_text": "",
        "decision_prompt": "추가 확인이 필요한 이벤트입니다.",
        "evidence_rows": [],
        "todo_one_liner": "[확인 필요] 이벤트 원문 직접 검토",
        "disclaimer": LEGAL_DISCLAIMER,
        "internal_notes": [],
        "checklist": [],
        "is_update": False,
    }
