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
FUNDING_ACTION = re.compile(
    r"\b(?:raises?|raised|secures?|secured|lands?|landed|nabs?|nabbed|"
    r"closes?|closed|bags?|bagged|receives?|received|obtains?|obtained|"
    r"announces?|announced)\b",
    re.IGNORECASE,
)
OTHER_EVENT_ACTION = re.compile(
    r"\b(?:acquir(?:e|es|ed)|merg(?:e|s|ed)|launch(?:es|ed)?|"
    r"expan(?:d|ds|ded|sion)|go(?:es)? public|ipo|layoffs?|"
    r"partner(?:s|ed|ship)|appoint(?:s|ed)|shut(?:s|ting)? down)\b",
    re.IGNORECASE,
)
NON_STARTUP_HEADLINE = re.compile(
    r"\b(?:venture capital|venture fund|VC firm|fund manager|"
    r"investment firm|backer|asset manager|debut fund|fund to back|new fund to|"
    r"launch(?:es|ed)? (?:a|its|new) fund|"
    r"for (?:late|early|growth)[- ]stage startups)\b",
    re.IGNORECASE,
)
VC_FUND_HEADLINE = re.compile(
    r"\b(?:raises?|raised)\s+(?:(?:a|its|new|debut)\s+)?"
    r"(?:debut\s+|new\s+)?fund\b|"
    r"\b(?:raises?|raised)\s+(?:(?:a|its|new)\s+)?"
    r"(?:US\$|USD|EUR|GBP|INR|CAD|AUD|CNY|RMB|JPY|CHF|Rs\.?|[$€£₹¥])?\s*"
    r"\d[\d,.]*(?:\s*(?:billions?|millions?|thousands?|lakhs?|crores?|bn|mn|m|b|k|l|cr))?\s+fund\b",
    re.IGNORECASE,
)
FUNDING_CONTEXT = re.compile(
    r"\b(?:pre-seed|seed|series\s+[a-f]|funding|financing|investment|"
    r"capital raise|round)\b",
    re.IGNORECASE,
)
ANNOUNCEMENT_FUNDING_CONTEXT = re.compile(
    r"\b(?:pre-seed|seed|series\s+[a-f]|funding|financing|round)\b",
    re.IGNORECASE,
)
ROUND_PATTERN = re.compile(
    r"\b(pre-seed|seed(?: round)?|series [a-f]|growth round|"
    r"debt round|venture round)\b",
    re.IGNORECASE,
)
_CURRENCY = r"(?:US\$|USD|EUR|GBP|INR|CAD|AUD|CNY|RMB|JPY|CHF|Rs\.?|[$€£₹¥])"
_SCALED_AMOUNT = (
    r"\d[\d,]*(?:\.\d+)?\s*"
    r"(?:billions?|millions?|thousands?|lakhs?|crores?|bn|mn|m|b|k|l|cr)\b"
)
_PRECISE_AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d{5,})"
AMOUNT_PATTERN = re.compile(
    rf"{_CURRENCY}\s*(?:{_SCALED_AMOUNT}|{_PRECISE_AMOUNT})",
    re.IGNORECASE,
)
AMOUNT_METRIC_BEFORE = re.compile(
    r"\b(?:revenue|sales|valuation|valued|worth|market size|"
    r"acquisition(?: price)?|purchase price|contract|deal|"
    r"assets under management|AUM)"
    r"(?:\s+(?:of|at|to|was|is))?\s*$",
    re.IGNORECASE,
)
AMOUNT_METRIC_AFTER = re.compile(
    r"^\s*(?:(?:in|of|for)\s+|as(?:\s+an?)?\s+)?(?:revenue|sales|valuation|worth|"
    r"market size|acquisition(?: price)?|purchase price|contract|deal|"
    r"assets under management|AUM)\b",
    re.IGNORECASE,
)
INVESTOR_PATTERN = re.compile(
    r"\b(?:led by|backed by|with participation from|joined by)\s+([^.;]+)",
    re.IGNORECASE,
)
HISTORICAL_CONTEXT = re.compile(
    r"\b(?:previously|previous|prior|formerly|historical(?:ly)?|"
    r"earlier|last year|last month|last quarter|years? ago|"
    r"(?:in|from|during) (?:19|20)\d{2}|back in)\b",
    re.IGNORECASE,
)
NON_FUNDING_CONTEXT = re.compile(
    r"\b(?:acquisition|acquisitions|merger|mergers|deal|deals|contract|"
    r"contracts|IPO|revenue|sales|valuation|valued|worth|market size|"
    r"assets under management|AUM)\b",
    re.IGNORECASE,
)
INCOMPLETE_SUBJECT = re.compile(
    r"\b(?:struggles?|files?|plans?|seeks?|aims?|tries?|hopes?|"
    r"expects?|prepares?|looks?|wants?)\s+to\s*$",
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
        self.links = []
        self._link_href = None
        self._link_text = []

    def handle_data(self, data):
        self.parts.append(data)
        if self._link_href is not None:
            self._link_text.append(data)

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a" and self._link_href is None:
            attributes = dict(attrs)
            self._link_href = attributes.get("href")
            self._link_text = []

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._link_href is not None:
            self.links.append((self._link_href, " ".join(self._link_text).strip()))
            self._link_href = None
            self._link_text = []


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


def _external_domain(content, feed_url, company, investors=None):
    feed_domain = _canonical_domain(feed_url)
    extractor = _TextExtractor()
    extractor.feed(html.unescape(content or ""))
    company_key = re.sub(r"[^a-z0-9]", "", company.casefold())
    investor_names = (investors or "").casefold()
    for href, label in extractor.links:
        domain = _canonical_domain(href)
        label_key = re.sub(r"[^a-z0-9]", "", label.casefold())
        host_key = re.sub(r"[^a-z0-9]", "", domain or "")
        is_company_link = (
            company_key in label_key
            or company_key in host_key
            or bool(re.search(r"\b(?:company|official)\s+(?:site|website)\b", label, re.IGNORECASE))
        )
        if (
            domain
            and is_company_link
            and not (investor_names and label.casefold() in investor_names)
            and domain != feed_domain
            and not domain.endswith("." + (feed_domain or ""))
            and not any(domain == blocked or domain.endswith("." + blocked) for blocked in BLOCKED_DOMAINS)
        ):
            return domain
    return None


def _clean_headline(title):
    title = re.sub(r"^\s*(?:(?:breaking|exclusive)\s*:\s*)+", "", title, flags=re.IGNORECASE)
    title = re.sub(r"^\s*how\s+", "", title, flags=re.IGNORECASE)
    return title.strip()


def _headline_action(title):
    headline = _clean_headline(title)
    funding_action = FUNDING_ACTION.search(headline)
    if not funding_action:
        return None
    subject = headline[: funding_action.start()]
    if re.search(r"\bto\s*$", subject, re.IGNORECASE) or INCOMPLETE_SUBJECT.search(subject):
        return None
    if HISTORICAL_CONTEXT.search(subject):
        return None
    other_action = OTHER_EVENT_ACTION.search(headline)
    if other_action and other_action.start() < funding_action.start():
        return None
    tail = _event_tail(headline, funding_action)
    return headline, funding_action, subject, tail


def _event_tail(text, action):
    tail = text[action.end():]
    next_action = FUNDING_ACTION.search(tail)
    if next_action:
        tail = tail[: next_action.start()]
    tail = re.split(r"[;!?]|\.(?!\d)", tail, maxsplit=1)[0]
    tail = re.split(
        r"\b(?:after|following|compared with|rather than)\b",
        tail,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    return tail.strip()


def _associated_amount(context):
    for match in AMOUNT_PATTERN.finditer(context):
        prefix = context[max(0, match.start() - 70):match.start()]
        suffix = context[match.end():match.end() + 70]
        if AMOUNT_METRIC_BEFORE.search(prefix) or AMOUNT_METRIC_AFTER.match(suffix):
            continue
        return match
    return None


def _is_funding_announcement(title):
    parts = _headline_action(title)
    if not parts:
        return False
    headline, action, _, tail = parts
    if (
        NON_STARTUP_HEADLINE.search(headline)
        or VC_FUND_HEADLINE.search(headline)
        or not _company_name(title)
    ):
        return False
    if HISTORICAL_CONTEXT.search(tail):
        return False
    specific_context = FUNDING_CONTEXT.search(tail)
    amount = _associated_amount(tail)
    if not specific_context and not amount:
        return False
    if NON_FUNDING_CONTEXT.search(tail) and not specific_context:
        return False
    if action.group(0).casefold().startswith("announc") and not ANNOUNCEMENT_FUNDING_CONTEXT.search(tail):
        return False
    other_action = OTHER_EVENT_ACTION.search(headline, action.end())
    if other_action and not specific_context:
        return False
    return True


def _company_name(title):
    parts = _headline_action(title)
    if not parts:
        return None
    _, _, subject, _ = parts
    name = subject
    name = re.sub(r"\s+(?:has|have|had|reportedly|allegedly|apparently|recently|just)$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"^AI rollup(?: startup)?\s+", "", name, flags=re.IGNORECASE)
    name = re.sub(
        r"^(?:(?:the|[\w-]+)\s+){1,3}(?:startup|company|firm)\s+",
        "",
        name,
        flags=re.IGNORECASE,
    )
    name = re.split(r"\s*,\s*(?:a|an|the)\s+", name, maxsplit=1, flags=re.IGNORECASE)[0]
    name = name.strip(" \t-:|,.")
    if (
        not name
        or len(name) > 100
        or len(name.split()) > 10
        or name.casefold().startswith("from ")
        or re.match(r"^\d+\b", name)
        or re.fullmatch(r"(?:the\s+)?(?:startup|company|firm|founders?|two founders)", name, re.IGNORECASE)
        or re.match(r"^(?:two|several|multiple)\s+founders?\b", name, re.IGNORECASE)
        or re.match(r"^(?:the week|this week|weekly)\b", name, re.IGNORECASE)
    ):
        return None
    return name


def _summary_event_context(summary, company):
    clauses = re.split(r"(?<=[.!?])\s+|;\s*", summary)
    company_pattern = re.compile(rf"(?<!\w){re.escape(company)}(?!\w)", re.IGNORECASE)
    for clause in clauses:
        if HISTORICAL_CONTEXT.search(clause):
            continue
        company_match = company_pattern.search(clause)
        if not company_match:
            continue
        action = FUNDING_ACTION.search(clause, company_match.end())
        if not action:
            continue
        between = clause[company_match.end():action.start()]
        if re.search(r"\b(?:which|who|whose|previously|prior|former)\b", between, re.IGNORECASE):
            continue
        return _event_tail(clause, action)
    return ""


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
        if not title or not _is_funding_announcement(title):
            continue
        company = _company_name(title)
        if not company:
            LOGGER.debug("Ignoring feed item without a recognizable company name: %s", title)
            continue
        url = _element_value(entry, "link")
        if not url:
            LOGGER.debug("Ignoring feed item without a source URL: %s", title)
            continue
        title_context = _headline_action(title)[3]
        summary_context = _summary_event_context(summary, company)
        title_round_match = ROUND_PATTERN.search(title_context)
        summary_round_match = ROUND_PATTERN.search(summary_context)
        if (
            title_round_match
            and summary_round_match
            and title_round_match.group(1).casefold() != summary_round_match.group(1).casefold()
        ):
            summary_context = ""
            summary_round_match = None
        round_match = title_round_match or summary_round_match
        amount_match = _associated_amount(title_context) or _associated_amount(summary_context)
        investor_match = INVESTOR_PATTERN.search(title_context) or INVESTOR_PATTERN.search(summary_context)
        investors = investor_match.group(1).strip()[:250] if investor_match else None
        publication_date = _date(_element_value(entry, "pubDate") or _element_value(entry, "published"))
        updates.append(
            StartupUpdate(
                company=company,
                domain=_external_domain(summary_html, feed["url"], company, investors),
                funding_round=round_match.group(1) if round_match else None,
                funding_amount=amount_match.group(0).strip() if amount_match else None,
                funding_date=publication_date,
                investors=investors,
                summary=summary[:1000],
                source_url=url,
                publication_date=publication_date,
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
