import re

CATEGORIES = (
    "Backend infrastructure",
    "API platforms and developer tools",
    "Databases and storage",
    "Distributed systems",
    "AI infrastructure",
    "AI agents and orchestration",
    "Data engineering and analytics",
    "Fintech infrastructure",
    "Payment systems",
    "Cloud infrastructure",
    "DevOps and observability",
    "Cybersecurity and identity",
    "Enterprise SaaS and automation",
)

RULES = {
    "Backend infrastructure": ("backend", "infrastructure", "microservice", "api"),
    "API platforms and developer tools": ("api", "developer platform", "sdk", "webhook", "developer tools"),
    "Databases and storage": ("database", "datastore", "storage", "vector database"),
    "Distributed systems": ("distributed", "orchestration", "queue", "messaging"),
    "AI infrastructure": ("model inference", "llm", "ai infrastructure", "gpu", "mlops"),
    "AI agents and orchestration": ("ai agent", "agentic", "agents", "orchestration"),
    "Data engineering and analytics": ("data pipeline", "etl", "analytics", "data warehouse", "data platform"),
    "Fintech infrastructure": ("banking api", "fintech", "financial infrastructure", "open banking"),
    "Payment systems": ("payment", "payments", "checkout", "billing"),
    "Cloud infrastructure": ("cloud", "kubernetes", "compute", "serverless"),
    "DevOps and observability": ("devops", "observability", "monitoring", "deployment", "ci/cd"),
    "Cybersecurity and identity": ("security", "cyber", "identity", "authentication", "fraud"),
    "Enterprise SaaS and automation": ("enterprise", "workflow", "automation", "saas"),
}


def classify_categories(*texts):
    text = " ".join(text for text in texts if text).casefold()
    if not text:
        return []
    found = []
    for category, keywords in RULES.items():
        if any(re.search(r"\b" + re.escape(keyword).replace(r"\ ", r"\s+") + r"\b", text) for keyword in keywords):
            found.append(category)
    return found
