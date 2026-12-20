# Follow the money

A personal opportunity board for product design work: jobs, freelance gigs, funding news and the companies behind them, in one page. It merges the Follow the Money tracker (impact and sustainability companies, their funders and categories) with the earlier job radar.

It runs twice a day (05:17 and 17:17 Budapest time) on GitHub Actions, which is free for public repositories. Nothing is scored and no AI is used: every list is sorted by date, and you judge each lead on its own page. The site is a single page on GitHub Pages, hidden from search engines (`noindex`).

## The four tabs

- **Jobs**: design roles from company boards, job boards and search, labelled "From Hungary: yes / maybe / no".
- **Gigs**: freelance, contract and part-time work. ReliefWeb (NGO and UN consultancies), Design Gigs for Good, EU public tenders for website and graphic design (TED), plus contract and part-time roles from the job list.
- **Funding news**: who just raised money in the Follow the Money categories. One Google News search per category, startup news feeds (EU-Startups, Tech.eu, Sifted, Silicon Canals, ESG Today, Green Queen) and Hungarian business feeds (BBJ, Portfolio.hu). Stories that name a company or funder you follow are labelled.
- **Companies**: every followed company, with its categories, region, what it does, last known funding and how many design jobs it has open now.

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
