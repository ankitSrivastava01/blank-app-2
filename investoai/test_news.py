import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from contextlib import closing

import news_ai as news


class NewsTests(unittest.TestCase):
    now = 1800000000
    listings = [dict(name="Example Motors Ltd.",symbol="MOTORS",exchange="BSE"),
                dict(name="Example Motors Limited",symbol="MOTORS",exchange="NSE"),
                dict(name="Example Bank Limited",symbol="BANK",exchange="NSE")]

    def test_company_matching(self):
        index=news.aliases(self.listings)
        self.assertEqual(news.match("Example Motors wins order",index),"MOTORS")
        self.assertIsNone(news.match("Example Motors and Example Bank jump",index))
        self.assertIsNone(news.match("Example Bankers",index))

    def test_bad_links_and_expired_dates(self):
        item=b"<rss><item><title>Example Motors jumps</title><link>https://example.org/news</link><pubDate>Wed, 16 Dec 2026 20:00:00 GMT</pubDate></item></rss>"
        now=1797451201
        self.assertEqual(len(list(news.parse(item,"Publisher",now))),1)
        self.assertFalse(list(news.parse(item.replace(b"https:",b"javascript:"),"Publisher",now)))
        self.assertFalse(list(news.parse(item,"Publisher",now+news.WINDOW)))

    def test_saved_scores_and_duplicate_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            score=Mock(side_effect=[("Negative",-0.9),("Positive",0.9)])
            items=[("Example Bank falls","A","https://example.org/a",self.now),
                   ("Example Motors gains","B","https://example.org/b",self.now)]
            with closing(news.database(path)) as db:
                news.ingest(db,items+items,news.aliases(self.listings),score,self.now)
                news.ingest(db,items,news.aliases(self.listings),score,self.now)
            self.assertEqual(score.call_count,2)
            result=news.rankings(path,self.listings,self.now)
            self.assertEqual([r["score"] for r in result["rows"]],[45,45,-45])
            self.assertFalse(news.rankings(path,self.listings,self.now+news.WINDOW+1)["rows"])
