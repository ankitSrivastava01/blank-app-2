import unittest

from penny_company import comparable_prior, growth, normalize_events, statement_rows


class PennyCompanyTests(unittest.TestCase):
    def test_growth_distinguishes_turnaround_and_rejects_nonpositive_cagr_endpoints(self):
        self.assertEqual(growth(5, -2), "Turnaround")
        self.assertEqual(growth(5, -2, 3), "Turnaround")
        self.assertIsNone(growth(8, 0, 3))
        self.assertIsNone(growth(-5, 10, 5))
        self.assertAlmostEqual(growth(1331, 1000, 3), 10)

    def test_periods_use_matching_currency_basis_and_latest_restatement(self):
        base = {"currency": "INR", "basis": "Consolidated", "source": "Exchange filing"}
        rows = statement_rows([
            base | {"period_end": "2025-03-31", "updated_at": "2025-04-15", "revenue": 100, "operating_profit": 20},
            base | {"period_end": "2025-03-31", "updated_at": "2025-05-15", "revenue": 200, "operating_profit": 20},
            base | {"period_end": "2024-03-31", "basis": "Standalone", "revenue": 800},
            base | {"period_end": "2024-03-31", "currency": "USD", "revenue": 900},
            base | {"period_end": "2024-03-30", "revenue": 150},
            base | {"period_end": "2024-06-30", "revenue": 100},
        ])
        self.assertEqual(rows[0]["revenue"], 200)
        self.assertEqual(rows[0]["operating_margin_pct"], 10)
        self.assertEqual(comparable_prior(rows, rows[0], 1)["revenue"], 150)
        self.assertIsNone(comparable_prior(rows, rows[0], 3))

    def test_media_requires_original_link_and_keeps_disclosure_status_explicit(self):
        item = {"title": "Capacity expansion", "publisher": "Exchange", "published": "2025-03-31",
                "topic": "Expansion", "url": "https://example.com/filing"}
        self.assertIsNone(normalize_events([item])[0]["stage"])
        self.assertEqual(normalize_events([item | {"stage": "Completed"}])[0]["stage"], "Completed")
        self.assertEqual(normalize_events([item | {"url": "https://news.google.com/rss/articles/test"}], media=True), [])
        self.assertEqual(len(normalize_events([item, item], media=True)), 1)


if __name__ == "__main__":
    unittest.main()
