"""追问层：把无法被证据直接裁定的表述，再挤三层。

设计决定沿用 ClaimAudit：quality 不是模型自己报的分，而是 assess_answer()
用可解释规则折算出来的。模型的分数不可复现、不可回归。

在 ClaimProof 里这一层是**次要信号**：能用原始披露裁定的数字，
结论由证据层给；追问层只负责定性表述和「数字对得上但说法很滑」的情况。
"""

from __future__ import annotations

import re

from .schema import Claim, Probe

_EVIDENCE = (
    "口径", "基线", "披露", "报表", "附注", "页码", "表名", "行名", "审计",
    "原始", "文件", "accession", "报表日", "报告期", "同比", "样本", "来源",
)
_VAGUE = ("大概", "差不多", "主要是", "整体来看", "记不清", "好像", "应该", "印象中", "基本上", "大约")

TEMPLATES = (
    "研报里的「{short}」，这个数字的口径是什么？合并报表还是母公司？",
    "分子分母分别取自哪张表、哪一行？对应哪一份原始披露？",
    "如果我现在把这份研报发给审计师，他会怎么评价这句话？",
)


def assess_answer(answer: str) -> float:
    """把一段回答折算成 0–1 的可辩护度；可解释、可测试、可回归。"""
    if not answer:
        return 0.0
    text = answer.strip()
    hits = sum(1 for w in _EVIDENCE if w in text)
    vague = sum(1 for w in _VAGUE if w in text)
    numbers = len(re.findall(r"\d+(?:\.\d+)?", text))
    score = 0.30
    score += 0.12 * min(hits, 4)
    score += 0.08 * min(numbers, 4)
    score -= 0.20 * min(vague, 3)
    score += min(len(text), 120) / 120 * 0.12
    return round(max(0.0, min(1.0, score)), 3)


def _short(text: str, limit: int = 18) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + "…"


def run_probes(claim: Claim, provider, layers: int = 3) -> list[Probe]:
    probes: list[Probe] = []
    for layer in range(1, layers + 1):
        question = TEMPLATES[min(layer - 1, len(TEMPLATES) - 1)].format(short=_short(claim.text))
        answer = provider.probe(claim, layer, question)
        probes.append(
            Probe(layer=layer, question=question, answer=answer, quality=assess_answer(answer))
        )
    return probes
