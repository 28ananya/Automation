import json
import os
from datetime import date, timedelta

DEFAULT_WEIGHTS = {
    "backend_relevance": 30,
    "testing_accessibility": 20,
    "funding_relevance": 15,
    "hiring_signals": 15,
    "technical_depth": 10,
    "international_opportunity": 10,
}


def load_weights():
    raw = os.environ.get("STARTUP_WATCH_SCORE_WEIGHTS")
    if not raw:
        return DEFAULT_WEIGHTS
    values = json.loads(raw)
    if not isinstance(values, dict):
        raise ValueError("STARTUP_WATCH_SCORE_WEIGHTS must be a JSON object")
    weights = dict(DEFAULT_WEIGHTS)
    for name in weights:
        if name in values:
            if not isinstance(values[name], (int, float)) or values[name] < 0:
                raise ValueError(f"Scoring weight {name} must be a non-negative number")
            weights[name] = float(values[name])
    return weights


def priority_band(score):
    if score >= 80:
        return "High priority"
    if score >= 65:
        return "Good candidate"
    if score >= 50:
        return "Watchlist"
    return "Low priority"


def score_opportunity(update, categories, research, headquarters=None):
    weights = load_weights()
    evidence = []

    backend_text = " ".join((update.summary or "", " ".join(categories))).casefold()
    backend_terms = (
        "api", "database", "distributed", "data pipeline", "infrastructure",
        "cloud", "kubernetes", "payments", "fintech", "agent", "workflow",
    )
    matched = [term for term in backend_terms if term in backend_text]
    backend_points = round(weights["backend_relevance"] * min(len(matched) / 5, 1))
    evidence.append(f"Backend relevance: {backend_points}/{int(weights['backend_relevance'])}; evidence terms: {', '.join(matched) or 'none verified'}")

    testing_points = 0
    testing_hits = []
    for label, value in (
        ("API documentation", research.api_documentation_url),
        ("developer documentation", research.developer_documentation_url),
        ("GitHub", research.github_url),
        ("sandbox", research.sandbox_available),
        ("free trial", research.free_trial_available),
        ("SDK", research.sdk_available),
    ):
        if value not in (None, "", "Unknown"):
            testing_hits.append(label)
    if testing_hits:
        testing_points = round(weights["testing_accessibility"] * min(len(testing_hits) / 6, 1))
    evidence.append(f"Testing accessibility: {testing_points}/{int(weights['testing_accessibility'])}; verified: {', '.join(testing_hits) or 'none'}")

    stage = (update.funding_round or "").casefold()
    funding_points = 0
    if "pre-seed" in stage:
        funding_points = weights["funding_relevance"]
    elif "seed" in stage:
        funding_points = weights["funding_relevance"] * 0.95
    elif "series a" in stage:
        funding_points = weights["funding_relevance"] * 0.85
    if update.funding_date:
        try:
            days_old = (date.today() - date.fromisoformat(update.funding_date)).days
            if days_old <= 365:
                funding_points *= 1
            elif days_old <= 730:
                funding_points *= 0.6
            else:
                funding_points *= 0.3
        except ValueError:
            pass
    funding_points = round(funding_points)
    evidence.append(f"Early-stage funding: {funding_points}/{int(weights['funding_relevance'])}; stage={update.funding_round or 'Unknown'}, date={update.funding_date or 'Unknown'}")

    hiring_points = 0
    if research.engineering_hiring_status in ("Active", "Confirmed"):
        hiring_points = weights["hiring_signals"]
    elif research.engineering_hiring_status == "Unknown":
        hiring_points = round(weights["hiring_signals"] * 0.25)
    evidence.append(f"Hiring signals: {hiring_points}/{int(weights['hiring_signals'])}; status={research.engineering_hiring_status}")

    technical_hits = sum(value not in (None, "", "Unknown") for value in (
        research.api_documentation_url, research.developer_documentation_url,
        research.github_url, research.technology_stack,
    ))
    technical_points = round(weights["technical_depth"] * min(technical_hits / 4, 1))
    evidence.append(f"Technical depth: {technical_points}/{int(weights['technical_depth'])}; verified source fields={technical_hits}")

    country = (headquarters or "").casefold()
    if country in ("", "unknown"):
        international_points = round(weights["international_opportunity"] * 0.5)
        evidence.append("International opportunity: Unknown headquarters; neutral 50% credit")
    elif country == "india":
        international_points = 0
        evidence.append("International opportunity: India-headquartered; excluded from primary shortlist")
    else:
        international_points = weights["international_opportunity"]
        evidence.append(f"International opportunity: {country.title()}")

    total = round(sum((backend_points, testing_points, funding_points, hiring_points, technical_points, international_points)))
    return min(100, total), "; ".join(evidence)
