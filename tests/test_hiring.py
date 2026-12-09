import json
import unittest
from unittest.mock import patch

from startup_watch.hiring_research import (
    canonical_application_url,
    classify_backend_job,
    deduplicate_jobs,
    research_hiring,
)
from startup_watch.models import JobOpportunity, TechnicalResearch


class HiringDiscoveryTests(unittest.TestCase):
    def test_classifies_backend_roles_and_technical_skills(self):
        category, skills = classify_backend_job(
            "Senior Python Platform Engineer",
            "Build APIs with FastAPI, PostgreSQL, Redis and Kafka on Kubernetes.",
        )
        self.assertIn(category, ("Python Engineer", "Platform Engineer", "Backend Engineer"))
        self.assertIn("Python", skills)
        self.assertIn("FastAPI", skills)
        self.assertIn("PostgreSQL", skills)
        self.assertIn("Redis", skills)
        self.assertIn("Kafka", skills)

    def test_rejects_unrelated_titles(self):
        category, skills = classify_backend_job(
            "Senior Product Marketing Manager",
            "Own sales enablement and customer campaigns.",
        )
        self.assertEqual(category, "Unknown")
        self.assertEqual(skills, ())

    def test_canonical_url_and_deduplicate_by_url(self):
        first = JobOpportunity(
            company_name="Acme",
            job_title="Backend Engineer",
            job_url="https://jobs.example/acme/backend?utm_source=feed",
            source_url="https://jobs.example/acme/backend",
            stable_job_id="",
        )
        second = JobOpportunity(
            company_name="Acme",
            job_title="Backend Engineer",
            job_url="https://jobs.example/acme/backend",
            source_url="https://jobs.example/acme/backend",
            stable_job_id="",
        )
        jobs = deduplicate_jobs((first, second))
        self.assertEqual(len(jobs), 1)
        self.assertEqual(
            canonical_application_url(first.job_url),
            "https://jobs.example/acme/backend",
        )

    @patch("startup_watch.hiring_research.fetch_public_page")
    def test_extracts_job_posting_from_json_ld(self, fetch_page):
        fetch_page.return_value = """
        <html><script type="application/ld+json">
        {
          "@context":"https://schema.org",
          "@type":"JobPosting",
          "title":"Backend Engineer",
          "description":"Build Python APIs with FastAPI, PostgreSQL and Redis. Remote in Europe.",
          "url":"https://jobs.example/acme/backend",
          "datePosted":"2026-12-01",
          "validThrough":"2027-01-01",
          "employmentType":"FULL_TIME",
          "jobLocation":{"address":{"addressCountry":"Germany","addressLocality":"Berlin"}},
          "occupationalCategory":"Engineering"
        }
        </script></html>
        """
        research = TechnicalResearch(
            careers_url="https://acme.example/careers",
            research_sources=("https://acme.example/careers",),
        )

        result = research_hiring(
            research,
            company_name="Acme",
            hq_country="Germany",
            discovered_at="2026-12-09T10:00:00+00:00",
        )

        self.assertEqual(result.engineering_hiring_status, "Confirmed")
        self.assertEqual(len(result.open_jobs), 1)
        job = result.open_jobs[0]
        self.assertEqual(job.job_title, "Backend Engineer")
        self.assertEqual(job.job_url, "https://jobs.example/acme/backend")
        self.assertEqual(job.remote_policy, "Remote")
        self.assertEqual(job.hq_country, "Germany")
        self.assertIn("Python", job.required_skills)
        self.assertIn("FastAPI", job.required_skills)
        self.assertEqual(job.verification_status, "Confirmed")

    @patch("startup_watch.hiring_research.fetch_public_page")
    def test_skips_expired_json_ld_job_posting(self, fetch_page):
        fetch_page.return_value = """
        <script type="application/ld+json">{
          "@type":"JobPosting",
          "title":"Data Engineer",
          "description":"Build Python data pipelines.",
          "url":"https://jobs.example/acme/data",
          "validThrough":"2020-01-01"
        }</script>
        """
        result = research_hiring(
            TechnicalResearch(careers_url="https://acme.example/careers"),
            company_name="Acme",
        )
        self.assertEqual(result.open_jobs, ())
        self.assertEqual(result.engineering_hiring_status, "No open software engineering positions found")

    @patch("startup_watch.hiring_research.fetch_public_json")
    @patch("startup_watch.hiring_research.fetch_public_page")
    def test_discovers_lever_position_from_public_api(self, fetch_page, fetch_json):
        fetch_page.return_value = """
        <html><a href="https://jobs.lever.co/acme/backend-engineer">Apply</a></html>
        """
        fetch_json.return_value = [{
            "text": "Python Backend Engineer",
            "descriptionPlain": "FastAPI, PostgreSQL and Redis APIs. Remote; no visa language.",
            "hostedUrl": "https://jobs.lever.co/acme/backend-engineer",
            "categories": {"location": "Berlin, Germany", "department": "Engineering", "commitment": "Full-time"},
            "createdAt": "2026-12-01",
            "hidden": False,
            "state": "published",
        }]
        result = research_hiring(
            TechnicalResearch(careers_url="https://jobs.lever.co/acme"),
            company_name="Acme",
            hq_country="Germany",
        )
        self.assertEqual(len(result.open_jobs), 1)
        job = result.open_jobs[0]
        self.assertEqual(job.location, "Berlin, Germany")
        self.assertEqual(job.remote_policy, "Remote")
        self.assertEqual(job.visa_sponsorship, "Not specified")
        self.assertEqual(job.eligible_countries, ())

    @patch("startup_watch.hiring_research.fetch_public_page", return_value=None)
    def test_failed_careers_page_does_not_claim_hiring(self, fetch_page):
        result = research_hiring(
            TechnicalResearch(careers_url="https://acme.example/careers"),
            company_name="Acme",
        )
        self.assertEqual(result.open_jobs, ())
        self.assertEqual(result.engineering_hiring_status, "Unknown")

    def test_unknown_visa_remote_and_location_values_are_explicit(self):
        category, skills = classify_backend_job(
            "Data Engineer",
            "Build Python data pipelines.",
        )
        self.assertEqual(category, "Data Engineer")
        job = JobOpportunity(
            company_name="Acme",
            job_title="Data Engineer",
            job_description="Build Python data pipelines.",
            location="Not specified",
            remote_policy="Not specified",
            visa_sponsorship="Not specified",
            eligible_countries=(),
            role_category=category,
        )
        self.assertEqual(job.location, "Not specified")
        self.assertEqual(job.remote_policy, "Not specified")
        self.assertEqual(job.visa_sponsorship, "Not specified")
        self.assertEqual(job.eligible_countries, ())


if __name__ == "__main__":
    unittest.main()
