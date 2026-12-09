import re
from urllib.parse import urljoin

from .product_research import fetch_public_page

ROLE_PATTERN = re.compile(
    r"\b(?:backend engineer|software engineer|platform engineer|infrastructure engineer|"
    r"ai engineer|machine learning engineer|data engineer|founding engineer|"
    r"forward deployed engineer)\b",
    re.IGNORECASE,
)


def research_hiring(research):
    if not research.careers_url:
        return research
    page = fetch_public_page(research.careers_url)
    if not page:
        return research
    roles = sorted(set(match.group(0).title() for match in ROLE_PATTERN.finditer(page)))
    from dataclasses import replace
    return replace(
        research,
        engineering_hiring_status="Confirmed" if roles else "No matching roles found",
        backend_roles_found=", ".join(roles) if roles else None,
        research_sources=tuple(dict.fromkeys((*research.research_sources, research.careers_url))),
    )
