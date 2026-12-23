import os
import re
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import pages
import scout_embed
import server


def get(path, method="GET"):
    response = []
    data = b"".join(server.app({"PATH_INFO": path, "REQUEST_METHOD": method},
                               lambda status, headers: response.extend([status, dict(headers)])))
    return *response, data.decode()


class PublicPages(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def test_static_routes_without_data_or_login(self):
        with patch("server.snapshot", side_effect=AssertionError):
            sitemap = ElementTree.fromstring(get("/sitemap.xml")[2])
            urls = [node.text for node in sitemap.findall(".//{*}loc")]
            self.assertEqual(urls, [pages.ORIGIN + path for path in pages.PATHS])
            self.assertIn(pages.ORIGIN + "/sitemap.xml", get("/robots.txt")[2])
            titles, summaries = set(), set()
            for route in pages.PATHS:
                status, headers, html = get(route)
                self.assertEqual(status, "200 OK")
                self.assertNotIn("Set-Cookie", headers)
                self.assertEqual(get(route, "HEAD")[2], "")
                self.assertIn(f'rel="canonical" href="{pages.ORIGIN}{route}"', html)
                titles.add(re.search(r"<title>(.*?)</title>", html)[1])
                summaries.add(re.search('name="description" content="([^"]+)"', html)[1])
                self.assertIn("<h1", html)
                self.assertNotIn('id="Cookiebot"', html)
                for link in re.findall('(?:src|href)="([^"]+)"', html):
                    if not link.startswith(("https://", "mailto:")):
                        self.assertEqual(get("/" + link.lstrip("/"))[0], "200 OK", link)
            self.assertEqual(len(titles), len(urls))
            self.assertEqual(len(summaries), len(urls))
            self.assertEqual(get("/learn/no-such-page")[0], "404 Not Found")
            self.assertEqual(get("/learn", "POST")[0], "405 Method Not Allowed")

    def test_ad_configuration_and_isolation(self):
        record = "google.com, pub-9876543210012345, DIRECT, f08c47fec0942fa0"
        os.environ.update(ADSENSE_PUBLISHER_ID="invalid", ADSENSE_ADS_TXT=record,
                          ADSENSE_ARTICLE_SLOT="1234567890", COOKIEBOT_ID="ab123456-1000-4000-8000-000000000001")
        self.assertTrue(get("/ads.txt")[0].startswith("404"))
        self.assertNotIn("Cookiebot", get("/learn/roe")[2])
        os.environ["ADSENSE_PUBLISHER_ID"] = "ca-pub-9876543210012345"
        self.assertEqual(get("/ads.txt")[2], record + "\n")
        for path in [*pages.LINKS, "/missing", "/health"]:
            self.assertNotIn('id="advert"', get(path)[2])
        _, headers, html = get("/learn/roe")
        nonce = re.search('nonce="([^"]+)"', html)[1]
        self.assertIn(f"'nonce-{nonce}' 'strict-dynamic'", headers["Content-Security-Policy"])
        self.assertEqual(html.count(f'nonce="{nonce}"'), 3)
        self.assertNotIn(nonce, get("/learn/roe")[2])
        self.assertNotIn("adsbygoogle.js", html)
        self.assertIn('hidden id="advert"', html)
        os.environ["ADSENSE_ADS_TXT"] = record + "\nextra"
        self.assertTrue(get("/ads.txt")[0].startswith("404"))
        self.assertNotIn('id="advert"', get("/learn/roe")[2])

    def test_streamlit_keeps_embedded_assets(self):
        html = scout_embed.document({"name": "</script>"})
        self.assertIn("sha256-", html)
        self.assertIn('id="snapshot"', html)
        self.assertNotIn('src="app.mjs"', html)
        self.assertNotIn('id="advert"', html)

    def test_streamlit_library(self):
        self.assertIn('/?page=learn', scout_embed.document({}))
        self.assertIn('By Ankit Srivastava', scout_embed.public_document('/learn/roe'))
        self.assertIn('function sip(', scout_embed.public_document('/calculators/sip'))
        self.assertNotIn('id="advert"', scout_embed.public_document('/learn/roe'))

    def test_publisher_verification_without_ads(self):
        os.environ["ADSENSE_PUBLISHER_ID"] = 'invalid"><script>'
        self.assertNotIn("google-adsense-account", get("/")[2])
        os.environ["ADSENSE_PUBLISHER_ID"] = "ca-pub-9876543210012345"
        for path in pages.PATHS:
            html = get(path)[2]
            tag = '<meta name="google-adsense-account" content="ca-pub-9876543210012345">'
            self.assertEqual(tag in html.split("</head>")[0], path == "/")
            self.assertNotIn("adsbygoogle.js", html)
            self.assertNotIn('id="Cookiebot"', html)
        self.assertTrue(get("/ads.txt")[0].startswith("404"))

    def test_verification_is_home_only(self):
        token = "example_test-token"
        os.environ["GOOGLE_SITE_VERIFICATION"] = token
        self.assertIn(f'name="google-site-verification" content="{token}"', get("/")[2])
        self.assertNotIn(token, get("/learn")[2])
        os.environ["GOOGLE_SITE_VERIFICATION"] = 'bad"><script>'
        self.assertNotIn("google-site-verification", get("/")[2])

    def test_author_is_explicit(self):
        self.assertIn("Editorial contact", get("/learn/roe")[2])
        os.environ["INVESTO_ARTICLE_AUTHOR"] = "A <B>"
        self.assertIn("By A &lt;B&gt;", get("/learn/roe")[2])
