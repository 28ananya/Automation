import html
import json
import logging
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit

from .models import StartupUpdate

LOGGER = logging.getLogger(__name__)
DEFAULT_FEEDS = (
    {
        "name": "Y Combinator Blog",
        "url": "https://www.ycombinator.com/blog/feed.xml",
    },
    {
        "name": "TechCrunch Venture",
        "url": "https://techcrunch.com/category/venture/feed/",
    },
    {
        "name": "TechCrunch Funding",
        "url": "https://techcrunch.com/tag/funding/feed/",
    },
    {
        "name": "Crunchbase News",
        "url": "https://news.crunchbase.com/feed/",
    },
    {
        "name": "Sifted",
        "url": "https://sifted.eu/feed",
    },
    {
        "name": "Startup Daily",
        "url": "https://www.startupdaily.net/feed/",
    },
    {
        "name": "Inc42",
        "url": "https://inc42.com/feed/",
    },
    {
        "name": "ETtech",
        "url": "https://economictimes.indiatimes.com/tech/rssfeeds/13357270.cms",
    },
)
FUNDING_TERMS = re.compile(
    r"\b(fund(?:ing|raise|raises|raising)?|raised|raises|secures?|secured|"
    r"lands?|landed|nabs?|nabbed|closes?|closed|bags?|bagged|"
    r"pre-seed|seed round|series [a-f]|investment|invests|invested)\b",
    re.IGNORECASE,
)
MATERIAL_TERMS = re.compile(
    r"\b(acquir(?:e|es|ed)|merg(?:e|es|ed)|launch(?:es|ed)?|"
    r"expan(?:d|ds|ded|sion)|ipo|layoffs?|partnership|"
    r"appoint(?:s|ed)|shut(?:s|ting)? down)\b",
    re.IGNORECASE,
)
NON_STARTUP_HEADLINE = re.compile(
    r"\b(?:venture capital|venture fund|VC firm|backer|asset manager|"
    r"debut fund|fund to back|new fund to|"
    r"launch(?:es|ed)? (?:a|its|new) fund|"
    r"for (?:late|early|growth)[- ]stage startups)\b",
    re.IGNORECASE,
)
EVENT_VERBS = re.compile(
    r"\b(?:raises?|raised|secures?|secured|lands?|landed|nabs?|nabbed|"
    r"closes?|closed|bags?|bagged|announces?|announced|"
    r"acquires?|acquired|launches?|launched|expands?|expanded|"
    r"merges?|merged|appoints?|appointed|shuts?)\b",
    re.IGNORECASE,
)
ROUND_PATTERN = re.compile(
    r"\b(pre-seed|seed|series [a-f]|growth|debt|venture)\b",
    re.IGNORECASE,
)
AMOUNT_PATTERN = re.compile(
    r"(?:US\$|[$€£])\s?\d[\d,.]*(?:\s?(?:billion|million|thousand|bn|m|k))?",
    re.IGNORECASE,
)
URL_PATTERN = re.compile(r"""href=["'](https?://[^"'<> ]+)""", re.IGNORECASE)
INVESTOR_PATTERN = re.compile(
    r"\b(?:led by|backed by|with participation from|joined by)\s+([^.;]+)",
    re.IGNORECASE,
)
BLOCKED_DOMAINS = {
    "linkedin.com",
    "wellfound.com",
    "twitter.com",
    "x.com",
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "tiktok.com",
}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _plain_text(value):
    extractor = _TextExtractor()
    extractor.feed(html.unescape(value or ""))
    return re.sub(r"\s+", " ", " ".join(extractor.parts)).strip()


def _element_value(element, name):
    for child in element.iter():
        if child.tag.rsplit("}", 1)[-1].lower() == name.lower():
            if name.lower() == "link" and child.attrib.get("href"):
                return child.attrib["href"]
            return "".join(child.itertext()).strip()
    return ""


