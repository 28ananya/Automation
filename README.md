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

## Global opportunity discovery

### Architecture

- `sources.py` fetches RSS/Atom feeds and extracts funding candidates.
- `funding_validator.py` normalizes stage, currency and funding status.
- `company_classifier.py` provides deterministic product-category rules.
- `product_research.py` checks public official websites and developer links.
- `hiring_research.py` checks public careers pages for relevant role titles.
- `backend_scorer.py` computes the transparent score and priority band.
- `testing_plan_generator.py` produces suggested public manual testing checklists.
- `notion.py` preserves the existing funding upsert and supports the three discovery databases.

The app also supports an optional international startup discovery pipeline. It reuses the RSS funding updates, validates stage and amount wording, categorizes products from evidence in funding summaries and public company pages, and assigns a transparent 0–100 opportunity score.

Only Pre-seed, Seed and Series A records are sent to the discovery database. Company headquarters are only recorded from `STARTUP_WATCH_COMPANY_COUNTRIES`; unknown headquarters receive neutral international credit. If a headquarters is configured as `India`, the company is excluded from the primary discovery shortlist. The system never invents headquarters or technology-stack details.

### Scoring

`Opportunity score` uses configurable weights:

| Dimension | Default |
| --- | ---: |
| Backend engineering relevance | 30 |
| Product testing accessibility | 20 |
| Early-stage funding relevance | 15 |
| Engineering hiring signals | 15 |
| Technical depth | 10 |
| International opportunity | 10 |

Priority bands are High priority (80–100), Good candidate (65–79), Watchlist (50–64), and Low priority (below 50). Missing research fields are represented as `Unknown` and do not generate unsupported findings.

Override weights with a JSON object:

```json
{"backend_relevance":30,"testing_accessibility":20,"funding_relevance":15,"hiring_signals":15,"technical_depth":10,"international_opportunity":10}
```

Set it in `STARTUP_WATCH_SCORE_WEIGHTS`.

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

For the optional discovery databases, create and share these databases and set the matching environment variables:

- `NOTION_DISCOVERY_DATABASE_ID`: `Company name`, `Official domain`, `Headquarters country`, `Funding stage`, `Funding amount`, `Funding currency`, `Funding date`, `Investors`, `Funding verification status`, `Source links`, `Product category`, `Product description`, `Product URL`, `Opportunity score`, `Priority`, `Discovery date`, and `Last researched date`.
- `NOTION_TECHNICAL_DATABASE_ID`: `Company relation`, `API documentation URL`, `Developer documentation URL`, `GitHub URL`, `Technology stack`, `API available`, `Sandbox available`, `Free trial available`, `SDK availability`, `Backend complexity`, `Engineering hiring status`, `Careers URL`, `Backend roles found`, `Research notes`, and `Research sources`.
- `NOTION_TESTING_DATABASE_ID`: `Company relation`, `Product URL`, `Feature tested`, `Test date`, `Test category`, `Issue title`, `Severity`, `Reproduction steps`, `Expected result`, `Actual result`, `Evidence URL`, `GitHub issue or PR`, `Outreach status`, and `Follow-up date`.
- `NOTION_JOB_OPPORTUNITIES_DATABASE_ID`: `Company name`, `Company relation`, `Job title`, `Job description`, `Job URL`, `Department`, `Location`, `Remote policy`, `Employment type`, `Seniority level`, `Required technical skills`, `Publication date`, `Date discovered`, `Source URL`, `Verification status`, `Company HQ country`, `Eligible employment countries`, `Visa sponsorship`, `Work authorization`, `Time-zone restrictions`, `Role category`, and `Stable Job ID`.

The technical, testing and job-opportunities databases are optional. If `NOTION_DISCOVERY_DATABASE_ID` is absent, the job logs setup instructions and continues to run the existing Funding Tracker.

Actual open positions are discovered only through explicit public JobPosting structured data or accessible Greenhouse, Lever and Ashby feeds. Generic careers-page text is never treated as a confirmed opening. Unknown location, remote, eligibility and visa fields are preserved as explicit `Unknown`, `Not specified`, or `Not confirmed` values.

## Run locally

Requires Python 3.11 or newer; there are no third-party package dependencies.

```sh
export NOTION_TOKEN="secret_..."
export NOTION_DATABASE_ID="..."
PYTHONPATH=src python -m startup_watch
```

Optional feed and domain-map variables are described above. The job reports fetch/parse failures and continues processing updates from feeds that were reachable. It exits unsuccessfully if every configured feed fails.

Optional discovery variables:

```sh
export STARTUP_WATCH_RESEARCH_ENABLED=true
export NOTION_DISCOVERY_DATABASE_ID="..."
export NOTION_TECHNICAL_DATABASE_ID="..."
export NOTION_TESTING_DATABASE_ID="..."
export NOTION_JOB_OPPORTUNITIES_DATABASE_ID="..."
export STARTUP_WATCH_COMPANY_COUNTRIES='{"Acme":"United States"}'
export STARTUP_WATCH_SCORE_WEIGHTS='{"backend_relevance":30,"testing_accessibility":20,"funding_relevance":15,"hiring_signals":15,"technical_depth":10,"international_opportunity":10}'
```

Public research is disabled by default. When enabled, it fetches only publicly accessible official domains, API/developer documentation links, GitHub links, and careers pages. It applies short timeouts and never bypasses authentication or performs destructive testing.

## GitHub Actions

Push this project to GitHub, create the Notion database, then add repository Actions secrets:

- `NOTION_TOKEN`
- `NOTION_DATABASE_ID`
- `NOTION_DISCOVERY_DATABASE_ID`
- `NOTION_TECHNICAL_DATABASE_ID`
- `NOTION_TESTING_DATABASE_ID`
- `NOTION_JOB_OPPORTUNITIES_DATABASE_ID`
- Optional `STARTUP_WATCH_EXTRA_FEEDS`
- Optional `STARTUP_WATCH_COMPANY_DOMAINS`
- Optional `STARTUP_WATCH_COMPANY_COUNTRIES`
- Optional `STARTUP_WATCH_SCORE_WEIGHTS`

The workflow runs daily at 08:15 UTC and can also be started manually from the Actions tab. Review source permissions and terms before adding any feed.

## Tests

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Known limitations

- RSS headlines are heuristically parsed; articles should be reviewed.
- `Funding date` is an article/publication-date proxy when the source does not publish a transaction date.
- Public product research is evidence from linked pages and is intentionally conservative.
- Headquarters, careers and technology stack remain `Unknown` unless explicitly supplied or supported by accessible public evidence.
