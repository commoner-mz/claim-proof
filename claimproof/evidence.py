"""证据层：把研报里的数字，对回当时已经披露的原始 XBRL 事实。

这是本项目与 ClaimAudit 的根本差别：ClaimAudit 问「这句话能不能自证」，
这里问「这句话在它声称的那个日期，有没有原始文件能证明」。

沿用 FilingDiff 的四条硬规则：
  1. 同一个 US-GAAP tag、同一个单位才可比；
  2. 流量指标限 10-K、330–380 天年度期间；
  3. 每期取最早符合条件的披露，不用后来的重述静默覆盖；
  4. 同一文件出现冲突取值就标记不可比较。

新增的一条是 as-of 门控：研报日期之后才披露的事实不算证据，
而是单独判为「时间悖论」——这不是数字写错，是整个结论不可能在那个日期得出。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from .schema import Claim, Evidence, Kind

_VALUE_TOLERANCE = 0.005  # 研报里的四舍五入：0.5% 以内视为同一个数
_GROWTH_TOLERANCE = 1.5   # 百分点


def _year_end(meta: dict[str, str], year: int) -> str | None:
    for key in ("fiscal_year_end", "prior_year_end"):
        value = meta.get(key, "")
        if len(value) >= 4 and value[:4].isdigit() and int(value[:4]) == year:
            return value
    return None


def _candidates(
    facts: dict[str, Any], tag: str, year: int, exact_end: str | None, currency: str
) -> list[dict[str, Any]]:
    try:
        values = facts["facts"]["us-gaap"][tag]["units"][currency]
    except (KeyError, TypeError):
        return []

    out: list[dict[str, Any]] = []
    for item in values:
        if item.get("form") != "10-K" or not item.get("filed") or not item.get("accn"):
            continue
        end = item.get("end", "")
        if exact_end:
            if end != exact_end:
                continue
        elif not end.startswith(str(year)):
            continue
        if item["filed"] < end:  # 披露早于报告期末：数据本身不自洽
            continue
        start = item.get("start")
        if start:
            days = (date.fromisoformat(end) - date.fromisoformat(start)).days
            if not 330 <= days <= 380:
                continue
        out.append(item)
    return sorted(out, key=lambda x: (x["filed"], x["accn"]))


def _fact_url(cik: Any, accn: str) -> str:
    return (
        f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
        f"{accn.replace('-', '')}/{accn}-index.html"
    )


def _pack(fact: dict[str, Any], cik: Any, currency: str, status: str = "matched") -> Evidence:
    return Evidence(
        status=status,
        tag="",  # 由 verify 填入，避免同一条事实被误标成别的标签
        disclosed=fact["val"],
        currency=currency,
        accn=fact["accn"],
        filed=fact["filed"],
        period_end=fact["end"],
        period_start=fact.get("start", ""),
        url=_fact_url(cik, fact["accn"]),
    )


def _stated_value(claim: Claim) -> float | None:
    stated = claim.value.get("stated")
    if stated is None:
        return None
    text = claim.text
    # 「净亏损 2000 万美元」在研报里写成正数，但事实是负数。
    if any(w in text for w in ("亏损", "净亏", "转亏")):
        return -abs(stated)
    return stated


def verify(
    claim: Claim,
    facts: dict[str, Any],
    meta: dict[str, str],
    as_of: str | None = None,
) -> Evidence:
    """为一条数字断言建立证据链。全程确定性，不调用任何模型。"""
    if claim.kind is not Kind.NUMBER:
        return Evidence(status="unavailable", reason="定性表述没有可核对的数字")

    tags: tuple[str, ...] = claim.value.get("tags") or ()
    if not tags:
        return Evidence(
            status="unavailable",
            reason="这个指标没有对应的 US-GAAP 标签；不拿相近标签糊上去",
            stated=claim.value.get("stated"),
            currency=claim.value.get("currency", ""),
        )

    currency = claim.value.get("currency", "USD")
    if currency != "USD":
        return Evidence(
            status="unavailable",
            reason=f"研报币种 {currency} 与 SEC USD 事实不一致；本工具不做汇率换算",
            stated=claim.value.get("stated"),
            currency=currency,
        )

    year = claim.value.get("period_year")
    if not isinstance(year, int):
        return Evidence(
            status="unavailable",
            reason="无法确定报告期（annual period）；请在 frontmatter 里写 fiscal_year_end",
            stated=claim.value.get("stated"),
            currency=currency,
        )

    as_of = as_of or meta.get("as_of") or None
    cik = facts.get("cik", 0)
    stated = _stated_value(claim)

    for tag in tags:
        exact_end = _year_end(meta, year)
        pool = _candidates(facts, tag, year, exact_end, currency)
        if not pool:
            continue

        # 时间悖论：候选事实存在，但全部在研报日期之后才披露。
        gated = [x for x in pool if not as_of or x["filed"] <= as_of]
        if not gated:
            earliest = min(x["filed"] for x in pool)
            return Evidence(
                status="lookahead",
                reason=(
                    f"研报日期 {as_of} 早于最早披露日 {earliest}；"
                    f"这个数字在研报发出时还不存在，属于时间悖论"
                ),
                tag=tag,
                stated=stated,
                currency=currency,
                period_end=exact_end or str(year),
                filed=earliest,
                url=_fact_url(cik, pool[0]["accn"]),
            )

        first = gated[0]
        same = [x for x in gated if x["accn"] == first["accn"]]
        if len({(x.get("start"), x["val"]) for x in same}) != 1:
            continue  # 同一文件里取值冲突：换下一个候选标签

        ev = _pack(first, cik, currency)
        ev.tag = tag
        ev.stated = stated

        if stated is not None:
            tol = max(abs(first["val"]) * _VALUE_TOLERANCE, 1.0)
            if abs(stated - first["val"]) > tol:
                ev.status = "conflict"
                ev.reason = (
                    f"研报写 {stated / 1e8:.4g} 亿，原始披露为 {first['val'] / 1e8:.4g} 亿，"
                    f"差 {abs(stated - first['val']) / 1e8:.4g} 亿"
                )
                return ev

        growth_pct = claim.value.get("growth_pct")
        direction = claim.value.get("growth_dir", 0)
        if growth_pct is not None and direction:
            prior_year = year - 1
            prior_end = _year_end(meta, prior_year)
            prior_pool = _candidates(facts, tag, prior_year, prior_end, currency)
            prior_ok = [x for x in prior_pool if not as_of or x["filed"] <= as_of]
            if prior_ok and prior_ok[0]["val"] != 0:
                prior = prior_ok[0]["val"]
                computed = (first["val"] - prior) / abs(prior) * 100
                written = growth_pct * direction
                ev.growth_computed = round(computed, 2)
                ev.growth_stated = written
                ev.growth_ok = abs(computed - written) <= _GROWTH_TOLERANCE
                if not ev.growth_ok and ev.status == "matched":
                    ev.reason = (
                        f"金额对得上，但增长率对不上：按披露值反算是 {computed:.1f}%，"
                        f"研报写 {written:g}%"
                    )
        return ev

    return Evidence(
        status="unavailable",
        reason="在 US-GAAP 事实库里找不到期间、表单和口径都匹配的无歧义披露",
        stated=stated,
        currency=currency,
    )
