import json
import os
import urllib.error
import urllib.request

API_BASE = "https://api.notion.com/v1"
API_VERSION = "2022-06-28"


def _rich_text(value):
    return [{"type": "text", "text": {"content": value}}] if value else []


def _text_from_property(properties, name):
    value = properties.get(name, {})
    return "".join(item.get("plain_text", item.get("text", {}).get("content", "")) for item in value.get("rich_text", []))


def _existing_property_text(properties, name):
    value = properties.get(name, {})
    if value.get("rich_text"):
        return _text_from_property(properties, name)
    if value.get("title"):
        return "".join(
            item.get("plain_text", item.get("text", {}).get("content", ""))
            for item in value["title"]
        )
    if value.get("select"):
        return value["select"].get("name")
    return None


def _existing_sources(properties):
    value = properties.get("Source Links") or properties.get("Source links") or {}
    sources = []
    for item in value.get("rich_text", []):
        text = item.get("plain_text") or item.get("text", {}).get("content", "")
        if text:
            sources.append(text)
    return sources


class NotionClient:
    def __init__(self, token, database_id):
        if not token or not database_id:
            raise ValueError("NOTION_TOKEN and NOTION_DATABASE_ID are required")
        self.token = token
        self.database_id = database_id

    @classmethod
    def from_environment(cls):
        return cls(os.environ.get("NOTION_TOKEN"), os.environ.get("NOTION_DATABASE_ID"))

    def _request(self, method, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"{API_BASE}{path}",
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Notion-Version": API_VERSION,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Notion API {method} {path} failed ({error.code}): {detail}") from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"Notion API {method} {path} failed: {error}") from error

    def find(self, domain, company):
        filters = []
        if domain:
            filters.append({"property": "Domain", "url": {"equals": f"https://{domain}"}})
        filters.append({"property": "Company", "title": {"equals": company}})
        for filter_value in filters:
            results = self._query(filter_value)
            if len(results) > 1:
                raise RuntimeError(f"Multiple Notion rows match startup {company!r}; resolve duplicates before retrying")
            if results:
                return results[0]
        return None

    def find_discovery(self, domain, company):
        filters = []
        if domain:
            filters.append({"property": "Official domain", "url": {"equals": f"https://{domain}"}})
        filters.append({"property": "Company name", "title": {"equals": company}})
        for filter_value in filters:
            results = self._query(filter_value)
            if len(results) > 1:
                raise RuntimeError(f"Multiple Notion rows match startup {company!r}; resolve duplicates before retrying")
            if results:
                return results[0]
        return None

    def find_job(self, stable_job_id, job_url):
        filters = []
        if stable_job_id:
            filters.append({
                "property": "Stable Job ID",
                "rich_text": {"equals": stable_job_id},
            })
        if job_url:
            filters.append({
                "property": "Job URL",
                "url": {"equals": job_url},
            })
        for filter_value in filters:
            results = self._query(filter_value)
            if len(results) > 1:
                raise RuntimeError(
                    f"Multiple Notion job rows match stable ID {stable_job_id!r}; "
                    "resolve duplicates before retrying"
                )
            if results:
                return results[0]
        return None

    def _query(self, filter_value):
        results = []
        cursor = None
        while True:
            body = {"filter": filter_value, "page_size": 100}
            if cursor:
                body["start_cursor"] = cursor
            response = self._request("POST", f"/databases/{self.database_id}/query", body)
            results.extend(response.get("results", []))
            if not response.get("has_more"):
                return results
            cursor = response.get("next_cursor")
            if not cursor:
                raise RuntimeError("Notion query returned has_more without a next_cursor")

    def create(self, properties):
        return self._request(
            "POST",
            "/pages",
            {"parent": {"database_id": self.database_id}, "properties": properties},
        )

    def update(self, page_id, properties):
        return self._request("PATCH", f"/pages/{page_id}", {"properties": properties})


def _source_property(links):
    if len(links) > 100:
        raise ValueError("Notion Source Links supports at most 100 retained source links")
    return {
        "rich_text": [
            {"type": "text", "text": {"content": url, "link": {"url": url}}}
            for url in links
        ]
    }


