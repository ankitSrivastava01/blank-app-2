import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import investo_store as store
import penny_data as data
from penny_ui import DEFAULTS


def listing(exchange="NSE", **values):
    return data.normalize_listing(
        {"exchange": exchange, "id": "500001" if exchange == "BSE" else "EXAMPLE",
         "symbol": "EXAMPLE", "name": "Example Equity", "as_of": "2025-01-03", **values}, exchange,
    )


class PennyStocksTests(unittest.TestCase):
    def test_thresholds_risk_rules_and_unknown_inputs(self):
        known = listing(price=9.99, market_cap=1_000_000_000, traded_value=99_999, net_profit=-1,
                        debt_to_equity=2, pledged_pct=0.1)
        unknown = listing("BSE", price=8, market_cap=None)
        edge = listing("BSE", price=10)
        settings = DEFAULTS | {"maximum": 10}
        self.assertEqual(data.screen([unknown, edge, known], settings), [known, unknown])
        self.assertEqual(data.screen([unknown, edge, known], settings | {"min_cap": 100}), [known])
        self.assertEqual(data.screen([known, unknown], settings | {"profitable": True}), [])
        self.assertEqual(data.risk_flags(known), ["Low liquidity", "Annual loss", "High debt", "Promoter pledge"])
        self.assertEqual(data.risk_flags(unknown), [])
        self.assertIsNone(unknown["market_cap"])

    def test_bhavcopy_keeps_exchange_identity_and_reported_turnover(self):
        header = "TradDt,ISIN,TckrSymb,ClsPric,PrvsClsgPric,TtlTradgVol,TtlTrfVal,FinInstrmId,FinInstrmNm,SctySrs"
        record = "2025-01-03,INE001A01010,EXAMPLE,10,8,100,975,500001,Example Equity,EQ"
        content = f"{header}\n{record}\n".encode()
        for exchange, identifier in (("NSE", "EXAMPLE"), ("BSE", "500001")):
            with self.subTest(exchange=exchange):
                raw, = data.parse_bhavcopy(content, exchange, date(2025, 1, 3), {})
                row = data.normalize_listing(raw, exchange)
                self.assertEqual(row["id"], identifier)
                self.assertEqual(row["change_pct"], 25)
                self.assertEqual(row["traded_value"], 975)
                self.assertIsNone(row["net_profit"])
                self.assertIsNone(row["suspension"])

    def test_status_requires_source_and_date(self):
        self.assertIsNone(listing(suspended=True, lower_circuit=1)["lower_circuit"])
        row = listing(suspended=False, status_source="Exchange report", status_as_of="2025-01-03",
                      surveillance="ASM Stage 1", lower_circuit=1)
        self.assertEqual(row["suspension"], "Not suspended")
        self.assertEqual(row["surveillance"], "ASM Stage 1")
        self.assertEqual(row["lower_circuit"], 1)

    def test_watchlist_preserves_alerts_and_preferences_are_private(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"INVESTO_DB_PATH": str(Path(directory) / "penny.sqlite3")}):
                first = store.unlock_workspace(store.create_workspace())
                second = store.unlock_workspace(store.create_workspace())
                store.save_watch(first, "EXAMPLE.NS", "", "Example", "At or below", 10)
                store.add_watch(first, "EXAMPLE.NS", "", "Example")
                store.save_screener_preferences(first, "penny", {"maximum": 10})
                self.assertEqual(store.watchlist(first)[0]["target"], 10)
                self.assertEqual(store.watchlist(second), [])
                self.assertEqual(store.screener_preferences(first, "penny"), {"maximum": 10})
                self.assertEqual(store.screener_preferences(second, "penny"), {})


if __name__ == "__main__":
    unittest.main()
