import json
import os
import unittest
import tempfile
from pathlib import Path
from datetime import datetime
from unittest.mock import Mock, patch

import server
import bhavcopy


class PublicScreenTests(unittest.TestCase):
    def setUp(self):
        worker = patch.object(server,"worker",Mock(is_alive=Mock(return_value=True)))
        worker.start()
        self.addCleanup(worker.stop)
        self.now = datetime(2026, 1, 2, 18, tzinfo=server.IST)
        self.rows = server.examples()
        for row in self.rows[12:]:
            row["exchange"] = "BSE"
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        env = patch.dict(os.environ, {"INVESTO_CSV_DIR":folder.name,"BHARATSTOCK_API_KEY":"","NEWS_ENABLED":"false"})
        env.start()
        self.addCleanup(env.stop)

    def test_output_is_allowlisted(self):
        for row in self.rows:
            row.update(price=12345, volume=99000, open=111, secret="private")
        result = server.derive(self.rows, self.now)
        self.assertEqual(result["date"], "2026-01-02")
        for row in result["rows"]:
            self.assertEqual(set(row), {"exchange","name","sector","industry","symbol","score","category","revenue","profit"})
            self.assertTrue(0 <= row["score"] <= 100)
        self.assertNotIn("private", json.dumps(result))

    def test_directory_works_without_provider(self):
        with patch.dict(os.environ, {"RENDER":"true","PRICE_SOURCE":"csv"}), \
             patch.object(server, "request_json") as api:
            result = server.snapshot()["directory"]
            api.assert_not_called()
        self.assertEqual(result["totals"], {"NSE":3235,"BSE":4866})
        self.assertEqual(len({(r["exchange"],r["symbol"]) for r in result["rows"]}),8101)
        self.assertTrue(all(set(r)=={"exchange","symbol","name","sector"} for r in result["rows"]))

    def test_recovery_rules(self):
        row = dict(self.rows[0], return_1y=-1, return_6m=-1, return_1m=2,
                   return_1w=1, return_1d=1, profit_growth_yoy=None)
        rows = [dict(row,symbol="A"),dict(row,symbol="B",return_1d=2),
                dict(row,symbol="C",return_1m=3)]
        for k in server.RETURNS:
            for value in (0,None,-row[k]):
                rows.append(dict(row, **{k:value}))
        result = server.recovery_screen(rows,self.now.date())
        self.assertEqual([r["symbol"] for r in result["rows"]],["C","B","A"])
        self.assertNotIn("return_", json.dumps(result))

    def test_consecutive_closes(self):
        from datetime import date
        rows = [dict(exchange="NSE",symbol="AAA",price=101,last_trade_date="2026-12-14")]
        server.add_daily_returns(rows,date(2026,12,14),date(2026,12,10),{("NSE","AAA"):100,("BSE","AAA"):110})
        self.assertNotIn("return_1d",rows[0])
        server.add_daily_returns(rows,date(2026,12,14),date(2026,12,11),{("NSE","AAA"):100,("BSE","AAA"):110})
        self.assertAlmostEqual(rows[0]["return_1d"],1)

    def test_recovery_refresh_is_independent_of_growth(self):
        day = datetime(2026,12,15).date()
        records = server.bundled_recovery()
        records["source"] = "Bhavcopy"
        with patch.object(bhavcopy,"calculate",return_value=records) as calculate:
            bhavcopy.refresh(self.folder,day,[],None)
            bhavcopy.refresh(self.folder,day,[],None)
            calculate.assert_called_once()
        with patch.object(bhavcopy,"calculate",side_effect=ValueError("incomplete")):
            with self.assertRaises(ValueError):
                bhavcopy.refresh(self.folder,day.replace(day=16),[],None)
        self.assertEqual(bhavcopy.read(self.folder),records)
        with patch.object(server,"storage",return_value=self.folder), patch.dict(os.environ,{"PRICE_SOURCE":"csv"}):
            result = server.snapshot()
            self.assertEqual(result["recovery"]["source"],"Bhavcopy")
            self.assertEqual(result["recovery"]["compared"],5931)
            self.assertEqual(len(result["recovery"]["rows"]),180)
            self.assertEqual(result["date"],"2026-12-14")

    def test_report_validation(self):
        header = "TradDt,Src,ISIN,TtlTradgVol,ClsPric,TckrSymb\n"
        body = "".join(f"2026-01-02,BSE,INE{i:04d}01000,10,50,S{i}\n" for i in range(1000))
        raw = (header+body).encode()
        self.assertEqual(len(bhavcopy.parse(raw,"BSE",self.now.date())),1000)
        with self.assertRaises(ValueError):
            bhavcopy.parse(raw,"NSE",self.now.date())
        with self.assertRaises(ValueError):
            bhavcopy.parse(raw,"BSE",self.now.replace(day=3).date())
        with self.assertRaises(ValueError):
            bhavcopy.parse(header.encode(),"BSE",self.now.date())

    def test_anchor_dates(self):
        day = datetime(2026,12,15).date()
        self.assertEqual(bhavcopy.month_before(day,6).isoformat(),"2026-06-15")
        with patch.object(bhavcopy,"report",return_value={}) as report:
            anchor,_ = bhavcopy.session_pair(self.folder,bhavcopy.month_before(day,1))
            self.assertEqual(anchor.isoformat(),"2026-11-13")
            self.assertEqual(report.call_count,2)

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

    def test_both_exchanges_paginated(self):
        pages = [dict(data=self.rows[i:i+6],
                      pagination=dict(page=(i//6)%2+1,page_size=6,total_items=12,total_pages=2))
                 for i in range(0,24,6)]
        with patch.object(server.time, "sleep"), patch.object(server, "request_json", side_effect=pages) as api:
            self.assertEqual(server.fetch(), self.rows)
            self.assertIn("exchange=BSE&page=2", api.call_args.args[0])
        with patch.object(server.time, "sleep"), patch.object(server, "request_json",side_effect=[pages[0],pages[0]]):
            with self.assertRaises(ValueError):
                server.fetch()
        pages[-1]["data"].pop()
        with patch.object(server.time, "sleep"), patch.object(server, "request_json",side_effect=pages):
            with self.assertRaises(ValueError):
                server.fetch()

    def test_same_symbol_distinct_exchanges(self):
        self.rows[12]["symbol"]=self.rows[0]["symbol"]
        screen=server.derive(self.rows,self.now)
        self.assertEqual({r["exchange"] for r in screen["rows"] if r["symbol"]==self.rows[0]["symbol"]},{"NSE","BSE"})

    def test_incomplete_exchange_does_not_replace_csv(self):
        with patch.object(server,"fetch",return_value=self.rows):
            server.refresh_csv(self.folder,self.now.replace(hour=19))
        path=self.folder/"screen.csv"
        before=path.read_bytes()
        self.assertEqual(server.read_csv(path,self.now)["totals"],{"NSE":12,"BSE":12})
        missing=[dict(r,last_trade_date="2026-01-05") for r in self.rows[:12]]
        with patch.object(server,"fetch",return_value=missing), self.assertRaises(ValueError):
            server.refresh_csv(self.folder,self.now.replace(day=5,hour=19))
        self.assertEqual(before,path.read_bytes())

    def test_daily_csv(self):
        for row in self.rows:
            row["secret"] = "private"
        with patch.object(server, "fetch", return_value=self.rows) as fetch:
            server.refresh_csv(self.folder,self.now.replace(hour=19))
            server.refresh_csv(self.folder,self.now.replace(hour=20))
            fetch.assert_called_once()
        path = self.folder / "screen.csv"
        self.assertNotIn("private",path.read_text(encoding="utf8"))
        self.assertEqual(server.read_csv(path,self.now)["rows"],server.derive(self.rows,self.now)["rows"])
        self.assertTrue(server.read_csv(path,self.now.replace(day=20))["previous"])
        with patch.object(server, "storage",return_value=self.folder), patch.dict(os.environ,{"PRICE_SOURCE":"csv"}), \
             patch.object(server, "FALLBACK",self.folder / "missing.csv"), \
             patch.object(server,"fetch") as request:
            self.assertEqual(server.snapshot()["date"],"2026-01-02")
            request.assert_not_called()

    def test_quota_and_failed_refresh(self):
        with patch.object(server, "fetch",return_value=self.rows):
            server.refresh_csv(self.folder,self.now.replace(hour=19))
        path = self.folder / "screen.csv"
        before = path.read_bytes()
        with patch.object(server,"fetch",side_effect=ValueError("quota")) as request:
            with self.assertRaises(ValueError):
                server.refresh_csv(self.folder,self.now.replace(day=5,hour=19))
            server.refresh_csv(self.folder,self.now.replace(day=5,hour=20))
            server.refresh_csv(self.folder,self.now.replace(day=6,hour=3))
            request.assert_called_once()
            with self.assertRaises(ValueError):
                server.refresh_csv(self.folder,self.now.replace(day=6,hour=6))
            self.assertEqual(request.call_count,2)
        self.assertEqual(path.read_bytes(),before)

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

    def test_render_uses_rankings_without_private_csv(self):
        with patch.dict(os.environ, {"RENDER":"true","PRICE_SOURCE":"bharatstock"}):
            screen = server.snapshot()
            self.assertEqual(screen["date"], "2026-12-14")
            self.assertEqual(screen["compared"], 306)
            self.assertEqual(len(screen["rows"]), 213)
            self.assertEqual(sum(r["category"] < 3 for r in screen["rows"]), 62)
            self.assertNotIn("price", json.dumps(screen))
            newer = dict(screen, date="2026-12-15")
            with patch.object(server, "saved_screen", return_value=newer):
                self.assertEqual(server.snapshot(), newer)

    def test_render_fails_closed(self):
        with patch.dict(os.environ, {"RENDER":"true","PRICE_SOURCE":"bharatstock"}), \
             patch.object(server,"FALLBACK",self.folder / "missing.csv"), \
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
        for path in ("/server.py","/.env","/screen.mjs","/../server.py","/prices.csv","/rankings.csv"):
            start = Mock()
            server.app({"REQUEST_METHOD":"GET","PATH_INFO":path},start)
            self.assertTrue(start.call_args.args[0].startswith("404"))


if __name__ == "__main__":
    unittest.main()
