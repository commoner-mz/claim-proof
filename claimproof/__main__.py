"""命令行入口。

  python -m claimproof audit examples/sample-note.md --facts examples/demo-facts.json --out out/report.html
  python -m claimproof audit note.md --ticker AAPL --as-of 2025-03-01 --out out/report.html
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .pipeline import audit
from .report import write_report
from .sec import company_facts


def main(argv: list[str] | None = None) -> int:
    # Windows 控制台默认 GBK，打印 🔴 会直接崩。先把自己修好再干活。
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(prog="claimproof", description="研报验尸官：逐条核对数字与原始披露")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ap = sub.add_parser("audit", help="审计一份研报 / 财报摘录")
    ap.add_argument("path")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--facts", type=Path, help="本地 SEC Company Facts JSON")
    src.add_argument("--ticker", help="股票代码或数字 CIK（需 SEC_USER_AGENT）")
    ap.add_argument("--as-of", default=None, help="覆盖 frontmatter 的研报日期；只见该日前已披露的事实")
    ap.add_argument("--provider", default="stub", choices=["stub", "openai"])
    ap.add_argument("--layers", type=int, default=3)
    ap.add_argument("--out", type=Path, default=Path("out/report.html"))

    args = parser.parse_args(argv)
    path = Path(args.path)
    if not path.exists():
        print(f"找不到文件：{path}", file=sys.stderr)
        return 2

    try:
        facts = (
            json.loads(args.facts.read_text(encoding="utf-8"))
            if args.facts
            else company_facts(args.ticker, os.environ.get("SEC_USER_AGENT"))
        )
        report = audit(
            path.read_text(encoding="utf-8"),
            facts,
            as_of=args.as_of,
            provider_name=args.provider,
            layers=args.layers,
            source=str(path),
        )
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        parser.exit(1, f"claimproof: {exc}\n")

    print(
        f"可溯源率 {report.traceable_pct}% · 注水指数 {report.water_index}/100 · "
        f"披露晚于截止日 {report.lookahead_count} · {len(report.claims)} 条断言"
    )
    for c in report.flagged[:5]:
        print(f"  {c.mark} {c.claim.id} [{c.score:>3}] {c.claim.text[:42]}")
        print(f"      {c.finding[:70]}")

    out = write_report(report, str(args.out))
    out.with_suffix(".json").write_text(
        json.dumps(
            {
                "entity": report.entity,
                "source": report.source,
                "as_of": report.as_of,
                "traceable_pct": report.traceable_pct,
                "water_index": report.water_index,
                "lookahead_count": report.lookahead_count,
                "claims": [
                    {
                        "id": c.claim.id,
                        "text": c.claim.text,
                        "verdict": c.verdict.value,
                        "score": c.score,
                        "evidence": vars(c.evidence),
                        "finding": c.finding,
                        "fix": c.fix,
                    }
                    for c in report.claims
                ],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"报告已写入 {out} 与 {out.with_suffix('.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
