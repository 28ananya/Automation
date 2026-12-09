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
    open_jobs: tuple["JobOpportunity", ...] = ()


@dataclass(frozen=True)
class JobOpportunity:
    company_name: str
    job_title: str
    job_description: str = ""
    job_url: str = ""
    department: str = "Unknown"
    location: str = "Not specified"
    remote_policy: str = "Not specified"
    employment_type: str = "Not specified"
    seniority_level: str = "Not specified"
    required_skills: tuple[str, ...] = ()
    publication_date: str | None = None
    date_discovered: str = ""
    source_url: str = ""
    verification_status: str = "Confirmed"
    hq_country: str = "Unknown"
    eligible_countries: tuple[str, ...] = ()
    visa_sponsorship: str = "Not specified"
    work_authorization: str = "Not specified"
    timezone_restrictions: str = "Not specified"
    role_category: str = "Unknown"
    stable_job_id: str = ""
