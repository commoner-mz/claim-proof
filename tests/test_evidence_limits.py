import json
from pathlib import Path
import unittest

from claimproof.pipeline import audit

ROOT = Path(__file__).resolve().parents[1] / "examples"


class Limits(unittest.TestCase):
    def setUp(self):
        self.note = (ROOT / "sample-note.md").read_text(encoding="utf8")
        self.data = json.loads((ROOT / "demo-facts.json").read_text())
        self.rows = self.data["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"]

    def test_wrong_issuer(self):
        self.data["cik"] = 999
        self.assertEqual(audit(self.note, self.data).traceable_pct, 0)

    def test_missing_base(self):
        self.rows.pop(0)
        result = audit(self.note.replace("20%", "999%"), self.data)
        self.assertEqual(result.claims[0].verdict.value, "unverifiable")

    def test_conflicting_base(self):
        self.rows.append(dict(self.rows[0], val=42))
        self.assertEqual(audit(self.note, self.data).claims[0].verdict.value, "unverifiable")

    def test_invalid_base(self):
        for v in (0, -1):
            self.rows[0]["val"] = v
            self.assertEqual(audit(self.note, self.data).claims[0].verdict.value, "unverifiable")

    def test_apple_release(self):
        note = (ROOT / "apple.md").read_text(encoding="utf8")
        data = json.loads((ROOT / "apple.json").read_text())
        self.assertEqual(audit(note, data, "2024-10-30").lookahead_count, 1)
        self.assertEqual(audit(note, data).traceable_pct, 100)
        self.assertEqual(audit(note, data).claims[0].evidence.form, "8-K")
