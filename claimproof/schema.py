"""ClaimProof 的数据模型：一条断言从被抽取到被裁决的全过程。

延续 ClaimAudit 的约定：只用标准库，dataclass 优先，结论可解释、可回归。
新增的部分是 Evidence —— 一条数字断言与原始披露之间的证据链。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Verdict(str, Enum):
    """终审结论。顺序即严重度，从最坏到最好。"""

    CONFLICT = "conflict"          # 数字与原始披露对不上
    LOOKAHEAD = "lookahead"        # 当前证据集仅有截止日之后的记录
    UNVERIFIABLE = "unverifiable"  # 没有可映射的标签，或找不到无歧义的披露
    FRAGILE = "fragile"            # 数字对得上，但口径 / 增长率 / 表述有疑问
    CORROBORATED = "corroborated"  # 有原始披露背书


VERDICT_LABEL = {
    Verdict.CONFLICT: "与披露冲突",
    Verdict.LOOKAHEAD: "披露晚于截止日",
    Verdict.UNVERIFIABLE: "无法溯源",
    Verdict.FRAGILE: "口径存疑",
    Verdict.CORROBORATED: "披露背书",
}

VERDICT_MARK = {
    Verdict.CONFLICT: "🔴",
    Verdict.LOOKAHEAD: "🔴",
    Verdict.UNVERIFIABLE: "🔴",
    Verdict.FRAGILE: "🟡",
    Verdict.CORROBORATED: "🟢",
}


class Kind(str, Enum):
    NUMBER = "number"          # 带金额/百分比的数字断言
    QUALITATIVE = "qualitative"  # 只有形容词、没有数字的定性表述


@dataclass(frozen=True)
class Claim:
    """一条可被追问的研报表述。"""

    id: str
    text: str
    kind: Kind
    value: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RuleHit:
    """确定性规则的命中记录。"""

    rule: str
    severity: float
    message: str


@dataclass
class Evidence:
    """数字断言与原始披露之间的证据链。

    字段刻意保留到 accession / filed / period 这一级：
    报告的每一行都应该能点回原始文件，而不是停在「已核对」三个字。
    """

    status: str  # matched | conflict | lookahead | unavailable
    reason: str = ""
    tag: str = ""
    stated: float | None = None
    disclosed: float | None = None
    currency: str = ""
    accn: str = ""
    filed: str = ""
    period_end: str = ""
    period_start: str = ""
    url: str = ""
    growth_computed: float | None = None
    growth_stated: float | None = None
    form: str = ""
    prior_url: str = ""
    prior_value: float | None = None
    prior_filed: str = ""
    growth_ok: bool | None = None

    @property
    def found(self) -> bool:
        return self.disclosed is not None


@dataclass
class Probe:
    layer: int
    question: str
    answer: str
    quality: float


@dataclass
class ClaimReport:
    claim: Claim
    verdict: Verdict
    score: int
    evidence: Evidence = field(default_factory=lambda: Evidence(status="unavailable"))
    rule_hits: list[RuleHit] = field(default_factory=list)
    probes: list[Probe] = field(default_factory=list)
    finding: str = ""
    fix: str = ""

    @property
    def flagged(self) -> bool:
        return self.verdict is not Verdict.CORROBORATED

    @property
    def label(self) -> str:
        return VERDICT_LABEL[self.verdict]

    @property
    def mark(self) -> str:
        return VERDICT_MARK[self.verdict]

    @property
    def fatal_question(self) -> str:
        return self.probes[-1].question if self.probes else ""


@dataclass
class AuditReport:
    entity: str
    source: str
    as_of: str
    demo: bool
    claims: list[ClaimReport] = field(default_factory=list)

    @property
    def water_index(self) -> int:
        """注水指数 0-100。没有 claim 时返回 0，而不是假装审计过。"""
        if not self.claims:
            return 0
        return round(sum(c.score for c in self.claims) / len(self.claims))

    @property
    def numeric(self) -> list[ClaimReport]:
        return [c for c in self.claims if c.claim.kind is Kind.NUMBER]

    @property
    def traceable_pct(self) -> int:
        """可溯源率：数字断言里拿到原始披露背书的比例。"""
        if not self.numeric:
            return 0
        ok = sum(1 for c in self.numeric if c.verdict is Verdict.CORROBORATED)
        return round(100 * ok / len(self.numeric))

    @property
    def lookahead_count(self) -> int:
        return sum(1 for c in self.claims if c.verdict is Verdict.LOOKAHEAD)

    @property
    def flagged(self) -> list[ClaimReport]:
        return sorted((c for c in self.claims if c.flagged), key=lambda c: c.score, reverse=True)

    @property
    def top_questions(self) -> list[str]:
        return [c.fatal_question for c in self.flagged[:3] if c.fatal_question]