def _date(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
    return parsed.date().isoformat()


def _canonical_domain(value):
    if not value:
        return None
    candidate = value if "://" in value else f"https://{value}"
    host = urlsplit(candidate).hostname
    if not host:
        return None
    host = host.lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def _external_domain(content, feed_url):
    feed_domain = _canonical_domain(feed_url)
    for match in URL_PATTERN.finditer(html.unescape(content or "")):
        domain = _canonical_domain(match.group(1))
        if (
            domain
            and domain != feed_domain
            and not domain.endswith("." + (feed_domain or ""))
            and not any(domain == blocked or domain.endswith("." + blocked) for blocked in BLOCKED_DOMAINS)
        ):
            return domain
    return None


def _company_name(title):
    match = EVENT_VERBS.search(title)
    if match:
        name = title[: match.start()]
    elif ":" in title:
        name = title.split(":", 1)[0]
    else:
        return None
    name = re.sub(r"^(?:breaking|exclusive)\s*:\s*", "", name, flags=re.IGNORECASE)
    name = re.sub(
        r"^(?:the\s+)?(?:[\w-]+\s+){0,2}(?:startup|company|firm)\s+",
        "",
        name,
        flags=re.IGNORECASE,
    )
    name = name.strip(" \t-:|,.")
    if not name or len(name) > 100 or len(name.split()) > 10:
        return None
    return name


def _updates_from_xml(xml_data, feed):
    root = ET.fromstring(xml_data)
    entries = [
        node for node in root.iter()
        if node.tag.rsplit("}", 1)[-1].lower() in {"item", "entry"}
    ]
    updates = []
    for entry in entries:
        title = _element_value(entry, "title")
        summary_parts = []
        for child in entry.iter():
            if child.tag.rsplit("}", 1)[-1].lower() in {"description", "summary", "encoded", "content"}:
                text = "".join(child.itertext()).strip()
                if text and text not in summary_parts:
                    summary_parts.append(text)
        summary_html = " ".join(summary_parts)
        summary = _plain_text(summary_html)
        searchable = f"{title} {summary}"
        if not title or not (FUNDING_TERMS.search(searchable) or MATERIAL_TERMS.search(searchable)):
            continue
        if NON_STARTUP_HEADLINE.search(title):
            continue
        company = _company_name(title)
        if not company:
            LOGGER.debug("Ignoring feed item without a recognizable company name: %s", title)
            continue
        url = _element_value(entry, "link")
        if not url:
            LOGGER.debug("Ignoring feed item without a source URL: %s", title)
            continue
        round_match = ROUND_PATTERN.search(searchable)
        amount_match = AMOUNT_PATTERN.search(searchable)
        investor_match = INVESTOR_PATTERN.search(summary)
        updates.append(
            StartupUpdate(
                company=company,
                domain=_external_domain(summary_html, feed["url"]),
                funding_round=round_match.group(1) if round_match else None,
                funding_amount=amount_match.group(0) if amount_match else None,
                funding_date=_date(_element_value(entry, "pubDate") or _element_value(entry, "published") or _element_value(entry, "updated")),
                investors=investor_match.group(1).strip()[:250] if investor_match else None,
                summary=summary[:1000],
                source_url=url,
            )
        )
    return updates


def _domain_overrides():
    raw = os.environ.get("STARTUP_WATCH_COMPANY_DOMAINS", "")
    if not raw:
        return {}
    try:
        values = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError("STARTUP_WATCH_COMPANY_DOMAINS must be a JSON object") from error
    if not isinstance(values, dict):
        raise ValueError("STARTUP_WATCH_COMPANY_DOMAINS must be a JSON object")
    if any(not isinstance(name, str) or not isinstance(domain, str) for name, domain in values.items()):
        raise ValueError("Company domain mappings must use string names and domains")
    normalized = {}
    for name, domain in values.items():
        company = re.sub(r"\s+", " ", name).strip().casefold()
        canonical_domain = _canonical_domain(domain)
        if not company or not canonical_domain:
            raise ValueError("Company domain mappings need non-empty company names and valid domains")
        normalized[company] = canonical_domain
    return normalized


def load_feeds():
    raw = os.environ.get("STARTUP_WATCH_EXTRA_FEEDS", "")
    if not raw:
        return list(DEFAULT_FEEDS)
    try:
        extra = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError("STARTUP_WATCH_EXTRA_FEEDS must be a JSON array") from error
    if not isinstance(extra, list) or any(
        not isinstance(feed, dict)
        or not isinstance(feed.get("name"), str)
        or not isinstance(feed.get("url"), str)
        or urlsplit(feed["url"]).scheme not in {"http", "https"}
        or not urlsplit(feed["url"]).hostname
        for feed in extra
    ):
        raise ValueError("Each extra feed must be an object with name and url fields")
    return [*DEFAULT_FEEDS, *extra]


def fetch_feed(feed):
    request = urllib.request.Request(
        feed["url"],
        headers={"User-Agent": "startup-watch/1.0 (+RSS feed reader)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError(f"Unable to fetch {feed['name']} feed ({feed['url']}): {error}") from error


def get_updates(feeds=None):
    feeds = feeds if feeds is not None else load_feeds()
    overrides = _domain_overrides()
    updates = []
    failures = []
    successful_feeds = 0
    for feed in feeds:
        try:
            items = _updates_from_xml(fetch_feed(feed), feed)
        except (ET.ParseError, RuntimeError) as error:
            LOGGER.error("%s", error)
            failures.append(str(error))
            continue
        successful_feeds += 1
        for item in items:
            override = overrides.get(re.sub(r"\s+", " ", item.company).strip().casefold())
            if override:
                item = StartupUpdate(
                    company=item.company,
                    domain=override,
                    funding_round=item.funding_round,
                    funding_amount=item.funding_amount,
                    funding_date=item.funding_date,
                    investors=item.investors,
                    summary=item.summary,
                    source_url=item.source_url,
                )
            updates.append(item)
        LOGGER.info("Read %d matching updates from %s", len(items), feed["name"])
    if failures:
        if not successful_feeds:
            raise RuntimeError("All source feeds failed: " + "; ".join(failures))
        LOGGER.warning(
            "Some source feeds failed; continuing with results from %d available feeds: %s",
            successful_feeds,
            "; ".join(failures),
        )
    return sorted(
        updates,
        key=lambda item: (
            item.domain or item.company.casefold(),
            item.funding_date is not None,
            item.funding_date or "",
            item.source_url,
        ),
    )
