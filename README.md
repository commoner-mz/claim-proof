# ClaimProof · 研报数字核验

**Could the analyst have cited this number on the report date?**

Check Chinese research notes against dated SEC facts. Run offline, inspect both sides of a growth calculation and export HTML or JSON.

## 苹果年报公布前一天，能引用全年收入吗？

苹果在 [2024-10-31 的 8-K 附件](https://www.sec.gov/Archives/edgar/data/320193/000032019324000120/a8-kex991q4202409282024.htm)中公布全年净销售额 391,035 百万美元，[10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/0000320193-24-000123-index.html) 于次日提交。以下命令使用同一句研报和同一份离线数据。

```bash
python -m claimproof audit examples/apple.md --facts examples/apple.json --as-of 2024-10-30 --out out/before.html
python -m claimproof audit examples/apple.md --facts examples/apple.json --as-of 2024-10-31 --out out/after.html
```

前一天仅找到晚于截止日的记录。公告当日可引用 8-K。样例手工摘录并统一映射为 Revenues，单位由百万美元换为美元。联网模式读取 Company Facts，不自动解析 8-K 正文或附件。日期按日末计算，无法判断盘中可用性。

研报头需提供与数据一致的 cik 和 as_of（或命令行指定日期）。同比必须能找到同标签、截止日内、无冲突的正基数。JSON 和 HTML 保留基期来源。

## 30 秒离线演示

```bash
cd claim-proof

python -m claimproof audit examples/sample-note.md \
  --facts examples/demo-facts.json --out out/report.html
```

打开 `out/report.html`。演示数据是**明确标注的虚构公司和数字**，
文件链接仅用于展示格式。同目录的 `report.json` 保留机器可读证据。

演示跑出 6 条断言，覆盖五种结论：

| # | 研报表述 | 结论 | 证据 |
|---|---|---|---|
| c01 | 2024 财年营业收入 9.6 亿美元，同比增长 20% | 🟢 披露背书 | 8 亿→9.6 亿，反算 20%，accession 可点开 |
| c02 | 净利润 5000 万美元，同比大幅改善 | 🔴 与披露冲突 | 10-K 为 3000 万，差 2000 万 |
| c03 | 经营活动现金流 7000 万美元，同比下降 30% | 🟢 披露背书 | 1 亿→7000 万，反算 -30% |
| c04 | 调整后 EBITDA 1.2 亿美元 | 🔴 无法溯源 | 无对应 US-GAAP 标签，不猜 |
| c05 | 2025 财年营业收入 12 亿美元 | 🔴 披露晚于截止日 | 研报日 2025-03-01，最早披露日 2026-02-15 |
| c06 | 盈利能力显著改善，行业地位持续领先 | 🟡 口径存疑 | 定性表述，三层追问后没有可核对对象 |

结果：`可溯源率 40% · 注水指数 63/100 · 披露晚于截止日 1`。

---

## 真实 SEC 数据

```bash
export SEC_USER_AGENT='Your Name your-email@example.com'
python -m claimproof audit examples/apple.md --ticker AAPL --as-of 2025-03-01 --out out/report.html
```

研报 frontmatter 用极简 YAML（不引入 PyYAML）：

```yaml
---
entity: Apple Inc.
cik: 320193
fiscal_year_end: 2024-09-28
prior_year_end: 2023-09-30
as_of: 2025-03-01
currency: USD
---
```

`--as-of` 可覆盖 frontmatter。日期必须是公司**实际财年结束日**；
并非所有公司都在 12 月 31 日结束财年。请求使用可识别的 User-Agent，
对 429/503 和瞬时连接错误做有限退避。

---

## 三个设计决定

### 1. 证据优先于模型，而且是硬规则

分数构成：`0.75 × 证据风险 + 0.25 × (1 − 追问后剩余可辩护度)`。

但更关键的是裁决顺序：**一旦原始披露证明了这个数字，追问层的表现就不能再给它降级。**
评测时我们让 stub 对"2024 财年总资产 22 亿美元"只给出含糊回答，
旧版逻辑把它判成 🟡；修好后它稳定是 🟢——因为 10-K 里那个数就是 22 亿。

该确定性的时候用概率，是工程判断的缺失，不是先进。

### 2. 日期只约束所查证据

`lookahead` 表示所查候选文件都晚于截止日。更早的公告可能已公开相同数字。保留研报原日期并核查其他来源。

### 3. 映射不了就承认映射不了

中文指标 → US-GAAP tag 是一张**显式表**，最长匹配优先：

```
营业收入 → RevenueFromContractWithCustomerExcludingAssessedTax / Revenues / SalesRevenueNet
净利润   → NetIncomeLoss
经营现金流 → NetCashProvidedByUsedInOperatingActivities
总资产   → Assets
```

表里没有的（调整后 EBITDA、Non-GAAP 口径、自创 KPI）返回 `unverifiable`。
不拿"看起来差不多"的标签糊上去，也不做币种换算——研报写人民币就明确报
"与 SEC USD 事实不一致"，而不是悄悄按某个汇率折过去。

---

## 架构

```
研报 markdown
   │  parse_frontmatter（entity / periods / as_of / currency）
   ▼
extract ── 指标 / 金额 / 期间 / 增长率 ──► Claim
   │
   ├── rules ─── 算术复核（由 A 增至 B 却写同比 40%？）
   │
   ├── evidence ─► US-GAAP 事实库
   │                 ├ 同 tag 同单位、10-K / 8-K、330–380 天
   │                 ├ 每期取最早披露，不用重述覆盖
   │                 └ filed ≤ as_of 门控 ──► lookahead
   │
   └── probe ×3 ── 三层追问（这一层才可选接 LLM）
   │              assess_answer 用规则折算，不让模型自评
   ▼
verdict ── 证据优先 + 追问为辅 ──► 🟢🟡🔴 + 风险分 + 证据链 HTML
```

```
claimproof/
├── schema.py      # Claim / Evidence / ClaimReport / AuditReport
├── extract.py     # 研报 → 可核对断言
├── metrics.py     # 中文指标 → US-GAAP tag，中文数量级 → 数值
├── evidence.py    # PIT 门控与原始披露比对（核心）
├── rules.py       # 确定性算术与文本规则
├── probe.py       # 三层追问 + 可解释折算
├── providers.py   # stub（离线）/ openai（真接）
├── verdict.py     # 终审
├── pipeline.py    # 统一管线，CLI 与评测共用
├── report.py      # Markdown + 单文件 HTML
└── sec.py         # SEC Company Facts 拉取
```

---

## 评测

```bash
python -m unittest discover -s tests -v   # 17 项通过
python eval/run_eval.py                    # 12 条标注样本，离线可复现
OPENAI_API_KEY=... python eval/run_eval.py --provider openai
```

| 方法 | n | accuracy |
|---|---|---|
| 规则 + 证据管线（stub） | 12 | 1.000 |

**这两行数字该怎么读（请务必读完）：**

- **1.000 不是"工具很强"，是"样本太小太干净"。** 12 条是按当前规则能覆盖的模式挑的，
  包括五种结论各若干条。这是过拟合到评测集，我知道，下一版要扩到 100 条并加入真实研报样本。
- **`stub` 不是模型。** 它是让 CI 在没有 API key 的机器上跑通的回归固定装置，
  假设只有一条：有口径/基线的表述三层答得出，只有形容词的第三层会塌。
  它衡量的是管线在已知假设下是否自洽，不是模型能力。
- 本项目结论主要由证据层决定，追问层只占 25% 的风险分；接真模型不会大幅改变结论分布。

把这三条写进 README 而不是藏起来，是因为**这个项目审计的就是"把话说满"**。
它自己不诚实就毫无意义。

---

## 当前边界

- 覆盖结构化年度 10-K 和 8-K 数据。A 股/港股、季度、币种换算都没有。
- 来源定位到 filing index，尚未定位页码或表格单元格。
- 相同 US-GAAP tag 不保证合并范围或会计政策一致；标签匹配 ≠ 口径相同。
- 中文数量级和指标映射是正则 + 显式表，覆盖面是短板：隐性贡献、多步推理、非标 KPI 抽不出来。
- 不做估值、不做预测、不接券商、不下单。**研究用途，不构成投资建议。**

## 路线图

- [ ] 扩展到 100+ 条标注样本，加入"看起来很像但真的可溯源"的难负例
- [ ] A 股：财报按 as_of 返回当时已披露值，兼容退市股与复权口径
- [ ] 定位到表格单元格 / 页码，而不只是 filing index
- [ ] 相邻年度披露差异：区分"数字变了"和"会计政策变了"
- [ ] 把证据层封成只读 MCP / Agent Skill，让 Agent 查数时自带证据链

---

## 立场

这个工具不帮你把研报写得更好看。它只做一件事：
**把每个数字追回到它出现的那一天，然后告诉你补证据、还是删掉这句。**

删掉一句撑不住的数字，不是损失——它本来就会在尽调时变成损失。

---

## 致谢

- `filing-diff`（同工作区项目）— 证据链、as-of 门控与"不静默拼接上下文"的规则来自这里。
- `claim-audit`（同工作区项目）— 三层追问、规则优先于模型、不让模型自评的设计来自这里。
- [TradingAgents](https://github.com/TauricResearch/TradingAgents) — 验证了"事实必须来自校验过的数据管道，LLM 只负责推理"。
- [FinDendro](https://arxiv.org/abs/2611.06808) / OpenPM / PITfall — 让时间泄漏从直觉变成可测量的问题。
- [ai-job-search](https://github.com/MadsLorentzen/ai-job-search) — 把"能力以文件形式分发"做成了生态。

[^1]: Qian et al., *LLMs Don't Know What They Know: Benchmarking Temporal Self-Knowledge for Financial Backtesting*, arXiv:2611.06808, 2026.

## License

MIT
