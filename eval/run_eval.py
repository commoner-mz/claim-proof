"""离线可复现评测：python eval/run_eval.py

用 stub provider 和本地虚构事实，所以不需要 API key、不需要网络。

怎么读这些数字（请务必读完）：
  - 12 条样本太小，且是按当前规则能覆盖的模式挑的。饱和不代表泛化。
  - stub 不是模型，是回归固定装置。它衡量的是管线在已知假设下是否自洽。
  - 真实能力要接 --provider openai；但追问层权重只有 0.25，
    本项目的结论主要由证据层（算术 + 原始披露）决定。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from claimproof.pipeline import audit  # noqa: E402

SAMPLE_NOTE = ROOT / "examples" / "sample-note.md"
DEMO_FACTS = ROOT / "examples" / "demo-facts.json"
DATASET = ROOT / "eval" / "dataset.jsonl"


def main() -> int:
    parser = argparse.ArgumentParser(description="ClaimProof 离线评测")
    parser.add_argument("--provider", default="stub", choices=["stub", "openai"])
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    header = (SAMPLE_NOTE.read_text(encoding="utf-8").split("---")[1]).strip()
    meta = dict(line.split(":", 1) for line in header.splitlines() if ":" in line)
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    facts = json.loads(DEMO_FACTS.read_text(encoding="utf-8"))

    rows = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
    correct = 0
    per_class: dict[str, list[int]] = {}
    for row in rows:
        note = "---\n" + "\n".join(f"{k}: {v}" for k, v in meta.items()) + "\n---\n" + row["text"]
        report = audit(note, facts, provider_name=args.provider)
        if not report.claims:
            got = "no-claim"
        else:
            got = report.claims[0].verdict.value
        expected = row["expected"]
        hit = int(got == expected)
        correct += hit
        bucket = per_class.setdefault(expected, [0, 0])
        bucket[0] += hit
        bucket[1] += 1
        if args.verbose or not hit:
            print(f"{'OK ' if hit else 'BAD'} {row['id']} expect={expected:<13} got={got}")

    acc = correct / len(rows) if rows else 0.0
    print(f"\nprovider={args.provider}  n={len(rows)}  accuracy={acc:.3f}")
    for label, (ok, total) in sorted(per_class.items()):
        print(f"  {label:<14} {ok}/{total}")
    print("\n注：n=12 且按规则挑样，统计意义有限；stub 不是模型。详见 README「评测」一节。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
