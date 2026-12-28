"""输出层：一份 Markdown，一张可以截图的单文件 HTML 报告卡。

HTML 无外链、无 JS、无 CDN——微信/飞书里直接能预览。
每个数字都带一条可点开的证据链，这是这个工具最重要的传播点。
"""

from __future__ import annotations

import html
from pathlib import Path

from .metrics import fmt_amount
from .schema import AuditReport, ClaimReport, Verdict

_CSS = """
:root{--ink:#0f1115;--sub:#6b7280;--line:#e5e7eb;--red:#dc2626;--amber:#d97706;--green:#059669;--bg:#f6f7f9}
*{box-sizing:border-box}
body{margin:0;padding:36px 16px;background:var(--bg);color:var(--ink);
font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.card{max-width:860px;margin:0 auto;background:#fff;border:1px solid var(--line);border-radius:16px;padding:36px 40px}
.eyebrow{font-size:11px;letter-spacing:.18em;color:var(--sub);text-transform:uppercase}
h1{font-size:22px;margin:6px 0 4px}
.sub{color:var(--sub);font-size:13px;margin-bottom:26px}
.metrics{display:flex;gap:12px;margin-bottom:30px}
.metric{flex:1;border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.metric b{display:block;font-size:30px;line-height:1.1;font-weight:600}
.metric span{font-size:12px;color:var(--sub)}
h2{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--sub);margin:30px 0 12px}
.item{border:1px solid var(--line);border-left-width:4px;border-radius:10px;padding:16px 18px;margin-bottom:14px}
.item.r{border-left-color:var(--red)}.item.a{border-left-color:var(--amber)}.item.g{border-left-color:var(--green)}
.head{display:flex;align-items:center;gap:10px;margin-bottom:8px}
.id{font:12px/1 ui-monospace,monospace;color:var(--sub)}
.tag{padding:2px 10px;border-radius:99px;font-size:12px;font-weight:600}
.tag.r{background:#fef2f2;color:var(--red)}.tag.a{background:#fffbeb;color:var(--amber)}.tag.g{background:#ecfdf5;color:var(--green)}
.score{margin-left:auto;font:13px/1 ui-monospace,monospace;color:var(--sub)}
.quote{font-weight:500;margin:0 0 10px;overflow-wrap:anywhere}
.chain{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}
.chip{font-size:11.5px;background:#f8fafc;border:1px solid var(--line);border-radius:6px;padding:3px 8px}
.chip code{font-size:11px}
.reason{font-size:13px;margin:8px 0;color:#374151}
.probes{font-size:12px;color:var(--sub);margin:8px 0 0}
.probes div{margin-bottom:3px}
.fix{font-size:12.5px;background:#f8fafc;border-radius:6px;padding:8px 10px;margin-top:10px}
a{color:#2563eb}
footer{margin-top:30px;padding-top:16px;border-top:1px dashed var(--line);color:var(--sub);font-size:12px}
.demo{background:#fffbeb;border:1px solid #fde68a;border-radius:8px;padding:10px 12px;font-size:12.5px;margin-bottom:20px}
"""


def _cls(report: ClaimReport) -> str:
    return "r" if report.verdict in (Verdict.CONFLICT, Verdict.LOOKAHEAD, Verdict.UNVERIFIABLE) else (
        "a" if report.verdict is Verdict.FRAGILE else "g"
    )


def _esc(value) -> str:
    return html.escape(str(value), quote=True)


def to_markdown(report: AuditReport) -> str:
    lines = [
        f"# 研报验尸官 · {report.entity}",
        "",
        f"- 来源：`{report.source}`",
        f"- 研报日期 / as-of：`{report.as_of or '未指定'}`",
        f"- 可溯源率：**{report.traceable_pct}%** · 注水指数：**{report.water_index}/100** · 披露晚于截止日：**{report.lookahead_count}**",
        "",
    ]
    if report.top_questions:
        lines += ["## 三个最致命的问题", ""]
        lines += [f"{i}. {q}" for i, q in enumerate(report.top_questions, 1)]
        lines += [""]

    lines += ["## 逐条结论", "", "| # | 研报表述 | 结论 | 风险 | 证据 |", "|---|---|---|---|---|"]
    for c in report.claims:
        text = c.claim.text.replace("|", "\\|")
        finding = c.finding.replace("|", "\\|")
        if len(text) > 46:
            text = text[:46] + "…"
        lines.append(f"| {c.claim.id} | {text} | {c.mark} {c.label} | {c.score} | {finding} |")
    lines += ["", "## 改法", ""]
    for c in report.flagged:
        lines.append(f"- **{c.claim.id}** {c.fix}")
    lines += ["", "---", "本报告只判断「这个数字有没有当时的原始披露背书」，不判断投资价值。", ""]
    return "\n".join(lines)


