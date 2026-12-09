import unittest
from dataclasses import replace

from startup_watch.backend_scorer import priority_band, score_opportunity
from startup_watch.company_classifier import classify_categories
from startup_watch.funding_validator import classify_funding_status, normalize_funding_amount, normalize_funding_round
from startup_watch.models import StartupUpdate, TechnicalResearch
from startup_watch.testing_plan_generator import generate_testing_plan


class DiscoveryTests(unittest.TestCase):
    def update(self, **changes):
        values = dict(
            company="Acme",
            domain="acme.example",
            funding_round="Seed",
            funding_amount="$12 million",
            funding_date="2026-12-01",
            investors=None,
            summary="Acme provides a REST API platform for data pipelines.",
            source_url="https://news.example/acme",
            headquarters_country=None,
        )
        values.update(changes)
        return StartupUpdate(**values)

    def test_normalizes_amount_currency_and_round(self):
        amount, currency = normalize_funding_amount("USD 20 million")
        self.assertEqual(amount, "USD 20 million")
        self.assertEqual(currency, "USD")
        self.assertEqual(normalize_funding_round("series a"), "Series A")

    def test_classifies_confirmed_and_planned_funding(self):
        self.assertEqual(classify_funding_status("Acme raises funding", ""), "Confirmed")
        self.assertEqual(classify_funding_status("Acme plans to raise funding", ""), "Reported or planned")

    def test_category_classification_and_testing_plan(self):
        categories = classify_categories("REST API and data pipeline platform")
        self.assertIn("API platforms and developer tools", categories)
        self.assertIn("Data engineering and analytics", categories)
        plan = generate_testing_plan(categories)
        self.assertIn("Pagination", plan)
        self.assertIn("Schema changes", plan)

    def test_missing_research_tracks_neutral_and_scores_below_zero_never(self):
        research = TechnicalResearch()
        update = self.update(funding_round="Seed")
        score, evidence = score_opportunity(update, ["API platforms and developer tools"], research)
        self.assertGreaterEqual(score, 0)
        self.assertLessEqual(score, 100)
        self.assertIn("Unknown", evidence)

    def test_priority_bands(self):
        self.assertEqual(priority_band(80), "High priority")
        self.assertEqual(priority_band(65), "Good candidate")
        self.assertEqual(priority_band(50), "Watchlist")
        self.assertEqual(priority_band(49), "Low priority")

    def test_india_is_not_given_international_credit(self):
        research = TechnicalResearch()
        update = self.update()
        score, evidence = score_opportunity(update, [], research, "India")
        self.assertIn("India-headquartered", evidence)


if __name__ == "__main__":
    unittest.main()
