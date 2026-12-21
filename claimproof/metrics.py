"""指标与金额：把研报里的中文说法，还原成可核对的 US-GAAP 标签和数值。

这里刻意只做「有确定答案」的部分：
  - 中文指标 → US-GAAP tag 的映射是显式表，不给模型自由发挥；
  - 中文数量级（亿/万/百万）是算术，不用模型猜；
  - 映射表里没有的指标（如「调整后 EBITDA」）直接返回 None，
    宁可报「无法溯源」，也不拿一个相近的标签糊上去。
"""

from __future__ import annotations

import re

# 一个中文说法可能对应多个 US-GAAP 标签（不同公司用不同标签）。
# 顺序即优先级：FilingDiff 的做法是逐标签尝试，取第一个能找到无歧义事实的。
ALIASES: dict[str, tuple[str, ...]] = {
    "营业收入": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "营业总收入": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    "收入": ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"),
    "销售额": ("SalesRevenueNet", "Revenues"),
    "净利润": ("NetIncomeLoss",),
    "归母净利润": ("NetIncomeLoss",),
    "净亏损": ("NetIncomeLoss",),
    "经营现金流": ("NetCashProvidedByUsedInOperatingActivities",),
    "经营活动现金流": ("NetCashProvidedByUsedInOperatingActivities",),
    "经营现金流量净额": ("NetCashProvidedByUsedInOperatingActivities",),
    "总资产": ("Assets",),
    "资产总额": ("Assets",),
    "总负债": ("Liabilities",),
    "负债总额": ("Liabilities",),
    "股东权益": ("StockholdersEquity",),
    "研发费用": ("ResearchAndDevelopmentExpense",),
}

_METRIC_KEYS = sorted(ALIASES, key=len, reverse=True)

# 「9.6 亿美元」「3000 万美元」「1.2 亿」「8 亿元」
_AMOUNT_RE = re.compile(
    r"(?P<num>\d+(?:\.\d+)?)\s*"
    r"(?P<scale>万亿|百万|亿|万|千)?\s*"
    r"(?P<cur>亿美元|亿元|万美元|万元|百万美元|美元|人民币|元|USD|CNY|RMB)?"
)

_SCALE = {"万亿": 1e12, "亿": 1e8, "百万": 1e6, "万": 1e4, "千": 1e3, "": 1.0}
_CURRENCY = {
    "亿美元": "USD", "万美元": "USD", "百万美元": "USD", "美元": "USD", "USD": "USD",
    "亿元": "CNY", "万元": "CNY", "元": "CNY", "人民币": "CNY", "CNY": "CNY", "RMB": "CNY",
}

# 无形资产/商誉等容易和金额混在一起的年份、百分比，抽金额时要跳过。
_YEAR_TOKEN = re.compile(r"^20\d{2}$")


def resolve_metric(text: str) -> tuple[str, tuple[str, ...]] | None:
    """返回 (中文指标, 候选 tag 元组)。最长匹配优先：先认「营业收入」再认「收入」。"""
    for key in _METRIC_KEYS:
        if key in text:
            return key, ALIASES[key]
    return None


def parse_amounts(text: str, default_currency: str = "USD") -> list[tuple[float, str, int, int]]:
    """抽取文本里的金额，返回 (数值, 币种, 起点, 终点)。

    跳过百分比（那是增长率，不是金额）和四位年份（那是期间，不是金额）。
    """
    out: list[tuple[float, str, int, int]] = []
    for m in _AMOUNT_RE.finditer(text):
        start, end = m.span()
        # 百分比：「20%」会被抽成 20，紧跟的 % 说明它不是金额。
        if end < len(text) and text[end] in "%％":
            continue
        # 年份：「2024 财年」会被抽成 2024，后面几字符内的「年」说明它是期间。
        if _YEAR_TOKEN.match(m.group("num")) and "年" in text[end:end + 3]:
            continue
        num = float(m.group("num"))
        value = num * _SCALE[m.group("scale") or ""]
        currency = _CURRENCY.get(m.group("cur") or "", default_currency)
        out.append((value, currency, start, end))
    return out


def fmt_amount(value: float, currency: str) -> str:
    """按中文习惯显示金额。"""
    sign = "-" if value < 0 else ""
    v = abs(value)
    unit = "美元" if currency == "USD" else "元"
    if v >= 1e8:
        return f"{sign}{v / 1e8:g} 亿{unit}"
    if v >= 1e4:
        return f"{sign}{v / 1e4:g} 万{unit}"
    return f"{sign}{v:g} {unit}"
