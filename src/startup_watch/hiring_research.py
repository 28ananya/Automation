import hashlib
import html
import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import replace
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .models import JobOpportunity
from .product_research import fetch_public_page

LOGGER = logging.getLogger(__name__)

ROLE_RULES = (
    ("Python Engineer", (r"\bpython engineer\b", r"\bpython developer\b")),
    ("Data Engineer", (r"\bdata engineer\b", r"\banalytics engineer\b")),
    ("AI/ML Infrastructure Engineer", (
        r"\bml infrastructure\b", r"\bmachine learning engineer\b",
        r"\bai infrastructure\b", r"\bm lops engineer\b", r"\bmlops engineer\b",
    )),
    ("Infrastructure Engineer", (r"\binfrastructure engineer\b", r"\bsre\b", r"\bsite reliability engineer\b")),
    ("Platform Engineer", (r"\bplatform engineer\b", r"\bdevops engineer\b")),
    ("Backend Engineer", (r"\bbackend engineer\b", r"\bback-end engineer\b", r"\bserver engineer\b")),
    ("Software Engineer", (r"\bsoftware engineer\b", r"\bengineer(?:ing)? -?\s*(?:backend|server|platform)\b")),
    ("Founding Engineer", (r"\bfounding engineer\b", r"\bfounding software engineer\b")),
    ("Full-stack Engineer", (r"\bfull[- ]stack engineer\b", r"\bfull stack developer\b")),
)

SKILL_RULES = (
    ("Python", r"\bpython\b"),
    ("FastAPI", r"\bfastapi\b"),
    ("Django", r"\bdjango\b"),
    ("PostgreSQL", r"\b(?:postgres(?:ql)?|postgre)\b"),
    ("Redis", r"\bredis\b"),
    ("Kafka", r"\bkafka\b"),
    ("Distributed systems", r"\bdistributed systems?\b"),
    ("APIs", r"\b(?:rest|graphql|api)\b"),
    ("Cloud infrastructure", r"\b(?:aws|gcp|google cloud|azure|cloud infrastructure|kubernetes)\b"),
    ("Data pipelines", r"\b(?:data pipeline|etl|stream processing)\b"),
)

UNRELATED_TITLE = re.compile(
    r"\b(?:sales|marketing|account executive|customer success|product manager|"
    r"product marketing|designer|recruiter|human resources|finance|legal|"
    r"customer support|support specialist|content)\b",
    re.IGNORECASE,
)


class _ScriptParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_job_script = False
        self.script_parts = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script":
            attributes = dict(attrs)
            if attributes.get("type", "").casefold() == "application/ld+json":
                self.in_job_script = True
                self.script_parts = []

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.in_job_script:
            self.scripts.append("".join(self.script_parts))
            self.in_job_script = False
            self.script_parts = []

    def handle_data(self, data):
        if self.in_job_script:
            self.script_parts.append(data)


def canonical_application_url(url):
    if not url:
        return ""
    url = html.unescape(url).strip()
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return ""
    query = [
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_")
    ]
    return urlunsplit((
        parts.scheme.lower(),
        parts.netloc.lower(),
        parts.path.rstrip("/") or "/",
        urlencode(query),
        "",
    ))


def stable_job_id(job_url, company_name="", job_title=""):
    canonical = canonical_application_url(job_url)
    identity = canonical or f"{company_name.casefold()}|{job_title.casefold()}".strip("|")
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]


def deduplicate_jobs(jobs):
    deduplicated = {}
    for job in jobs:
        job_id = job.stable_job_id or stable_job_id(job.job_url, job.company_name, job.job_title)
        job = replace(job, stable_job_id=job_id)
        existing = deduplicated.get(job_id)
        if existing:
            combined_sources = tuple(dict.fromkeys((*existing.required_skills, *job.required_skills)))
            existing = replace(existing, required_skills=combined_sources)
        deduplicated[job_id] = existing or job
    return tuple(deduplicated.values())


