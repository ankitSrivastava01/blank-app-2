import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from unittest.mock import Mock, patch

sys.path.append(str(Path(__file__).resolve().parents[1] / "ai-investor"))

import intraday
import top_refresh as refresh
import yahoo_prices
from stock_signals import RECOVERY_DIRECTIONS


class DailyPricesTests(unittest.TestCase):
    def test_yahoo_accepts_friday_for_monday_and_excludes_short_histories(self):
        self.assertEqual(yahoo_prices.previous_weekday("2026-12-14"), "2026-12-11")
        prices = {day: (v, v, 100) for day, v in [
            ("2025-12-11", 140), ("2026-06-11", 130), ("2026-11-11", 90),
            ("2026-12-04", 95), ("2026-12-10", 99), ("2026-12-11", 100)]}
        short = {day: v for day, v in prices.items() if day > "2026-12-01"}
        histories = [({"symbol": "A", "exchange": "NSE"}, prices),
                     ({"symbol": "B", "exchange": "BSE"}, short)]
        report = yahoo_prices.build_report(histories, date(2026, 12, 14), RECOVERY_DIRECTIONS)
        self.assertEqual(report["session"], "2026-12-11")
        self.assertEqual([row["symbol"] for row in report["rows"]], ["A"])
        self.assertEqual(report["coverage"]["BSE"]["covered"], 0)
        self.assertIsNone(yahoo_prices.build_report([histories[1]], date(2026, 12, 14), RECOVERY_DIRECTIONS))

    def test_hosted_yahoo_requires_approval(self):
        with patch.object(yahoo_prices, "local_preview_enabled", return_value=False), patch.dict(
                os.environ, {"INVESTO_PENNY_YAHOO_APPROVED": ""}):
            self.assertFalse(yahoo_prices.enabled())
            os.environ["INVESTO_PENNY_YAHOO_APPROVED"] = "test-reference"
            self.assertTrue(yahoo_prices.enabled())

    def test_quote_survives_reconnect_and_ignores_out_of_order_prices(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {
            "INVESTO_DB_PATH": str(Path(folder) / "test.sqlite3")
        }):
            stamp = datetime.now(intraday.IST) - timedelta(minutes=2)
            key = (None, "NSE", "TEST")
            quote = (125, stamp, "Delayed")
            self.assertEqual(intraday.stored_quote(*key, quote), quote)
            for rejected in (None, (111, stamp - timedelta(minutes=1), "Old"),
                             (999, stamp + timedelta(days=1), "Future"), (0, stamp, "Invalid")):
                self.assertEqual(intraday.stored_quote(*key, rejected), quote)
            self.assertIsNone(intraday.stored_quote(None, "BSE", "TEST"))
            self.assertIsNone(intraday.stored_quote(("licensed", "https://example.invalid", "Test"), "NSE", "TEST"))
            updated = (126, stamp + timedelta(minutes=1), "Delayed")
            intraday.stored_quote(*key, updated)
            self.assertEqual(intraday.stored_quote(*key), updated)

    def test_weekend_and_monday_cutoff(self):
        for hour, expected in [(16, "2026-12-11"), (17, "2026-12-14")]:
            now = datetime(2026, 12, 14, hour, tzinfo=intraday.IST)
            self.assertEqual(refresh.expected_close_session(now), expected)

    def test_monitor_checks_both_markets_without_browser(self):
        stop = Mock()
        stop.wait.side_effect = [False, False, True]
        with patch.object(refresh, "request_top_refresh") as india, patch.object(refresh, "request_us_top_refresh") as us:
            refresh.monitor_closes(stop)
            self.assertEqual((india.call_count, us.call_count), (2, 2))

    def test_retry_after_missing_close_and_skip_current_session(self):
        day = date(2026, 12, 14)
        pool, task = Mock(), Mock()
        with patch.object(refresh, "refresh_worker", return_value=(pool, Lock(), {})), \
                patch.object(refresh.investo_store, "snapshot") as snapshot:
            refresh.queue_refresh("test", day, day.isoformat(), task)
            snapshot.assert_not_called()
            for age in (10, 16):
                fetched = datetime.now(timezone.utc) - timedelta(minutes=age)
                snapshot.return_value = ({"session": day.isoformat()}, fetched.isoformat())
                refresh.queue_refresh("test", day, "2026-12-11", task)
                self.assertEqual(pool.submit.call_count, int(age >= 15))

    def test_local_quote_pairs_price_with_its_own_timestamp(self):
        chart = {"meta": {"symbol": "TEST.NS", "currency": "INR"}, "timestamp": [100, 160],
                 "indicators": {"quote": [{"close": [123, None]}]}}
        with patch.object(intraday.yahoo_prices, "yahoo_session") as session:
            session.return_value.get.return_value.json.return_value = {"chart": {"result": [chart]}}
            price, stamp, status = intraday.research_quote("TEST.NS")
            self.assertEqual((price, stamp.timestamp()), (123, 100))
            self.assertIn("delayed", status)

    def test_licensed_excludes_demo_stale_and_undated_quotes(self):
        base = dict(exchange="NSE", name="Example", price=123, as_of="2025-01-02T10:00:00+05:30")
        rows = [dict(base, symbol="OK"), dict(base, symbol="OLD", stale=True),
                dict(base, symbol="DEMO", demo=True), dict(base, symbol="DAY", as_of="2025-01-02")]
        with patch.object(intraday.penny_data, "licensed_listings", return_value=rows):
            quotes = intraday.licensed_quotes(("licensed", "https://example.invalid", "Test"), "NSE")
            self.assertEqual(list(quotes), ["OK"])
            self.assertIn("Delayed", quotes["OK"][2])
