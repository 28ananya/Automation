import logging
from datetime import datetime, timezone

from .notion import NotionClient, upsert_update
from .sources import get_updates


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
    logging.info("Completed: %d new companies, %d updated companies", created, updated)


if __name__ == "__main__":
    main()
