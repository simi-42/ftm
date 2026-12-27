# Follow the money

A personal opportunity board for product design work: jobs, freelance gigs, funding news and the companies behind them, in one page. It merges the Follow the Money tracker (impact and sustainability companies, their funders and categories) with the earlier job radar.

It runs twice a day (05:17 and 17:17 Budapest time) on GitHub Actions, which is free for public repositories. Nothing is scored and no AI is used: every list is sorted by date, and you judge each lead on its own page. The site is a single page on GitHub Pages, hidden from search engines (`noindex`).

## The page

A shop-style layout: filters in a sidebar on the left, different per tab (a slide-in panel on a phone), results on the right. Each filter option shows how many results it would give.

- **Group by** at the top of the sidebar: openings by company, category, place, kind, company list or week; companies by category, region, type or company list.
- **Where**: Hungary, Fully remote, Probably remote (remote, but the country is limited or not stated), Elsewhere. Hungary and Fully remote are on by default. "Add a country" adds any country in the list as its own option; it replaces Elsewhere, which stands for all of them.
- **Posted**: every visit starts on the last 3 days.
- **Kind**: Jobs and Gigs (freelance, contract, part-time and EU tenders) in one list.
- **Sort**: newest first, or most relevant (closest to a senior, UX-focused product designer role; used only for ordering, never shown).
- **Company list, category, workplace, employment type, seniority, role, source**, and recently funded companies.

Two tabs:

