import logging
from datetime import datetime, timezone

from .backend_scorer import priority_band, score_opportunity
from .company_classifier import classify_categories
from .funding_validator import classify_funding_status, normalize_funding_amount, normalize_funding_round
from .hiring_research import research_hiring
from .notion import (
    NotionClient,
    upsert_discovery,
    upsert_jobs,
    upsert_technical,
    upsert_testing_plan,
    upsert_update,
)
from .product_research import research_company
from .sources import get_updates
from .testing_plan_generator import generate_testing_plan
import os


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    updates = get_updates()
    client = NotionClient.from_environment()
    checked_at = datetime.now(timezone.utc).isoformat()
    created = 0
    updated = 0
    for update in updates:
        result = upsert_update(client, update, checked_at)
        if result == "created":
            created += 1
        else:
            updated += 1

    discovery_id = os.environ.get("NOTION_DISCOVERY_DATABASE_ID")
    technical_id = os.environ.get("NOTION_TECHNICAL_DATABASE_ID")
    jobs_id = os.environ.get("NOTION_JOB_OPPORTUNITIES_DATABASE_ID")
    research_enabled = os.environ.get("STARTUP_WATCH_RESEARCH_ENABLED", "").casefold() in {"1", "true", "yes"}
    if discovery_id:
        discovery_client = NotionClient(os.environ.get("NOTION_TOKEN"), discovery_id)
        technical_client = NotionClient(os.environ.get("NOTION_TOKEN"), technical_id) if technical_id else None
        jobs_client = NotionClient(os.environ.get("NOTION_TOKEN"), jobs_id) if jobs_id else None
        country_overrides = {}
        import json
        raw_countries = os.environ.get("STARTUP_WATCH_COMPANY_COUNTRIES", "")
        if raw_countries:
            raw_overrides = json.loads(raw_countries)
            country_overrides = {
                str(name).strip().casefold(): country
                for name, country in raw_overrides.items()
            }
        for update in updates:
            amount, currency = normalize_funding_amount(update.funding_amount)
            from dataclasses import replace
            enriched = replace(
                update,
                funding_round=normalize_funding_round(update.funding_round),
                funding_amount=amount,
                funding_currency=currency,
                funding_verification_status=classify_funding_status(update.summary, update.summary),
                publication_date=update.funding_date,
                headquarters_country=country_overrides.get(update.company.casefold()) or update.headquarters_country,
            )
            stage = (enriched.funding_round or "").casefold()
            if stage not in {"pre-seed", "seed"} and not stage.startswith("series a"):
                continue
            country = (enriched.headquarters_country or "").casefold()
            if country == "india":
                continue
            categories = classify_categories(enriched.summary, enriched.company)
            research = research_company(enriched.domain) if research_enabled and enriched.domain else research_company(None)
            research = research_hiring(
                research,
                company_name=enriched.company,
                hq_country=enriched.headquarters_country,
                discovered_at=checked_at,
            ) if research_enabled else research
            score, explanations = score_opportunity(enriched, categories, research, enriched.headquarters_country)
            priority = priority_band(score)
            result, page_id = upsert_discovery(discovery_client, enriched, categories, score, priority, research, checked_at)
            if technical_client:
                upsert_technical(technical_client, research, page_id)
            if jobs_client and research.open_jobs:
                created_jobs, updated_jobs = upsert_jobs(
                    jobs_client,
                    research.open_jobs,
                    page_id,
                    checked_at,
                )
                logging.info(
                    "Job opportunities for %s: %d created, %d updated",
                    enriched.company,
                    created_jobs,
                    updated_jobs,
                )
            if score >= 80:
                test_names = generate_testing_plan(categories)
                testing_id = os.environ.get("NOTION_TESTING_DATABASE_ID")
                if testing_id:
                    testing_client = NotionClient(os.environ.get("NOTION_TOKEN"), testing_id)
                    upsert_testing_plan(
                        testing_client,
                        research,
                        page_id,
                        test_names,
                        checked_at,
                        f"https://{enriched.domain}" if enriched.domain else None,
                    )
                logging.info("High-priority %s testing plan: %s", enriched.company, "; ".join(test_names))
            logging.info("Discovery %s: %s (%d, %s)", result, enriched.company, score, explanations)
    else:
        logging.warning(
            "NOTION_DISCOVERY_DATABASE_ID is not configured; Startup Discovery database setup is required "
            "(NOTION_TECHNICAL_DATABASE_ID and NOTION_TESTING_DATABASE_ID are optional)."
        )
    logging.info("Completed: %d new companies, %d updated companies", created, updated)


if __name__ == "__main__":
    main()
