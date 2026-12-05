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
