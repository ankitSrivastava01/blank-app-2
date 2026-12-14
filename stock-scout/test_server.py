import json
import os
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import server


class PublicScreenTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 2, 18, tzinfo=server.IST)
        self.rows = server.examples()
        server.expires = 0

    def test_output_is_allowlisted(self):
        for row in self.rows:
            row.update(price=12345, volume=99000, open=111, secret="private")
        result = server.derive(self.rows, self.now)
        self.assertEqual(result["date"], "2026-01-02")
        for row in result["rows"]:
            self.assertEqual(set(row), {"name","sector","industry","symbol","score","category","revenue","profit"})
            self.assertTrue(0 <= row["score"] <= 100)
        self.assertNotIn("private", json.dumps(result))

    def test_weighting_and_ties(self):
        for i, row in enumerate(self.rows):
            row.update(revenue_growth_yoy=i+1, profit_growth_yoy=10)
        result = server.derive(self.rows, self.now)
        self.assertEqual(result["rows"][0]["score"], 75)
        self.assertEqual(result["rows"][-1]["score"], 25)

    def test_boundaries(self):
        for row, price in zip(self.rows, (9.99, 10, 25, 49.99, 50, 100, 500, 1000, 2000)):
            row["price"] = price
        bands = {r["symbol"]:r["category"] for r in server.derive(self.rows,self.now)["rows"]}
        self.assertEqual([bands[r["symbol"]] for r in self.rows[:9]], [0,1,2,2,3,4,5,6,7])

    def test_penny_supplement(self):
        main = {"data": self.rows[:18]}
        extra = {"data": [self.rows[0], *self.rows[18:]]}
        with patch.object(server, "request_json", side_effect=[main, extra]):
            self.assertEqual(server.fetch(), (self.rows, True))
        with patch.object(server, "request_json", side_effect=[main, main]):
            self.assertEqual(server.fetch(), (main["data"], False))

    def test_industry_profile(self):
        profile = dict(symbol="A&B", exchange="NSE", industry="Diesel engines", price=45)
        with patch.object(server, "request_json", return_value=profile) as request, \
             patch.object(server.time, "sleep"), patch.dict(server.industries, {}, clear=True):
            server.load_industries(["A&B", "OTHER"])
            self.assertIn("A%26B", request.call_args_list[0].args[0])
            self.assertEqual(server.industries, {"A&B":"Diesel engines"})

    def test_missing_and_stale(self):
        self.rows[0]["price_stale"] = True
        self.rows[1]["price"] = None
        self.rows[2]["profit_growth_yoy"] = None
        self.rows[3]["profit_growth_yoy"] = -3
        self.rows[4]["revenue_growth_yoy"] = 0
        result = server.derive(self.rows, self.now)
        self.assertEqual(len(result["rows"]), len(self.rows)-5)
        self.assertEqual(result["compared"], len(self.rows)-3)
        with self.assertRaises(ValueError):
            server.derive(self.rows, self.now.replace(hour=12))

    def test_render_fails_closed(self):
        with patch.dict(os.environ, {"RENDER":"true","PRICE_SOURCE":"bharatstock"}), \
             patch.object(server,"fetch",side_effect=ValueError("sensitive response")):
            start = Mock()
            payload = server.app({"REQUEST_METHOD":"GET","PATH_INFO":"/api/screen"},start)
            self.assertTrue(start.call_args.args[0].startswith("503"))
            self.assertNotIn(b"sensitive",payload[0])
        with patch.dict(os.environ, {"RENDER":"true","PRICE_SOURCE":"demo"}):
            self.assertIsNone(server.snapshot())

    def test_other_provider_key_cannot_authenticate(self):
        with patch.dict(os.environ, {"ALPHA_VANTAGE_API_KEY": "dummy"}, clear=True), \
             patch.object(server, "build_opener") as opener:
            with self.assertRaises(ValueError):
                server.fetch()
            opener.assert_not_called()

    def test_no_file_server(self):
        for path in ("/server.py","/.env","/screen.mjs","/../server.py","/prices.csv"):
            start = Mock()
            server.app({"REQUEST_METHOD":"GET","PATH_INFO":path},start)
            self.assertTrue(start.call_args.args[0].startswith("404"))


if __name__ == "__main__":
    unittest.main()
