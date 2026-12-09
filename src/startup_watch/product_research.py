import html
import re
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from .models import TechnicalResearch


class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.text_parts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            attrs = dict(attrs)
            href = attrs.get("href")
            if href:
                self.links.append((href, attrs.get("rel", "")))

    def handle_data(self, data):
        self.text_parts.append(data)


def fetch_public_page(url, timeout=15):
    request = urllib.request.Request(url, headers={"User-Agent": "startup-watch/1.0 (public research)"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            if "text/html" not in content_type and "application/xhtml" not in content_type:
                return None
            return response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
        return None


def research_company(domain):
    if not domain:
        return TechnicalResearch(research_notes="Official domain unavailable.")
    base_url = f"https://{domain}"
    page = fetch_public_page(base_url)
    if not page:
        return TechnicalResearch(research_notes="Official website could not be fetched.")

    parser = _LinkParser()
    parser.feed(html.unescape(page))
    text = re.sub(r"\s+", " ", " ".join(parser.text_parts)).strip()
    links = [(urljoin(base_url, href), rel) for href, rel in parser.links]
    text_lower = text.casefold()

    def find_url(pattern):
        for href, _ in links:
            host_path = href.casefold()
            if re.search(pattern, host_path):
                return href
        return None

    api_url = find_url(r"(?:/|\.)(api|developers?|docs)(?:/|\.|$)")
    developer_url = find_url(r"(?:/|\.)(developers?|developer-docs?|documentation)(?:/|\.|$)")
    github_url = find_url(r"github\.com/")
    careers_url = find_url(r"(?:careers?|jobs?|join-us)")
    sandbox = "Yes" if re.search(r"\bsandbox\b|\btest environment\b", text_lower) else "Unknown"
    free_trial = "Yes" if re.search(r"\bfree trial\b|\btry for free\b", text_lower) else "Unknown"
    sdk = "Yes" if re.search(r"\bSDK\b|\bsoftware development kit\b", text_lower) else "Unknown"
    api_available = "Yes" if api_url else "Unknown"

    sources = [base_url]
    for link in (api_url, developer_url, github_url, careers_url):
        if link:
            sources.append(link)
    return TechnicalResearch(
        api_documentation_url=api_url,
        developer_documentation_url=developer_url,
        github_url=github_url,
        technology_stack=None,
        api_available=api_available,
        sandbox_available=sandbox,
        free_trial_available=free_trial,
        sdk_available=sdk,
        engineering_hiring_status="Unknown",
        careers_url=careers_url,
        backend_roles_found=None,
        research_notes=text[:500] if text else "Official website returned no readable text.",
        research_sources=tuple(dict.fromkeys(sources)),
    )
