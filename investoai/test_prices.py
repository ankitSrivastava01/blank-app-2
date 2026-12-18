import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import prices
import server


class PriceHistory(unittest.TestCase):
    def test_saved_sessions_and_listing_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            reports = folder / "bhavcopy"
            reports.mkdir()
            for name in ("NSE20261214","NSE20261215","NSE20261217","NSE20261218",
                         "BSE20261217","NSE20261216"):
                (reports / (name + ".csv")).write_bytes(b"fixture")

            def parse(raw, exchange, day):
                if day.day == 16:
                    raise ValueError("Bad report")
                return {"older" if day.day == 14 else "current":
                        (10, day.day if exchange == "NSE" else 51, "OLD" if day.day == 15 else "ABC")}

            cutoff = date(2026, 12, 17)
            with patch("bhavcopy.parse", side_effect=parse):
                self.assertEqual(prices.history(folder,"NSE","ABC",cutoff),
                                 [("2026-12-15",15),("2026-12-17",17)])
                self.assertEqual(prices.history(folder,"BSE","ABC",cutoff), [("2026-12-17",51)])
                self.assertFalse(prices.history(folder,"NSE","MISSING",cutoff))
                self.assertFalse(prices.history(folder,"../","ABC",cutoff))

    def test_public_default(self):
        with patch.dict(os.environ, {}, clear=True), patch("prices.history") as query:
            self.assertIn("error", server.price_history({"symbol":"ABC","exchange":"NSE"}))
            query.assert_not_called()
            os.environ["INVESTO_PRICE_DISPLAY"] = "true"
            query.return_value = [("2026-12-14",21)]
            self.assertEqual(server.price_history({"symbol":"ABC","exchange":"NSE"})["points"],
                             query.return_value)
