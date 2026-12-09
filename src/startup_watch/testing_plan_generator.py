TEST_PLANS = {
    "API platforms and developer tools": (
        "Authentication", "Pagination", "Rate limits", "Webhooks",
        "Invalid request handling", "Error responses",
    ),
    "AI infrastructure": (
        "Model routing", "Retries", "Timeouts", "Fallback behaviour",
        "Usage metering", "Concurrent requests",
    ),
    "AI agents and orchestration": (
        "Tool authorization", "Retries", "Timeouts", "Agent fallback",
        "Concurrent requests", "Audit logs",
    ),
    "Data engineering and analytics": (
        "Data ingestion", "Schema changes", "Duplicate records", "Pagination",
        "Data consistency", "Failure recovery",
    ),
    "Fintech infrastructure": (
        "Transaction states", "Idempotency", "Reconciliation",
        "API validation", "Error handling",
    ),
    "Payment systems": (
        "Idempotency", "Transaction states", "Webhook retries",
        "Refund handling", "Reconciliation",
    ),
    "Cloud infrastructure": (
        "Deployment workflows", "Permissions", "Resource management",
        "Failure recovery", "Observability",
    ),
    "Databases and storage": (
        "Read/write failures", "Schema changes", "Pagination",
        "Consistency", "Retry and recovery",
    ),
    "DevOps and observability": (
        "Deployment workflows", "Alert accuracy", "Permissions",
        "Log correlation", "Failure recovery",
    ),
}


def generate_testing_plan(categories):
    tests = []
    for category in categories or ("Backend infrastructure",):
        for test in TEST_PLANS.get(category, ()):
            if test not in tests:
                tests.append(test)
    if not tests:
        tests = [
            "API authentication", "Pagination", "Error handling",
            "Retry behaviour", "Permissions", "Failure recovery",
        ]
    return tests