def _properties(update, checked_at, existing=None):
    existing = existing or {}
    old_properties = existing.get("properties", {})
    links = list(dict.fromkeys([*_existing_sources(old_properties), update.source_url]))
    old_funding_round = _text_from_property(old_properties, "Latest Funding Round")
    old_amount = _text_from_property(old_properties, "Funding Amount")
    old_investors = _text_from_property(old_properties, "Investors")
    old_summary = _text_from_property(old_properties, "Latest Update")
    old_domain = old_properties.get("Domain", {}).get("url")
    old_funding_date = old_properties.get("Funding Date", {}).get("date", {})
    return {
        "Company": {"title": [{"type": "text", "text": {"content": update.company}}]},
        "Domain": {"url": f"https://{update.domain}" if update.domain else old_domain},
        "Latest Funding Round": {"rich_text": _rich_text(update.funding_round or old_funding_round)},
        "Funding Amount": {"rich_text": _rich_text(update.funding_amount or old_amount)},
        "Funding Date": {"date": {"start": update.funding_date} if update.funding_date else old_funding_date or None},
        "Investors": {"rich_text": _rich_text(update.investors or old_investors)},
        "Latest Update": {"rich_text": _rich_text(update.summary or old_summary)},
        "Source Links": _source_property(links),
        "Last Checked": {"date": {"start": checked_at}},
    }


def upsert_update(client, update, checked_at):
    existing = client.find(update.domain, update.company)
    properties = _properties(update, checked_at, existing)
    if existing:
        client.update(existing["id"], properties)
        return "updated"
    client.create(properties)
    return "created"


def _simple_text(value):
    return {"rich_text": _rich_text(str(value))} if value else {"rich_text": []}


def _multi_select(values):
    return {"multi_select": [{"name": value} for value in values]}


def discovery_properties(update, categories, score, priority, research, now, existing=None):
    existing = existing or {}
    old_properties = existing.get("properties", {})
    links = list(dict.fromkeys([
        *_existing_sources(old_properties),
        update.source_url,
        *research.research_sources,
    ]))
    domain = update.domain
    country = update.headquarters_country or "Unknown"
    return {
        "Company name": {"title": [{"type": "text", "text": {"content": update.company}}]},
        "Official domain": {"url": f"https://{domain}" if domain else None},
        "Headquarters country": _simple_text(country),
        "Funding stage": _simple_text(update.funding_round),
        "Funding amount": _simple_text(update.funding_amount),
        "Funding currency": _simple_text(update.funding_currency),
        "Funding date": {"date": {"start": update.funding_date} if update.funding_date else None},
        "Investors": _simple_text(update.investors),
        "Funding verification status": _simple_text(update.funding_verification_status),
        "Source links": _source_property(links),
        "Product category": _multi_select(categories),
        "Product description": _simple_text(update.summary),
        "Product URL": {"url": f"https://{domain}" if domain else None},
        "Opportunity score": {"number": score},
        "Priority": _simple_text(priority),
        "Discovery date": {"date": {"start": now[:10]}},
        "Last researched date": {"date": {"start": now[:10]}},
    }


def technical_properties(research, company_page_id):
    sources = list(research.research_sources)
    return {
        "Company relation": {"relation": [{"id": company_page_id}]},
        "API documentation URL": {"url": research.api_documentation_url},
        "Developer documentation URL": {"url": research.developer_documentation_url},
        "GitHub URL": {"url": research.github_url},
        "Technology stack": _simple_text(research.technology_stack),
        "API available": _simple_text(research.api_available),
        "Sandbox available": _simple_text(research.sandbox_available),
        "Free trial available": _simple_text(research.free_trial_available),
        "SDK availability": _simple_text(research.sdk_available),
        "Backend complexity": _simple_text(research.backend_complexity),
        "Engineering hiring status": _simple_text(research.engineering_hiring_status),
        "Careers URL": {"url": research.careers_url},
        "Backend roles found": _simple_text(research.backend_roles_found),
        "Research notes": _simple_text(research.research_notes),
        "Research sources": _source_property(sources),
    }