- **Openings**: jobs from company boards, job boards and search, plus gigs from ReliefWeb, Design Gigs for Good and EU tenders (TED).
- **Companies** has its own filters: company list, open roles (any / doable from Hungary or fully remote / none; counted from all of the company's open design roles, not the Openings tab filters), sort by most open roles, most doable roles or newest role, location, category, funding stage, backer, type, recently funded. It opens on your Follow the Money companies and newly funded ones, grouped by category. Clear the Company list filter to see every followed company. The openings filters (Where, Kind, Posted) filter companies too: by default only companies with matching openings show; tick "No matching openings" under Openings to see the whole list. Each shows what it does, its funding news, and its openings that match the Openings filters (click to list them). A story about a followed company marks it "Recently funded" for 90 days; a newly funded company that isn't followed yet is added as "Found in funding news".

**Follow the Money** is one company list made of three sources:

- the tracker companies in `config/companies.json` (tag `ftm`);
- **VC portfolios**: once a month each fund in `config/funders.json` that has a `portfolio` page is read, and the European companies it links to join the list ("Backed by …"). European = a European web address or European places on the homepage; for funds outside Europe only clearly European companies count. Pages that can't be read this way appear under "Boards to check yourself";
- **funding news**: newly funded companies in your categories ("Found in funding news").

**Real dates**: Google News stamps old stories with a fresh date when it re-lists them. Every run checks each new funding story on the article itself: the Google News link is swapped for the publisher's page, and the date comes from the article's published-time tag (or the date next to its headline, or its address). Stories older than the funding keep window are dropped, so "Recently funded" only counts rounds that are really recent.

**Funding stage**: the latest round from funding news ("Series A · €12M · Mar 2026"), looked up every 60 days for companies with no recent story. Early = pre-seed/seed, Growth = Series A–B, Scale = Series C and later; without a named round the size estimates it (under €3M early, up to €30M growth, above that scale). Filter and group by it on the Companies tab.

**Hide company**: the button on a job or company card hides that company and all its openings. With a GitHub token saved under Sources it is written to `hidden_companies` in `config/filters.json`, so it is hidden on every device and its jobs are no longer collected. "Hide job" hides a single posting the same way (`hidden_jobs`). "Hidden companies" and "Hidden jobs" in the sidebar bring them back.

## Checks on every run

Before publishing, each run:

1. Opens board and search listings on their real page and apply form, and re-reads the place rules on the full text ("US remote only", "must be based in Germany", apply-form residency questions).
2. Closes a board or search copy when the company's own job board was read fine that run and no longer lists it, or when the page says the job is closed.
3. Merges repeats: the same company with the same title (other regions, other boards) becomes one card listing every source.
4. Drops board and search listings that still have no company name after the page check.
5. Writes one place per job: the Hungary verdict with the town in it ("Office in Munich, Germany"). Repeated spellings of the same place are collapsed, places that boards misread from other words are dropped ("Remote Office" became "Office, Machaze, Manica, MOZ" on Built In), a country shown only as a flag counts for the verdict, and a place that search results put in the company name ("BJAK — Greater Dublin") moves to the location. The cleaned list of places is under Details.

## Where jobs come from

0. **Stapply's open job dataset** ([ats-scrapers](https://github.com/kalil0321/ats-scrapers), data CC0 1.0): read once per daily snapshot with DuckDB, design titles only, Europe plus remote. Company boards and job boards it covers (Remote OK, We Work Remotely, Welcome to the Jungle, YC) are not read separately; only what Stapply doesn't cover is read directly below.
1. **Company job boards**, polled directly twice a day (those Stapply doesn't cover): 529 companies: the 200 from Follow the Money, Hungarian product companies, top European startups and design-forward companies (`config/companies.json`). The run finds each company's board (Greenhouse, Lever, Ashby, Workable, Recruitee, Personio, SmartRecruiters, BambooHR, Teamtailor, Breezy, Pinpoint, Workday) by reading its website. These jobs count as verified because they come from the company's own board.
2. **Job boards and aggregators** (`config/sources.json`): your bookmarked boards, the Grassroots & Grace impact list, the boards from the Follow the Money tracker, remote-job APIs, VC portfolio job boards and Hidden Jobs.
3. **Boards found automatically.** When a listing on any board links to a company's own job board, that board is added to daily tracking.
4. **Search engines**: daily queries for product/UX/design-systems roles on company job boards and LinkedIn. A weekly pass looks up every board marked `search: true`. Needs `BRAVE_API_KEY` or `SERPER_API_KEY`; without either, a few DuckDuckGo queries run instead.

Jobs found on a board or through search are opened on their own page to check they're still live.

## What each job shows

- **From Hungary: yes / maybe / no**, with the reason. Yes means based in Hungary, remote worldwide, remote Europe/EU/EMEA, your time zone is allowed, or EU work rights are enough. Maybe means remote but limited to another country, or the location isn't stated.
- Workplace, location, employment type, seniority, posting age, salary when given, and where it was found.

Remote jobs from anywhere are kept, and the "From Hungary" filter sorts them out.

## Rules (word lists, no AI)

- Company lists and categories: `config/companies.json` (tag `ftm` = Follow the Money). Funders and programmes: `config/funders.json`.
- Out by your rules: H&M Group and Inditex brands, fast fashion, EV makers and charging companies, oil and gas, gambling, crypto, defence. Hungarian sustainability news keeps EV-related companies (the Hungary exception). See `block` in `config/leads.json` and `exclude_companies` in `config/filters.json`.
- Funding news needs a funding word in the headline and one of your categories in the text. Funds raising money (not companies) are labelled "New fund" and hidden by default.
- Junior roles and internships are dropped, along with office or hybrid jobs outside Europe.

## Setup (once)

1. **Pages:** Settings → Pages → Source: GitHub Actions.
2. **Phone alerts:** install the ntfy app and subscribe to a hard-to-guess topic name. Then add it as the repository secret `NTFY_TOPIC` (Settings → Secrets and variables → Actions).
3. **Optional secrets:** `BRAVE_API_KEY` or `SERPER_API_KEY` turns on the search-engine angle for jobs.
4. **Refresh button and adding boards from the site:** open Sources on the site and paste a fine-grained GitHub token. Limit it to this repository, with Actions read/write and Contents read/write. The token is stored only in that browser.

## Alerts

You get an alert for each new job you can do from Hungary; Hungary-based office jobs count too. Impact jobs come first. Three or fewer arrive as separate notifications; more come as one digest. Change these rules under `alerts` in `config/filters.json`.

## Files

- `config/`: what you edit (filters, sources, companies, funders, funding and gig rules, search queries).
- `radar/`: the pipeline (Python standard library, plus DuckDB to read Stapply's open job dataset). `radar/leads.py` reads funding news and gigs.
- `data/`: run state (first-seen dates, alerts sent, boards found).
- `docs/`: the site and its data (`jobs.json`, `leads.json`, `companies.json`, `meta.json`).

Run locally with `python -m radar.run`. Run the tests with `python -m unittest discover -s tests -t .`.