def _evidence_chips(c: ClaimReport) -> str:
    ev = c.evidence
    chips: list[str] = []
    stated = c.claim.value.get("stated")
    if stated is not None:
        chips.append(f"<span class='chip'>研报：{_esc(fmt_amount(stated, c.claim.value.get('currency', 'USD')))}</span>")
    if ev.disclosed is not None:
        chips.append(f"<span class='chip'>披露：{_esc(fmt_amount(ev.disclosed, ev.currency))}</span>")
    if ev.form:
        chips.append(f"<span class='chip'>{_esc(ev.form)}</span>")
    if ev.prior_url:
        chips.append(f"<a class='chip' href='{_esc(ev.prior_url)}'>基期 {_esc(ev.prior_filed)} · {_esc(fmt_amount(ev.prior_value, ev.currency))}</a>")
    if ev.tag:
        chips.append(f"<span class='chip'><code>{_esc(ev.tag)}</code></span>")
    if ev.period_end:
        period = f"{ev.period_start} → {ev.period_end}" if ev.period_start else ev.period_end
        chips.append(f"<span class='chip'>期间：{_esc(period)}</span>")
    if ev.filed:
        chips.append(f"<span class='chip'>披露日：{_esc(ev.filed)}</span>")
    if ev.accn:
        link = f"<a href='{_esc(ev.url)}' target='_blank' rel='noopener'>{_esc(ev.accn)}</a>" if ev.url else _esc(ev.accn)
        chips.append(f"<span class='chip'>文件：{link}</span>")
    if ev.growth_computed is not None:
        ok = "一致" if ev.growth_ok else "不一致"
        chips.append(
            f"<span class='chip'>增长率：反算 {ev.growth_computed:g}% / 文中 {ev.growth_stated:g}% · {ok}</span>"
        )
    return "<div class='chain'>" + "".join(chips) + "</div>"


def _item(c: ClaimReport) -> str:
    cls = _cls(c)
    probes = "".join(
        f"<div>L{p.layer} · {_esc(p.question)} → 可辩护度 {p.quality:.2f}</div>" for p in c.probes
    )
    return (
        f"<article class='item {cls}'>"
        f"<div class='head'><span class='id'>{_esc(c.claim.id)}</span>"
        f"<span class='tag {cls}'>{c.mark} {_esc(c.label)}</span>"
        f"<span class='score'>风险 {c.score}</span></div>"
        f"<p class='quote'>{_esc(c.claim.text)}</p>"
        f"{_evidence_chips(c)}"
        f"<p class='reason'>{_esc(c.finding)}</p>"
        f"<div class='probes'>{probes}</div>"
        f"<div class='fix'>改法：{_esc(c.fix)}</div>"
        f"</article>"
    )


def to_html(report: AuditReport) -> str:
    banner = (
        "<div class='demo'>SYNTHETIC DEMO — 虚构公司与虚构数字；文件链接仅用于展示格式。</div>"
        if report.demo else ""
    )
    questions = "".join(f"<li>{_esc(q)}</li>" for q in report.top_questions)
    items = "".join(_item(c) for c in report.claims)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>研报验尸官 · {_esc(report.entity)}</title><style>{_CSS}</style></head>
<body><main class="card">
<div class="eyebrow">CLAIMPROOF / EVIDENCE OR DELETE</div>
<h1>研报验尸官</h1>
<div class="sub">{_esc(report.entity)} · 来源 {_esc(report.source)} · as-of {_esc(report.as_of or '未指定')}</div>
{banner}
<div class="metrics">
<div class="metric"><b>{report.traceable_pct}%</b><span>可溯源率（数字断言）</span></div>
<div class="metric"><b>{report.water_index}</b><span>注水指数 / 100</span></div>
<div class="metric"><b>{report.lookahead_count}</b><span>披露晚于截止日</span></div>
</div>
<h2>三个最致命的问题</h2><ol>{questions or "<li>没有被判定为高风险的断言。</li>"}</ol>
<h2>逐条结论与可用证据</h2>
{items}
<footer>证据门控：同一 US-GAAP 标签、同一单位、10-K 或结构化 8-K，流量指标覆盖 330–380 天；每期取最早符合条件的披露；
时间判断仅覆盖所查文件，可能存在更早公告。US-GAAP 标签匹配不等于会计口径完全一致，解读前请阅读原文件。<br>
本报告只判断「这个数字有没有当时的原始披露背书」，不判断投资价值，不构成投资建议。</footer>
</main></body></html>
"""


def write_report(report: AuditReport, path: str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() in (".html", ".htm"):
        target.write_text(to_html(report), encoding="utf-8")
    else:
        target.write_text(to_markdown(report), encoding="utf-8")
    return target
