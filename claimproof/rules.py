"""确定性规则：能在证据之外用算术或文本判断的，绝不让模型判断。"""

from __future__ import annotations

from .schema import Claim, Kind, RuleHit

_GROWTH_TOLERANCE = 1.5


def growth_recompute(claim: Claim) -> list[RuleHit]:
    """研报自己给的「由 A 增长至 B，同比增长 X%」——先算一遍。"""
    if claim.kind is not Kind.NUMBER:
        return []
    frm = claim.value.get("stated_prior")
    to = claim.value.get("stated")
    pct = claim.value.get("growth_pct")
    direction = claim.value.get("growth_dir", 0)
    if not all(isinstance(x, (int, float)) for x in (frm, to, pct)) or not direction:
        return []
    if frm == 0:
        return [RuleHit("growth_recompute", 0.9, "研报自己给的基数为 0，增长率不可定义")]
    calc = (to - frm) / abs(frm) * 100
    written = pct * direction
    if abs(calc - written) > _GROWTH_TOLERANCE:
        return [
            RuleHit(
                "growth_recompute",
                0.95,
                f"研报内部算术不一致：由 {frm / 1e8:g} 亿到 {to / 1e8:g} 亿反算是 {calc:.1f}%，"
                f"文中写 {written:g}%",
            )
        ]
    return []


def vague_quantifier(claim: Claim) -> list[RuleHit]:
    vague = claim.value.get("vague") or []
    if not vague:
        return []
    return [
        RuleHit(
            "vague_quantifier",
            0.60,
            f"出现「{vague[0]}」这类形容词；形容词没有原始披露可以核对",
        )
    ]


def no_period(claim: Claim) -> list[RuleHit]:
    if claim.kind is not Kind.NUMBER or claim.value.get("period_year"):
        return []
    return [
        RuleHit(
            "no_period",
            0.55,
            "没有报告期；说不清是哪个期间的数，就无法对回原始披露",
        )
    ]


ALL_RULES = (growth_recompute, vague_quantifier, no_period)
