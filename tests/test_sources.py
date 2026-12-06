import os
import unittest
from unittest.mock import patch

from startup_watch.sources import _canonical_domain, _updates_from_xml, get_updates


class SourceParsingTests(unittest.TestCase):
    def test_extracts_funding_item_and_canonical_company_domain(self):
        xml = b"""<?xml version="1.0"?>
        <rss><channel><item>
          <title>Acme raises $12 million in Series A</title>
          <link>https://news.example/acme-series-a</link>
          <pubDate>Tue, 03 Dec 2024 12:00:00 +0000</pubDate>
          <description><![CDATA[Acme raised a round led by Northstar Ventures. <a href="https://www.acme.example">Company site</a>]]></description>
        </item></channel></rss>"""
        items = _updates_from_xml(xml, {"name": "Example News", "url": "https://news.example/feed.xml"})

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].company, "Acme")
        self.assertEqual(items[0].domain, "acme.example")
        self.assertEqual(items[0].funding_round.lower(), "series a")
        self.assertEqual(items[0].funding_amount, "$12 million")
        self.assertEqual(items[0].funding_date, "2024-12-03")
        self.assertEqual(items[0].investors, "Northstar Ventures")
        self.assertEqual(items[0].source_url, "https://news.example/acme-series-a")

    def test_ignores_non_material_items_and_normalizes_domain(self):
        xml = b"""<rss><channel><item>
          <title>Acme releases a new feature</title>
          <link>https://news.example/acme</link>
          <description>Some unrelated text.</description>
        </item></channel></rss>"""

        self.assertEqual(_updates_from_xml(xml, {"name": "Example", "url": "https://news.example/feed"}), [])
        self.assertEqual(_canonical_domain("https://www.Acme.example/path"), "acme.example")

    def test_ignores_venture_fundraising_headlines(self):
        xml = b"""<rss><channel>
        <item>
          <title>Proximal Ventures raises debut fund to back startups</title>
          <link>https://news.example/proximal</link>
          <description>Funding news.</description>
        </item>
        <item>
          <title>T. Rowe Price raises $880M for late-stage startups</title>
          <link>https://news.example/t-rowe-price</link>
          <description>Funding news.</description>
        </item>
        </channel></rss>"""

        self.assertEqual(_updates_from_xml(xml, {"name": "Example", "url": "https://news.example/feed"}), [])

    def test_orders_updates_oldest_first_so_latest_details_win(self):
        xml = b"""<rss><channel>
        <item>
          <title>Acme raises $10 million in Series A</title>
          <link>https://news.example/series-a</link>
          <pubDate>Tue, 03 Dec 2024 12:00:00 +0000</pubDate>
        </item>
        <item>
          <title>Acme raises $2 million in Seed</title>
          <link>https://news.example/seed</link>
          <pubDate>Tue, 03 Dec 2023 12:00:00 +0000</pubDate>
        </item>
        </channel></rss>"""
        feed = {"name": "Example", "url": "https://news.example/feed"}

        with patch.dict(os.environ, {}, clear=True), patch("startup_watch.sources.fetch_feed", return_value=xml):
            updates = get_updates([feed])

        self.assertEqual([update.funding_date for update in updates], ["2023-12-03", "2024-12-03"])

    def test_returns_updates_when_a_configured_feed_fails(self):
        xml = b"""<rss><channel><item>
          <title>Acme raises $12 million in Series A</title>
          <link>https://news.example/acme-series-a</link>
        </item></channel></rss>"""
        feeds = [
            {"name": "Unavailable", "url": "https://unavailable.example/feed"},
            {"name": "Available", "url": "https://available.example/feed"},
        ]

        with (
            patch.dict(os.environ, {}, clear=True),
            patch(
                "startup_watch.sources.fetch_feed",
                side_effect=[RuntimeError("HTTP Error 403"), xml],
            ),
            self.assertLogs("startup_watch.sources", level="WARNING") as logs,
        ):
            updates = get_updates(feeds)

        self.assertEqual([update.company for update in updates], ["Acme"])
        self.assertIn("continuing with results from 1 available feeds", logs.output[-1])

    def test_raises_when_every_feed_fails(self):
        feeds = [
            {"name": "Unavailable", "url": "https://unavailable.example/feed"},
        ]

        with (
            patch.dict(os.environ, {}, clear=True),
            patch("startup_watch.sources.fetch_feed", side_effect=RuntimeError("HTTP Error 403")),
        ):
            with self.assertRaisesRegex(RuntimeError, "All source feeds failed"):
                get_updates(feeds)


if __name__ == "__main__":
    unittest.main()
