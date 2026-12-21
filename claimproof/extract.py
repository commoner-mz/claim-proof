"""抽取层：把一份研报切成可追问、可核对的断言。

和 ClaimAudit 一样，抽取用正则而不是 LLM：抽取要的是稳定和可复现。
多出来的部分是把每个数字断言拆成四个字段——指标、金额、期间、增长率——
这四个字段是后面「对原始披露」的输入。抽不出来就留空，不猜。
"""

from __future__ import annotations

import re

from .metrics import parse_amounts, resolve_metric
from .schema import Claim, Kind

_SENT_SPLIT = re.compile(r"[。；;\n]+")
_PCT_RE = re.compile(r"(?P<pct>\d+(?:\.\d+)?)\s*%")
_YEAR_RE = re.compile(r"(?:FY\s*)?(?P<year>20\d{2})\s*(?:财年|年度|年)")
_DECREASE = ("下降", "减少", "降低", "下滑", "回落", "缩减", "亏损扩大")
_GROWTH = ("增长", "上升", "提升", "增加", "扩大", "增长至", "增至")
_VAGUE = (
    "显著", "大幅", "明显", "强劲", "稳健", "优秀", "优异", "卓越", "领先",
    "良好", "可观", "持续改善", "全面改善", "大幅改善", "高速增长",
)

# 由 X 增长至 Y / 从 X 提升到 Y 这种句子，X 是研报自己给的基线。
_BASELINE_RE = re.compile(
    r"(?:由|从)\s*(?P<frm>\d+(?:\.\d+)?)\s*(?P<scale>万亿|百万|亿|万|千)?\s*"
    r"(?P<unit>美元|元)?\s*(?:增长|上升|提升|增加|下降|减少|降低|增|降)\s*(?:至|到)\s*"
    r"(?P<to>\d+(?:\.\d+)?)"
)
_SCALE = {"万亿": 1e12, "亿": 1e8, "百万": 1e6, "万": 1e4, "千": 1e3, "": 1.0, None: 1.0}


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """解析极简 YAML 头。只认 `key: value`，不引入 PyYAML 依赖。"""
    text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    meta: dict[str, str] = {}
    i = 1
    while i < len(lines) and lines[i].strip() != "---":
        line = lines[i].strip()
        if ":" in line and not line.startswith("#"):
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
        i += 1
    return meta, "\n".join(lines[i + 1:])


def _growth(sent: str) -> tuple[float | None, int]:
    """返回 (百分比, 方向)。方向 +1 增长 / -1 下降；没写百分比就返回 (None, 0)。"""
    for m in _PCT_RE.finditer(sent):
        window = sent[max(0, m.start() - 14):m.start()]
        verb = None
        for token in _DECREASE + _GROWTH:
            if token in window:
                verb = token
                break
        if verb is None:
            continue
        return float(m.group("pct")), (-1 if verb in _DECREASE else 1)
    return None, 0


def _period_year(sent: str, meta: dict[str, str]) -> int | None:
    m = _YEAR_RE.search(sent)
    if m:
        return int(m.group("year"))
    end = meta.get("fiscal_year_end", "")
    return int(end[:4]) if len(end) >= 4 and end[:4].isdigit() else None


def extract(text: str, meta: dict[str, str] | None = None) -> list[Claim]:
    """抽取数字断言与定性断言。数字断言带完整核对字段，定性断言交给追问层。"""
    meta = meta or {}
    default_currency = meta.get("currency", "USD")
    claims: list[Claim] = []

    def add(kind: Kind, sent: str, **value) -> None:
        claims.append(Claim(id=f"c{len(claims) + 1:02d}", text=sent, kind=kind, value=value))

    for raw in _SENT_SPLIT.split(text):
        sent = raw.strip(" \t-*•·#")
        if len(sent) < 8:
            continue
        # 标题行不是断言。
        if sent.startswith("#"):
            continue

        found = resolve_metric(sent)
        if found:
            label, tags = found
            amounts = parse_amounts(sent, default_currency)
            pct, direction = _growth(sent)
            stated = amounts[-1][0] if amounts else None
            currency = amounts[-1][1] if amounts else default_currency

            # 「由 8 亿增长至 9.6 亿」——把研报自己给的基线也记下来。
            stated_prior = None
            bm = _BASELINE_RE.search(sent)
            if bm:
                stated_prior = float(bm.group("frm")) * _SCALE[bm.group("scale")]

            add(
                Kind.NUMBER,
                sent,
                label=label,
                tags=tags,
                stated=stated,
                currency=currency,
                period_year=_period_year(sent, meta),
                growth_pct=pct,
                growth_dir=direction,
                stated_prior=stated_prior,
                vague=[w for w in _VAGUE if w in sent],
            )
            continue

        # 没有可映射指标但出现了数字：仍然值得追问（例如「调整后 EBITDA 1.2 亿美元」）。
        amounts = parse_amounts(sent, default_currency)
        if amounts and re.search(r"亿|万|%|美元|元", sent):
            pct, direction = _growth(sent)
            add(
                Kind.NUMBER,
                sent,
                label=None,
                tags=(),
                stated=amounts[-1][0],
                currency=amounts[-1][1],
                period_year=_period_year(sent, meta),
                growth_pct=pct,
                growth_dir=direction,
                stated_prior=None,
                vague=[w for w in _VAGUE if w in sent],
            )
            continue

        vague = [w for w in _VAGUE if w in sent]
        if vague:
            add(Kind.QUALITATIVE, sent, vague=vague)
    return claims
