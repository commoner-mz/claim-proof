"""模型接入层：stub 是回归固定装置，openai 是真接。

stub 不是模型，它带一条明确假设：
  句子里有口径/基线/披露/具体数字 → 三层都答得出；
  只有形容词或只有幅度 → 第三层会塌。

这条假设写在代码和 README 里。真实能力要接 --provider openai 才出现。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from typing import Protocol

from .schema import Claim, Kind

_BASELINE_WORDS = ("从", "由", "相比", "对比", "基线", "同比", "环比", "较", "口径", "披露", "报表")
_VAGUE_WORDS = ("显著", "大幅", "明显", "强劲", "稳健", "领先", "良好", "可观")

_ANSWERS: dict[str, tuple[str, ...]] = {
    "solid": (
        "口径是合并报表，取自 10-K 附注，报告期和披露日都能对上。",
        "分子是营业收入 9.6 亿美元，分母是上年的 8 亿美元，都来自原始披露文件。",
        "附件里有 accession 号和披露日期，审计师可以逐项核对原始文件。",
    ),
    "mixed": (
        "大概是这个量级，具体口径我没有细看。",
        "数字来自二手摘要，我没回去查原始披露，基线和报告期也不确定。",
        "这个得回去核对一下，印象中是这样，但拿不出出处。",
    ),
    "vague": (
        "整体来看表现很好，主要是行业回暖带动。",
        "具体数字记不清了，报告里是这么写的。",
        "拿不出原始文件，我也没法说明这个数从哪来。",
    ),
}


class Provider(Protocol):
    name: str

    def probe(self, claim: Claim, layer: int, question: str) -> str: ...


def _tone(claim: Claim) -> str:
    text = claim.text
    if claim.kind is Kind.QUALITATIVE:
        return "vague"
    numbers = len(re.findall(r"\d+(?:\.\d+)?", text))
    has_baseline = any(w in text for w in _BASELINE_WORDS)
    if has_baseline and numbers >= 2:
        return "solid"
    if any(w in text for w in _VAGUE_WORDS):
        return "vague"
    return "mixed"


class StubProvider:
    """确定性假模型：同一输入永远同一输出，方便回归。"""

    name = "stub"

    def probe(self, claim: Claim, layer: int, question: str) -> str:
        tone = _tone(claim)
        digest = hashlib.md5(f"{claim.id}:{claim.text}".encode("utf-8")).hexdigest()
        if tone == "vague" and int(digest[:2], 16) % 11 == 0:
            tone = "mixed"  # 留一点噪声，避免百分百贴合假设把自己骗过去
        return _ANSWERS[tone][min(layer - 1, len(_ANSWERS[tone]) - 1)]


class OpenAIProvider:
    """真接：一次调用回答一层追问。需要 OPENAI_API_KEY。"""

    name = "openai"

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise RuntimeError(
                "没有 OPENAI_API_KEY。先用 --provider stub 跑通全部流程，"
                "再设置 OPENAI_API_KEY 换成真模型。"
            )
        self.model = model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        self.base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")

    def probe(self, claim: Claim, layer: int, question: str) -> str:
        system = (
            "你在扮演一份研报的作者，正被一位审计师追问。"
            "只回答被问到的那一句，用第一人称，不超过 80 字。"
            "不要道歉，不要解释为什么，不要编造精确到离谱的数字。"
        )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"我写过这句话：{claim.text}\n\n审计师追问：{question}"},
            ],
            "temperature": 0.2,
        }
        req = urllib.request.Request(
            f"{self.base}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"模型接口返回 {exc.code}：{exc.read()[:200]!r}") from exc
        return data["choices"][0]["message"]["content"].strip()


def make_provider(name: str) -> Provider:
    if name == "stub":
        return StubProvider()
    if name == "openai":
        return OpenAIProvider()
    raise ValueError(f"未知 provider：{name}")
