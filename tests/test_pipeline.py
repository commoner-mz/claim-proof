"""零依赖单元测试：python -m unittest discover -s tests -v"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from claimproof import metrics  # noqa: E402
from claimproof.evidence import verify  # noqa: E402
from claimproof.extract import extract, parse_frontmatter  # noqa: E402
from claimproof.pipeline import audit  # noqa: E402
from claimproof.providers import StubProvider  # noqa: E402
from claimproof.report import to_html  # noqa: E402
from claimproof.schema import Kind, Verdict  # noqa: E402

FACTS = json.loads((ROOT / "examples" / "demo-facts.json").read_text(encoding="utf-8"))
NOTE = (ROOT / "examples" / "sample-note.md").read_text(encoding="utf-8")


class ParsingTest(unittest.TestCase):
    def test_frontmatter(self):
        meta, body = parse_frontmatter(NOTE)
        self.assertEqual(meta["as_of"], "2025-03-01")
        self.assertEqual(meta["fiscal_year_end"], "2024-12-31")
        self.assertIn("营业收入", body)

    def test_amounts_chinese_scale(self):
        got = metrics.parse_amounts("营业收入 9.6 亿美元，净亏损 3000 万元")
        self.assertEqual(got[0][0], 960_000_000)
        self.assertEqual(got[0][1], "USD")
        self.assertEqual(got[1][0], 30_000_000)
        self.assertEqual(got[1][1], "CNY")

    def test_amounts_skip_percent_and_year(self):
        got = metrics.parse_amounts("2024 财年同比增长 20%")
        self.assertEqual(got, [])

    def test_longest_metric_match(self):
        label, tags = metrics.resolve_metric("公司营业收入增长")
        self.assertEqual(label, "营业收入")
        self.assertIn("RevenueFromContractWithCustomerExcludingAssessedTax", tags)

    def test_unmapped_metric_returns_none(self):
        self.assertIsNone(metrics.resolve_metric("调整后 EBITDA 大幅增长"))

    def test_extract_produces_six_claims(self):
        meta, body = parse_frontmatter(NOTE)
        claims = extract(body, meta)
        self.assertEqual(len(claims), 6)
        self.assertEqual(sum(1 for c in claims if c.kind is Kind.NUMBER), 5)
        self.assertEqual(claims[0].value["growth_pct"], 20.0)
        self.assertEqual(claims[2].value["growth_dir"], -1)


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.meta, body = parse_frontmatter(NOTE)
        self.claims = extract(body, self.meta)

    def test_corroborated_with_growth_recompute(self):
        ev = verify(self.claims[0], FACTS, self.meta)
        self.assertEqual(ev.status, "matched")
        self.assertEqual(ev.disclosed, 960_000_000)
        self.assertTrue(ev.growth_ok)
        self.assertIn("0000000001-25-000001", ev.accn)
        self.assertTrue(ev.url.endswith("-index.html"))

    def test_conflict_when_number_wrong(self):
        ev = verify(self.claims[1], FACTS, self.meta)
        self.assertEqual(ev.status, "conflict")
        self.assertEqual(ev.disclosed, 30_000_000)

    def test_decrease_growth_direction(self):
        ev = verify(self.claims[2], FACTS, self.meta)
        self.assertEqual(ev.growth_stated, -30.0)
        self.assertTrue(ev.growth_ok)

    def test_unverifiable_when_no_tag(self):
        ev = verify(self.claims[3], FACTS, self.meta)
        self.assertEqual(ev.status, "unavailable")

    def test_lookahead_when_filed_after_as_of(self):
        ev = verify(self.claims[4], FACTS, self.meta)
        self.assertEqual(ev.status, "lookahead")
        self.assertIn("2026-02-15", ev.reason)

    def test_as_of_override_turns_corroborated_into_lookahead(self):
        ev = verify(self.claims[0], FACTS, self.meta, as_of="2024-06-01")
        self.assertEqual(ev.status, "lookahead")

    def test_zero_baseline_does_not_emit_growth(self):
        meta, _ = parse_frontmatter(NOTE)
        ev = verify(self.claims[1], FACTS, meta)
        self.assertIsNone(ev.growth_computed)


class PipelineTest(unittest.TestCase):
    def test_demo_covers_all_verdicts(self):
        report = audit(NOTE, FACTS)
        verdicts = {c.verdict for c in report.claims}
        self.assertEqual(
            verdicts,
            {
                Verdict.CORROBORATED,
                Verdict.CONFLICT,
                Verdict.UNVERIFIABLE,
                Verdict.LOOKAHEAD,
                Verdict.FRAGILE,
            },
        )
        self.assertEqual(report.traceable_pct, 40)
        self.assertEqual(report.lookahead_count, 1)
        self.assertEqual(report.water_index, 63)

    def test_no_claims_means_zero_not_fake_score(self):
        report = audit("公司发布了公告。", FACTS)
        self.assertEqual(len(report.claims), 0)
        self.assertEqual(report.water_index, 0)
        self.assertEqual(report.traceable_pct, 0)

    def test_stub_is_deterministic(self):
        a = audit(NOTE, FACTS)
        b = audit(NOTE, FACTS)
        self.assertEqual([c.score for c in a.claims], [c.score for c in b.claims])

    def test_html_is_single_file_and_escaped(self):
        report = audit(NOTE, FACTS)
        html = to_html(report)
        self.assertIn("<style>", html)
        self.assertNotIn("<script", html)
        self.assertIn("https://www.sec.gov/Archives", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
