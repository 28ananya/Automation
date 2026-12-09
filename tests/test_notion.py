import unittest

from startup_watch.models import StartupUpdate
from startup_watch.notion import upsert_update
from startup_watch.notion import discovery_properties
from startup_watch.models import JobOpportunity, TechnicalResearch
from startup_watch.notion import job_opportunity_properties, upsert_job


def sample_update(source_url="https://news.example/acme"):
    return StartupUpdate(
        company="Acme",
        domain="acme.example",
        funding_round="Series A",
        funding_amount="$12 million",
        funding_date="2024-12-03",
        investors=None,
        summary="Acme announced its Series A.",
        source_url=source_url,
    )


class FakeNotion:
    def __init__(self, existing=None):
        self.existing = existing
        self.created = []
        self.updated = []

    def find(self, domain, company):
        return self.existing

    def create(self, properties):
        self.created.append(properties)

    def update(self, page_id, properties):
        self.updated.append((page_id, properties))


class NotionUpsertTests(unittest.TestCase):
    def test_creates_a_row_with_domain_and_linked_source(self):
        client = FakeNotion()

        result = upsert_update(client, sample_update(), "2024-12-04T00:00:00+00:00")

        self.assertEqual(result, "created")
        props = client.created[0]
        self.assertEqual(set(props), {
            "Company", "Domain", "Latest Funding Round", "Funding Amount",
            "Funding Date", "Investors", "Latest Update", "Source Links", "Last Checked",
        })
        self.assertNotIn("Status", props)
        self.assertEqual(props["Domain"]["url"], "https://acme.example")
        self.assertEqual(props["Funding Date"]["date"]["start"], "2024-12-03")
        self.assertEqual(props["Source Links"]["rich_text"][0]["text"]["link"]["url"], "https://news.example/acme")

    def test_updates_existing_row_and_retains_prior_source_links(self):
        existing = {
            "id": "page-123",
            "properties": {
                "Source Links": {"rich_text": [{"plain_text": "https://old.example/story"}]},
                "Latest Funding Round": {"rich_text": [{"plain_text": "Seed"}]},
                "Funding Amount": {"rich_text": [{"plain_text": "$2 million"}]},
                "Investors": {"rich_text": [{"plain_text": "Old Investor"}]},
            },
        }
        client = FakeNotion(existing)

        result = upsert_update(client, sample_update("https://new.example/story"), "2024-12-04T00:00:00+00:00")

        self.assertEqual(result, "updated")
        self.assertEqual(client.updated[0][0], "page-123")
        links = client.updated[0][1]["Source Links"]["rich_text"]
        self.assertEqual([link["text"]["content"] for link in links], [
            "https://old.example/story",
            "https://new.example/story",
        ])

    def test_builds_discovery_properties_without_inventing_missing_research(self):
        update = sample_update()
        research = TechnicalResearch(research_sources=("https://acme.example",))
        props = discovery_properties(
            update,
            ["API platforms and developer tools"],
            72,
            "Good candidate",
            research,
            "2026-12-09T09:43:53+00:00",
        )
        self.assertEqual(props["Company name"]["title"][0]["text"]["content"], "Acme")
        self.assertEqual(props["Headquarters country"]["rich_text"][0]["text"]["content"], "Unknown")
        self.assertEqual(props["Opportunity score"]["number"], 72)
        self.assertEqual(props["Product category"]["multi_select"][0]["name"], "API platforms and developer tools")


class FakeJobNotion:
    def __init__(self, existing=None):
        self.existing = existing
        self.created = []
        self.updated = []

    def find_job(self, stable_job_id, job_url):
        return self.existing

    def create(self, properties):
        self.created.append(properties)
        return {"id": "job-page-new"}

    def update(self, page_id, properties):
        self.updated.append((page_id, properties))


class JobNotionUpsertTests(unittest.TestCase):
    def job(self, **changes):
        values = dict(
            company_name="Acme",
            job_title="Backend Engineer",
            job_description="Build Python APIs with PostgreSQL.",
            job_url="https://jobs.example/acme/backend",
            department="Engineering",
            location="Berlin, Germany",
            remote_policy="Remote",
            employment_type="Full-time",
            seniority_level="Senior",
            required_skills=("Python", "PostgreSQL"),
            publication_date="2026-12-01",
            date_discovered="2026-12-09T10:00:00+00:00",
            source_url="https://jobs.example/acme/backend",
            verification_status="Confirmed",
            hq_country="Germany",
            eligible_countries=("Germany",),
            visa_sponsorship="Not specified",
            work_authorization="Not specified",
            timezone_restrictions="UTC+1",
            role_category="Backend Engineer",
            stable_job_id="stable-acme-backend",
        )
        values.update(changes)
        return JobOpportunity(**values)

    def test_creates_job_opportunity_row(self):
        client = FakeJobNotion()

        result, page_id = upsert_job(
            client,
            self.job(),
            "company-page-123",
            "2026-12-09T10:00:00+00:00",
        )

        self.assertEqual(result, "created")
        self.assertEqual(page_id, "job-page-new")
        props = client.created[0]
        self.assertEqual(props["Stable Job ID"]["rich_text"][0]["text"]["content"], "stable-acme-backend")
        self.assertEqual(props["Job URL"]["url"], "https://jobs.example/acme/backend")
        self.assertEqual(props["Company relation"]["relation"][0]["id"], "company-page-123")

    def test_updates_existing_job_instead_of_creating_duplicate(self):
        existing = {
            "id": "job-page-existing",
            "properties": {
                "Department": {"rich_text": [{"plain_text": "Engineering"}]},
                "Visa sponsorship": {"rich_text": [{"plain_text": "Confirmed"}]},
            },
        }
        client = FakeJobNotion(existing)

        result, page_id = upsert_job(
            client,
            self.job(visa_sponsorship="Not specified"),
            "company-page-123",
            "2026-12-09T10:00:00+00:00",
        )

        self.assertEqual(result, "updated")
        self.assertEqual(page_id, "job-page-existing")
        props = client.updated[0][1]
        self.assertEqual(props["Visa sponsorship"]["rich_text"][0]["text"]["content"], "Confirmed")

    def test_unknown_job_fields_are_explicit(self):
        props = job_opportunity_properties(
            self.job(location="Not specified", remote_policy="Not specified", eligible_countries=()),
            "company-page-123",
            "2026-12-09T10:00:00+00:00",
        )
        self.assertEqual(props["Location"]["rich_text"][0]["text"]["content"], "Not specified")
        self.assertEqual(props["Remote policy"]["rich_text"][0]["text"]["content"], "Not specified")
        self.assertEqual(
            props["Eligible employment countries"]["rich_text"][0]["text"]["content"],
            "Not confirmed",
        )


if __name__ == "__main__":
    unittest.main()
