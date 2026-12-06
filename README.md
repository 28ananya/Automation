# Startup Funding and News Automation

A daily, feed-based monitor that creates or updates one Notion database row per startup. It uses public RSS/Atom feeds and does not scrape LinkedIn, Wellfound, or company websites. Add those sources only when you have an authorized RSS feed or API endpoint.

## Data sources

The job checks these feeds by default:

- Y Combinator Blog: `https://www.ycombinator.com/blog/feed.xml`
- TechCrunch Venture: `https://techcrunch.com/category/venture/feed/`
- TechCrunch Funding: `https://techcrunch.com/tag/funding/feed/`
- Crunchbase News: `https://news.crunchbase.com/feed/`
- Sifted: `https://sifted.eu/feed`
- Startup Daily: `https://www.startupdaily.net/feed/`
- Inc42: `https://inc42.com/feed/`
- ETtech: `https://economictimes.indiatimes.com/tech/rssfeeds/13357270.cms`

Only headlines that describe a company raising, securing, receiving, or closing a funding event with explicit funding context are considered. Product launches, partnerships, IPOs, acquisitions, historical funding mentions in summaries, and venture-fund announcements are not sufficient. Company names and funding details are extracted heuristically, so verify generated rows. Company-specific press/news feeds, and authorized LinkedIn or Wellfound feeds, can be added with the `STARTUP_WATCH_EXTRA_FEEDS` JSON environment variable:

```json
[
  {"name": "Acme News", "url": "https://example.com/news/feed.xml"},
  {"name": "Approved LinkedIn feed", "url": "https://example.com/authorized-feed.xml"}
]
```

The EU-Startups and Tech.eu feeds returned HTTP 403 from GitHub Actions and were replaced with Sifted and Startup Daily. The Tech in Asia feed URL provided for setup also returned HTTP 403, so it is not enabled by default; add it through `STARTUP_WATCH_EXTRA_FEEDS` once a feed URL accessible to GitHub Actions is available.

Company names, funding rounds, and amounts are extracted heuristically, preferring details attached to the headline's funding action and using summary details only when they are tied to the named company and round. Ambiguous amounts and figures associated with revenue, valuation, acquisitions, or other non-funding metrics are omitted. Investors are recorded only when the announcement explicitly says who led or joined a round. A company domain is taken only from a linked company/official website or a link whose label/domain matches the company; a feed that omits such a link may need a domain mapping.

The existing Notion `Funding Date` field is populated from the RSS `pubDate` or Atom `published` value when available; Atom `updated` is not used as a fallback. This is an article-publication-date proxy, not confirmation of the date the funding transaction closed.

Provide canonical website domains for sources that do not include a link to the startup itself using `STARTUP_WATCH_COMPANY_DOMAINS`, a JSON object mapping company names to domains:

```json
{"Acme": "https://acme.example"}
```

The automation deduplicates by canonical domain when available and falls back to the normalized company name when a feed does not provide a domain. A domain mapping can be added later to align such a row to the canonical website.

## Notion database setup

Create a database, share it with a Notion integration, and add these properties with the exact names and types:

| Property | Notion type |
| --- | --- |
| Company | Title |
| Domain | URL |
| Latest Funding Round | Text |
| Funding Amount | Text |
| Funding Date | Date |
| Investors | Text |
| Latest Update | Text |
| Source Links | Text |
| Last Checked | Date |

Copy the integration token and database ID. The integration needs access to the database.

## Run locally

Requires Python 3.11 or newer; there are no third-party package dependencies.

```sh
export NOTION_TOKEN="secret_..."
export NOTION_DATABASE_ID="..."
PYTHONPATH=src python -m startup_watch
```

Optional feed and domain-map variables are described above. The job reports fetch/parse failures and continues processing updates from feeds that were reachable. It exits unsuccessfully if every configured feed fails.

## GitHub Actions

Push this project to GitHub, create the Notion database, then add repository Actions secrets:

- `NOTION_TOKEN`
- `NOTION_DATABASE_ID`
- Optional `STARTUP_WATCH_EXTRA_FEEDS`
- Optional `STARTUP_WATCH_COMPANY_DOMAINS`

The workflow runs daily at 08:15 UTC and can also be started manually from the Actions tab. Review source permissions and terms before adding any feed.

## Tests

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```