def upsert_discovery(client, update, categories, score, priority, research, now):
    existing = client.find_discovery(update.domain, update.company)
    properties = discovery_properties(update, categories, score, priority, research, now, existing)
    if existing:
        client.update(existing["id"], properties)
        return "updated", existing["id"]
    page = client.create(properties)
    return "created", page["id"]


def upsert_technical(client, research, company_page_id):
    properties = technical_properties(research, company_page_id)
    page = client.create(properties)
    return page["id"]


def testing_properties(research, company_page_id, test_name, test_date, product_url=None):
    return {
        "Company relation": {"relation": [{"id": company_page_id}]},
        "Product URL": {"url": product_url},
        "Feature tested": _simple_text(test_name),
        "Test date": {"date": {"start": test_date[:10]}},
        "Test category": _simple_text("Suggested manual testing checklist"),
        "Issue title": _simple_text(None),
        "Severity": _simple_text("Unknown"),
        "Reproduction steps": _simple_text(None),
        "Expected result": _simple_text(None),
        "Actual result": _simple_text(None),
        "Evidence URL": {"url": None},
        "GitHub issue or PR": {"url": None},
        "Outreach status": _simple_text("Not started"),
        "Follow-up date": {"date": None},
    }


def upsert_testing_plan(client, research, company_page_id, test_names, test_date, product_url=None):
    created = 0
    for test_name in test_names:
        client.create(testing_properties(research, company_page_id, test_name, test_date, product_url))
        created += 1
    return created


def job_opportunity_properties(job, company_page_id, now, existing=None):
    existing = existing or {}
    old_properties = existing.get("properties", {})

    def preserved(name, new_value):
        if new_value not in (None, "", "Unknown", "Not specified", "Not confirmed"):
            return new_value
        old_value = _existing_property_text(old_properties, name)
        return old_value if old_value not in (None, "", "Unknown", "Not specified") else new_value

    eligible_countries = job.eligible_countries
    return {
        "Company name": {"title": [{"type": "text", "text": {"content": job.company_name}}]},
        "Company relation": {"relation": [{"id": company_page_id}]},
        "Job title": _simple_text(job.job_title),
        "Job description": _simple_text(job.job_description),
        "Job URL": {"url": job.job_url or None},
        "Department": _simple_text(preserved("Department", job.department)),
        "Location": _simple_text(preserved("Location", job.location)),
        "Remote policy": _simple_text(preserved("Remote policy", job.remote_policy)),
        "Employment type": _simple_text(preserved("Employment type", job.employment_type)),
        "Seniority level": _simple_text(preserved("Seniority level", job.seniority_level)),
        "Required technical skills": _multi_select(job.required_skills),
        "Publication date": {
            "date": {"start": job.publication_date} if job.publication_date else None
        },
        "Date discovered": {
            "date": {"start": (job.date_discovered or now)[:10]}
        },
        "Source URL": {"url": job.source_url or job.job_url or None},
        "Verification status": _simple_text(preserved("Verification status", job.verification_status)),
        "Company HQ country": _simple_text(preserved("Company HQ country", job.hq_country)),
        "Eligible employment countries": _simple_text(
            preserved("Eligible employment countries", ", ".join(eligible_countries) if eligible_countries else "Not confirmed")
        ),
        "Visa sponsorship": _simple_text(preserved("Visa sponsorship", job.visa_sponsorship)),
        "Work authorization": _simple_text(preserved("Work authorization", job.work_authorization)),
        "Time-zone restrictions": _simple_text(preserved("Time-zone restrictions", job.timezone_restrictions)),
        "Role category": _simple_text(preserved("Role category", job.role_category)),
        "Stable Job ID": _simple_text(job.stable_job_id),
    }


def upsert_job(client, job, company_page_id, now):
    existing = client.find_job(job.stable_job_id, job.job_url)
    properties = job_opportunity_properties(job, company_page_id, now, existing)
    if existing:
        client.update(existing["id"], properties)
        return "updated", existing["id"]
    page = client.create(properties)
    return "created", page["id"]


def upsert_jobs(client, jobs, company_page_id, now):
    created = 0
    updated = 0
    for job in jobs:
        result, _ = upsert_job(client, job, company_page_id, now)
        if result == "created":
            created += 1
        else:
            updated += 1
    return created, updated
