"""终审层：证据优先，追问为辅。

分数构成刻意做成两个可解释的加数：
  0.75 × 证据风险  +  0.25 × (1 − 三层追问后剩余的可辩护度)

证据层说「数字与原始披露冲突」时，模型说什么都不能翻案——
这就是为什么权重是 3:1，而不是把二者平均掉。
"""

from __future__ import annotations

from .schema import Claim, ClaimReport, Evidence, Kind, Probe, RuleHit, Verdict

EVIDENCE_WEIGHT = 0.75
PROBE_WEIGHT = 0.25

_EVIDENCE_RISK = {
    "conflict": 0.95,
    "lookahead": 0.95,
    "unavailable": 0.85,
    "matched": 0.0,
}


def _worst_probe(probes: list[Probe]) -> float:
    return min((p.quality for p in probes), default=0.5)


def judge(
    claim: Claim,
    evidence: Evidence,
    rule_hits: list[RuleHit],
    probes: list[Probe],
) -> ClaimReport:
    ev_risk = _EVIDENCE_RISK.get(evidence.status, 0.85)
    weakest = _worst_probe(probes)
    score = round(100 * (EVIDENCE_WEIGHT * ev_risk + PROBE_WEIGHT * (1 - weakest)))
    max_sev = max((h.severity for h in rule_hits), default=0.0)
    top_rule = max(rule_hits, key=lambda h: h.severity) if rule_hits else None

    if claim.kind is Kind.QUALITATIVE:
        verdict = Verdict.FRAGILE
        finding = "定性表述：没有可核对的数字。" + (
            f"三层追问后剩下的是「{top_rule.message}」" if top_rule else "补一个能对回原始披露的数字。"
        )
    elif evidence.status == "conflict":
        verdict = Verdict.CONFLICT
        finding = evidence.reason or "研报数字与原始披露不一致"
    elif evidence.status == "lookahead":
        verdict = Verdict.LOOKAHEAD
        finding = evidence.reason or "研报日期那天，这个数字还没披露"
    elif evidence.status == "unavailable":
        verdict = Verdict.UNVERIFIABLE
        finding = evidence.reason or "找不到可核对的原始披露"
    elif evidence.growth_ok is False:
        verdict = Verdict.FRAGILE
        finding = evidence.reason or "金额对得上，增长率对不上"
    elif max_sev >= 0.55:
        verdict = Verdict.FRAGILE
        finding = top_rule.message if top_rule else "数字对得上，但表述经不起追问"
    else:
        # 原始披露已经证明这个数字，追问层的表现就不能再给它降级。
        # 「能算的绝不给模型」在这里是硬规则，不是权重调到 0.25 的软偏好。
        verdict = Verdict.CORROBORATED
        finding = "金额、期间与原披露一致；追问层不影响已由原始文件证明的结论"

    if verdict is Verdict.CONFLICT:
        fix = "改数字，或删掉这句。原始披露只有一个值，不能有第二个。"
    elif verdict is Verdict.LOOKAHEAD:
        fix = "把研报日期改到披露日之后，或删掉这个尚未发生的数。"
    elif verdict is Verdict.UNVERIFIABLE:
        fix = "补上可映射的报表科目与报告期；映射不了就明确写成「管理层口径，未经审计」。"
    elif verdict is Verdict.FRAGILE:
        fix = "补口径、补报告期、补原始披露链接；补不齐就改成定性表述。"
    else:
        fix = "可以保留，但把 accession 号写进脚注，让读者能自己核。"

    return ClaimReport(
        claim=claim,
        verdict=verdict,
        score=max(0, min(100, score)),
        evidence=evidence,
        rule_hits=rule_hits,
        probes=probes,
        finding=finding,
        fix=fix,
    )