def fetch_public_json(url, timeout=15):
    request = urllib.request.Request(url, headers={"User-Agent": "startup-watch/1.0 (public job discovery)"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            if "json" not in content_type.casefold():
                return None
            return json.loads(response.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError):
        LOGGER.warning("Unable to fetch public jobs JSON: %s", url)
        return None


def classify_backend_job(title, description=""):
    text = f"{title or ''} {description or ''}".casefold()
    if not title or UNRELATED_TITLE.search(title):
        return "Unknown", ()
    for category, patterns in ROLE_RULES:
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns):
            skills = tuple(
                skill for skill, pattern in SKILL_RULES
                if re.search(pattern, text, re.IGNORECASE)
            )
            return category, skills
    return "Unknown", ()


def _date_only(value):
    if not value:
        return None
    try:
        if isinstance(value, (int, float)):
            return None
        return date.fromisoformat(str(value).strip()[:10]).isoformat()
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date().isoformat()
        except (TypeError, ValueError):
            return None


def _text(value):
    if isinstance(value, str):
        return re.sub(r"\s+", " ", html.unescape(value)).strip()
    if isinstance(value, dict):
        return _text(value.get("name") or value.get("value") or "")
    if isinstance(value, list):
        return ", ".join(filter(None, (_text(item) for item in value)))
    return ""


def _location_text(value):
    if isinstance(value, dict):
        parts = []
        for key in ("name", "addressLocality", "addressRegion", "addressCountry"):
            item = value.get(key)
            if isinstance(item, dict):
                item = item.get("name") or item.get("addressCountry")
            if item:
                parts.append(str(item))
        address = value.get("address")
        if isinstance(address, dict):
            parts.extend(filter(None, (
                str(address.get("addressLocality", "")),
                str(address.get("addressRegion", "")),
                str(address.get("addressCountry", "") or "")
            )))
        return ", ".join(dict.fromkeys(part for part in parts if part))
    return _text(value)


def extract_location(title="", description="", location=None):
    combined = f"{title} {description}"
    if location:
        combined = f"{location} {combined}"
    return _location_text(location) if location else (_text(combined)[:200] if re.search(r"\b(?:location|office|based)\b", combined, re.I) else "Not specified")


def extract_remote_policy(location="", description=""):
    text = f"{location} {description}".casefold()
    if re.search(r"\b(?:fully remote|100% remote|remote -|remote/|remote only)\b", text):
        return "Remote"
    if re.search(r"\b(?:remote|work from home|distributed)\b", text):
        return "Remote"
    if re.search(r"\b(?:hybrid)\b", text):
        return "Hybrid"
    if re.search(r"\b(?:onsite|on-site|office-based)\b", text):
        return "Onsite"
    return "Not specified"


def extract_visa_status(description="", location=""):
    text = f"{location} {description}".casefold()
    if re.search(r"\b(?:will not sponsor|do not sponsor|cannot sponsor|no sponsorship)\b", text):
        return "Not confirmed"
    if re.search(r"\b(?:visa sponsorship(?: available)?|sponsor(?:ship)? (?:work )?visas?|work authori[sz]ation sponsorship)\b", text):
        return "Confirmed"
    return "Not specified"


def extract_work_authorization(description="", location=""):
    text = f"{location} {description}".casefold()
    if re.search(r"\b(?:authorized to work|legally authorized|work authorization required|eligible to work)\b", text):
        return "Confirmed"
    if re.search(r"\b(?:not specified|unclear)\b", text):
        return "Not specified"
    return "Not specified"


def extract_explicit_eligible_countries(description="", location=""):
    text = f"{location} {description}"
    match = re.search(
        r"\b(?:eligible countries|employment countries|work location[s]?|we hire in)\s*[:\-]\s*([^.|\n]{3,180})",
        text,
        re.I,
    )
    if not match:
        return ()
    values = re.split(r"[,;/]|(?: and )", match.group(1), flags=re.I)
    return tuple(dict.fromkeys(_text(value).strip(" .") for value in values if _text(value).strip(" .")))


def extract_timezone_restriction(description="", location=""):
    text = f"{location} {description}"
    match = re.search(
        r"\b(?:timezone|time-zone|time zone|utc[+-]?\d*)[^.]{0,100}",
        text,
        re.I,
    )
    return _text(match.group(0)) if match else "Not specified"


def extract_seniority(title, description=""):
    text = f"{title} {description}".casefold()
    if re.search(r"\b(?:staff|principal|distinguished)\b", text):
        return "Staff/Principal"
    if re.search(r"\b(?:senior|sr\.?)\b", text):
        return "Senior"
    if re.search(r"\b(?:lead|manager|head of)\b", text):
        return "Lead/Manager"
    if re.search(r"\b(?:junior|associate|entry[- ]level|graduate)\b", text):
        return "Junior"
    if re.search(r"\bfounding\b", text):
        return "Founding"
    return "Not specified"


def extract_employment_type(description="", values=None):
    text = f"{description} {' '.join(values or ())}".casefold()
    if re.search(r"\b(?:part[- ]time|contract|contractor|freelance)\b", text):
        return "Contract"
    if re.search(r"\b(?:internship|intern)\b", text):
        return "Internship"
    if re.search(r"\b(?:full[- ]time|permanent)\b", text):
        return "Full-time"
    return "Not specified"


def _build_job(company_name, title, description, url, department, location, employment_type,
               publication_date, source_url, discovered_at, hq_country="Unknown"):
    role_category, skills = classify_backend_job(title, description)
    if role_category == "Unknown":
        return None
    location = _location_text(location) if location else "Not specified"
    return JobOpportunity(
        company_name=company_name,
        job_title=_text(title) or "Unknown",
        job_description=_text(description)[:5000],
        job_url=canonical_application_url(url),
        department=_text(department) or "Unknown",
        location=location or "Not specified",
        remote_policy=extract_remote_policy(location, description),
        employment_type=employment_type or extract_employment_type(description),
        seniority_level=extract_seniority(title, description),
        required_skills=skills,
        publication_date=_date_only(publication_date),
        date_discovered=discovered_at,
        source_url=source_url,
        verification_status="Confirmed",
        hq_country=hq_country,
        eligible_countries=extract_explicit_eligible_countries(description, location),
        visa_sponsorship=extract_visa_status(description, location),
        work_authorization=extract_work_authorization(description, location),
        timezone_restrictions=extract_timezone_restriction(description, location),
        role_category=role_category,
        stable_job_id=stable_job_id(url, company_name, title),
    )


def _json_ld_jobs(page, company_name, careers_url, discovered_at, hq_country):
    parser = _ScriptParser()
    parser.feed(html.unescape(page or ""))
    jobs = []
    for raw in parser.scripts:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        nodes = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            nodes = data["@graph"]
        for node in nodes:
            if not isinstance(node, dict):
                continue
            types = node.get("@type", ())
            types = [types] if isinstance(types, str) else types
            if not any(str(value).casefold().endswith("jobposting") for value in types):
                continue
            valid_through = _date_only(node.get("validThrough"))
            if valid_through and valid_through < date.today().isoformat():
                continue
            url = node.get("url") or node.get("@id") or careers_url
            location = _location_text(node.get("jobLocation"))
            job = _build_job(
                company_name,
                node.get("title"),
                node.get("description"),
                url,
                node.get("occupationalCategory"),
                location,
                _text(node.get("employmentType")) or "Not specified",
                node.get("datePosted"),
                careers_url,
                discovered_at,
                hq_country,
            )
            if job:
                jobs.append(job)
    return jobs


def _greenhouse_jobs(page, company_name, careers_url, discovered_at, hq_country):
    token_match = re.search(
        r"(?:boards\.greenhouse\.io/|job-boards\.greenhouse\.io/|greenhouse\.io/embed/job_board/js\?for=)"
        r"([A-Za-z0-9_-]+)",
        page or "",
        re.I,
    )
    if not token_match:
        return []
    token = token_match.group(1)
    payload = fetch_public_json(
        f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
    )
    if not isinstance(payload, dict):
        return []
    jobs = []
    for item in payload.get("jobs", []) or []:
        location = _text(item.get("location")) if isinstance(item.get("location"), dict) else str(item.get("location") or "Not specified")
        departments = item.get("departments", []) or []
        department = ", ".join(
            str(department.get("name")) for department in departments
            if isinstance(department, dict) and department.get("name")
        ) or "Unknown"
        job = _build_job(
            company_name,
            item.get("title"),
            item.get("content"),
            item.get("absolute_url") or careers_url,
            department,
            location,
            "Full-time",
            item.get("updated_at"),
            item.get("absolute_url") or careers_url,
            discovered_at,
            hq_country,
        )
        if job:
            jobs.append(job)
    return jobs


def _lever_jobs(company_token, company_name, careers_url, discovered_at, hq_country):
    payload = fetch_public_json(
        f"https://api.lever.co/v0/postings/{company_token}?mode=json"
    )
    if not isinstance(payload, list):
        return []
    jobs = []
    for item in payload:
        if item.get("hidden") or item.get("state") == "closed":
            continue
        description = " ".join(filter(None, (
            item.get("descriptionPlain"),
            item.get("description"),
            item.get("additional"),
        )))
        categories = item.get("categories") or {}
        location = categories.get("location") or "Not specified"
        department = categories.get("department") or "Unknown"
        job = _build_job(
            company_name,
            item.get("text"),
            description,
            item.get("hostedUrl") or item.get("applyUrl") or careers_url,
            department,
            location,
            categories.get("commitment") or "Not specified",
            item.get("createdAt"),
            item.get("hostedUrl") or item.get("applyUrl") or careers_url,
            discovered_at,
            hq_country,
        )
        if job:
            jobs.append(job)
    return jobs


def _ashby_jobs(company_token, company_name, careers_url, discovered_at, hq_country):
    payload = fetch_public_json(
        f"https://api.ashbyhq.com/posting-api/job-board/{company_token}"
    )
    if not isinstance(payload, dict):
        return []
    jobs = []
    for item in payload.get("jobs", []) or []:
        if item.get("isArchived") or item.get("isClosed"):
            continue
        location = item.get("location") or item.get("address") or "Not specified"
        description = item.get("descriptionPlain") or item.get("descriptionHtml") or ""
        job = _build_job(
            company_name,
            item.get("title"),
            description,
            item.get("jobUrl") or item.get("applyUrl") or careers_url,
            item.get("department") or "Unknown",
            location,
            item.get("employmentType") or "Not specified",
            item.get("publishedAt"),
            item.get("jobUrl") or item.get("applyUrl") or careers_url,
            discovered_at,
            hq_country,
        )
        if job:
            jobs.append(job)
    return jobs


def research_hiring(research, company_name=None, hq_country=None, discovered_at=None):
    if not research.careers_url:
        return replace(
            research,
            engineering_hiring_status="Unknown",
            backend_roles_found=None,
            open_jobs=(),
        )
    discovered_at = discovered_at or datetime.now(timezone.utc).isoformat()
    company_name = company_name or ""
    hq_country = hq_country or "Unknown"
    page = fetch_public_page(research.careers_url)
    if not page:
        LOGGER.warning("Unable to fetch careers page for %s: %s", company_name, research.careers_url)
        return replace(research, engineering_hiring_status="Unknown", open_jobs=())

    jobs = _json_ld_jobs(page, company_name, research.careers_url, discovered_at, hq_country)
    jobs.extend(_greenhouse_jobs(page, company_name, research.careers_url, discovered_at, hq_country))

    lever_match = re.search(
        r"(?:jobs\.lever\.co|api\.lever\.co/v0/postings)/([A-Za-z0-9_-]+)",
        f"{page}\n{research.careers_url}",
        re.I,
    )
    if lever_match:
        jobs.extend(_lever_jobs(lever_match.group(1), company_name, research.careers_url, discovered_at, hq_country))

    ashby_match = re.search(
        r"(?:jobs\.ashbyhq\.com|api\.ashbyhq\.com/posting-api/job-board)/([A-Za-z0-9_-]+)",
        f"{page}\n{research.careers_url}",
        re.I,
    )
    if ashby_match:
        jobs.extend(_ashby_jobs(ashby_match.group(1), company_name, research.careers_url, discovered_at, hq_country))

    jobs = deduplicate_jobs(jobs)
    role_names = tuple(dict.fromkeys(job.role_category for job in jobs))
    status = "Confirmed" if jobs else "No open software engineering positions found"
    sources = tuple(dict.fromkeys((*research.research_sources, research.careers_url)))
    for job in jobs:
        sources = tuple(dict.fromkeys((*sources, job.source_url)))
    return replace(
        research,
        engineering_hiring_status=status,
        backend_roles_found=", ".join(role_names) if role_names else None,
        open_jobs=jobs,
        research_sources=sources,
    )
