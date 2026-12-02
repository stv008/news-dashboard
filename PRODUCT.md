# Product

<!-- impeccable:product-schema 1 -->

> Written by `/impeccable init` on 2026-12-02 without a live interview. Facts come from this repository and are cited by path. Lines marked *(inferred)* are readings of that evidence, not confirmed answers; open items are marked **[unverified — ask Marius]**.

## Platform

web

## Users

- Primary: the owner, reading a personal news digest; the generated page is titled "Daily News Dashboard" and its footer says "Personal News Dashboard" (`Source/dashboard_builder.py`, `Source/README.md`).
- The AI briefing is written for a wider reader: "business leaders in the vehicle leasing and mobility sector in Central and Eastern Europe (CEE), with a focus on Romania", and the prompt notes the briefing "is published on a public website" (`Source/summarizer.py`, `SYSTEM_PROMPT`). **[unverified — ask Marius]** whether anyone besides the owner is an intended reader, which decides how much the page should explain itself.
- Situation *(inferred)*: a quick scan at the start of the day and a few times after, on a phone (installable home-screen app, 44 px touch targets in the mobile CSS) or a desktop browser.

## Product Purpose

One page that gathers the latest headlines from many publications, filters them to the recent window, and opens with a short AI briefing that ranks what matters for the sector (`Source/run.py`, `Source/summarizer.py`). Success *(inferred)*: the reader sees the day's relevant stories in minutes without opening each publication.

## Positioning

*(inferred)* A self-built reader tuned to one sector rather than a general news app: the source list mixes business press, AI labs, AI analysis, EU/Romania and emerging-market outlets (`Source/config.py`, `PUB_TIERS`), and the briefing ranks stories by their effect on vehicle leasing, mobility and enterprise AI in CEE, with every claim tied to cited articles and checked in code (`Source/summarizer.py`). **[unverified — ask Marius]**

## Operating Context

- Built by `python Source/run.py`: fetch RSS feeds, translate foreign-language titles, generate the briefing, write `Output/dashboard.html` (`Source/run.py`, `Source/config.py`).
- Published at https://stv008.github.io/news-dashboard/ by `.github/workflows/refresh.yml`, three times a day on a schedule or on manual dispatch; it deploys only `Output/` plus `static/` to the `gh-pages` branch.
- Local mode: `Source/server.py` serves the page on port 8080 with a live Refresh endpoint. On the public site the Refresh button triggers the workflow through a proxy and reloads after a countdown (`Source/dashboard_builder.py`, `refreshDashboard`).
- Article history lives in a SQLite file carried between runs by the Actions cache; articles older than 90 days are pruned (`Source/config.py`, `MAX_ARTICLE_AGE_DAYS`).

## Capabilities and Constraints

- Sources are grouped in tiers shown as filter pills: Macro & Business, Frontier Labs, Analysis, Tech Press, EU & Romania, Emerging Markets, Aggregators (`Source/config.py`, `TIER_LABELS`). The README still lists only the original six publications; `Source/config.py` is the current list.
- Default window: last 48 hours, longer per publication for weeklies; a toggle shows all articles (`LOOKBACK_HOURS`, `LOOKBACK_OVERRIDES`).
- Up to 15 articles per publication (`MAX_ARTICLES_PER_PUB`); client-side instant search over title, summary and publication.
- Translate toggle: titles show in their original language by default; English versions are swapped in, and the choice is kept in `localStorage` (`Source/dashboard_builder.py`).
- AI briefing: 4–6 ranked items, each citing article IDs; figures must match the cited sources or the item is dropped; if the API key is set but the briefing fails, the page still deploys and the run is marked failed (`Source/summarizer.py`, `Source/run.py` exit code 3). The briefing is optional: without a key the page builds without it.
- Single generated HTML file from a template inside `Source/dashboard_builder.py`; no front-end build step or framework. Python dependencies: `feedparser`, `anthropic` (`requirements.txt`).
- The repository is public; `.gitignore` keeps private working files (`Context/`, `CLAUDE.md`, `AGENTS.md`, session logs) out of it.

## Brand Commitments

- Name: "News Dashboard", short name "News" (`static/manifest.webmanifest`); page heading "Daily News Dashboard".
- Dark theme is described as a feature (`Source/README.md`); manifest theme and background `#0f1117`.
- Each publication has an assigned badge colour (`Source/config.py`, `PUB_COLORS`). These are the publications' own identities, not this product's.
- Interface language: English (`<html lang="en">`).

## Evidence on Hand

- Live, regenerated content: headlines, RSS summaries and the daily briefing. No user metrics, testimonials or usage data exist; do not invent any.
- Icons in `static/`.
- Headlines and summaries belong to their publishers; the page links out to the original articles.

## Product Principles

*(inferred from the code; confirm with Marius)*
1. Every briefing claim is traceable to a cited article; unsupported claims are dropped, not softened.
2. Freshness first: the default view is the recent window, with older stories one tap away.
3. The page always ships: a failed briefing never blocks the day's articles.
4. Zero front-end build: one generated HTML file that opens anywhere.

## Accessibility & Inclusion

Observed in `Source/dashboard_builder.py`, not a confirmed standard: `aria-pressed` on toggles and tier pills, 44 px minimum touch targets on mobile, hover styles only on hover-capable devices. **[unverified — ask Marius]** whether to commit to a target such as WCAG 2.2 AA.
