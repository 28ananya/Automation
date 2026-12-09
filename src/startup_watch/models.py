from dataclasses import dataclass


@dataclass(frozen=True)
class StartupUpdate:
    company: str
    domain: str | None
    funding_round: str | None
    funding_amount: str | None
    funding_date: str | None
    investors: str | None
    summary: str
    source_url: str
    funding_currency: str | None = None
    funding_verification_status: str = "confirmed"
    publication_date: str | None = None
    headquarters_country: str | None = None


@dataclass(frozen=True)
class TechnicalResearch:
    api_documentation_url: str | None = None
    developer_documentation_url: str | None = None
    github_url: str | None = None
    technology_stack: str | None = None
    api_available: str = "Unknown"
    sandbox_available: str = "Unknown"
    free_trial_available: str = "Unknown"
    sdk_available: str = "Unknown"
    backend_complexity: str = "Unknown"
    engineering_hiring_status: str = "Unknown"
    careers_url: str | None = None
    backend_roles_found: str | None = None
    research_notes: str = ""
    research_sources: tuple[str, ...] = ()
