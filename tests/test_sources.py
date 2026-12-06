import os
import unittest
from unittest.mock import patch

from startup_watch.sources import _canonical_domain, _updates_from_xml, get_updates


class SourceParsingTests(unittest.TestCase):
    feed = {"name": "Example News", "url": "https://news.example/feed.xml"}

    def parse_article(self, title, summary=""):
        xml = f"""<rss><channel><item>
          <title>{title}</title>
          <link>https://news.example/story</link>
          <description><![CDATA[{summary}]]></description>
        </item></channel></rss>""".encode()
        return _updates_from_xml(xml, self.feed)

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

    def test_accepts_seed_funding_and_exclusive_headlines(self):
        seed = self.parse_article(
            "Startup X secures $5 million in seed funding",
            "Startup X secured the financing to grow its team.",
        )
        exclusive = self.parse_article(
            "Exclusive: Acme raises $20 million",
            "Acme raised a new funding round to expand its product.",
        )

        self.assertEqual([(item.company, item.funding_round, item.funding_amount) for item in seed], [
            ("Startup X", "seed", "$5 million"),
        ])
        self.assertEqual([(item.company, item.funding_amount) for item in exclusive], [
            ("Acme", "$20 million"),
        ])

    def test_accepts_how_headline_and_extracts_investors_from_announcement_context(self):
        items = self.parse_article(
            "How Acme raised $20 million in its latest funding round",
            "Acme raised its Series A led by Northstar Ventures. Rival later raised $90 million.",
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].company, "Acme")
        self.assertEqual(items[0].funding_amount, "$20 million")
        self.assertEqual(items[0].funding_round, "Series A")
        self.assertEqual(items[0].investors, "Northstar Ventures")

    def test_extracts_company_domain_not_an_investor_link(self):
        items = self.parse_article(
            "Acme announces a $15 million funding round",
            """The round was led by Northstar Ventures
            <a href="https://northstar.example">Northstar Ventures</a>.
            <a href="https://acme.example">Acme website</a>""",
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].domain, "acme.example")

    def test_rejects_non_funding_headlines_even_when_summary_mentions_old_funding(self):
        articles = (
            (
                "Acme launches a new product",
                "Acme previously raised $20 million in a Series A round.",
            ),
            (
                "Acme announces a partnership with Beta",
                "Acme received an investment several years ago.",
            ),
            ("Acme announces its $15 million IPO", "The company raised $10 million in 2020."),
            ("Acme acquires Beta", "Acme's last funding round was $30 million."),
            (
                "Proximal Ventures raises a $100 million fund",
                "The fund will invest in early-stage startups.",
            ),
            (
                "AI startups race to build better products",
                "Acme, which raised $20 million last year, announced a new tool.",
            ),
            (
                "How two founders raised $5 million",
                "The founders say the investment will fund their next product.",
            ),
        )

        for title, summary in articles:
            with self.subTest(title=title):
                self.assertEqual(self.parse_article(title, summary), [])

    def test_article_about_multiple_startups_records_only_the_raising_company(self):
        items = self.parse_article(
            "Acme raises $5 million in seed funding as Beta launches a new product",
            "Acme secured a seed round. Beta's product launch is unrelated.",
        )

        self.assertEqual([item.company for item in items], ["Acme"])
        self.assertEqual(items[0].funding_amount, "$5 million")

    def test_rejects_generic_funding_roundup_without_an_individual_event(self):
        self.assertEqual(self.parse_article(
            "The Week's Biggest Funding Rounds",
            "Several companies raised capital this week.",
        ), [])

    def test_does_not_take_another_companys_amount_from_summary(self):
        items = self.parse_article(
            "Acme raises a Series A",
            "Acme secured a Series A. Rival raises $90 million in a separate round.",
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].funding_amount, None)
        self.assertEqual(items[0].funding_round, "Series A")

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

    def test_applies_configured_domain_override(self):
        xml = b"""<rss><channel><item>
          <title>Acme raises $12 million in Series A</title>
          <link>https://news.example/acme-series-a</link>
        </item></channel></rss>"""
        feed = {"name": "Example", "url": "https://news.example/feed"}

        with (
            patch.dict(os.environ, {"STARTUP_WATCH_COMPANY_DOMAINS": '{"Acme":"https://www.acme.example"}'}, clear=True),
            patch("startup_watch.sources.fetch_feed", return_value=xml),
        ):
            updates = get_updates([feed])

        self.assertEqual(updates[0].domain, "acme.example")


if __name__ == "__main__":
    unittest.main()
