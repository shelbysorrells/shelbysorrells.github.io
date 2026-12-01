# The Great Scrubbing: How DEI Language Disappeared from Corporate America

**Live site:** https://shelbysorrells.github.io/project.html
**Course:** LSE PP434, Automated Data Visualisation for Policymaking

This repository contains all data, scripts, and chart specifications used in
the project above, which tracks how often US public companies' SEC filings
mentioned "diversity, equity, and inclusion" (DEI) before and after the 2024
US election and the subsequent Trump administration executive orders.

## Data sources

All data comes from free, public APIs — no paid or proprietary data was used.

| Source | What it provides | Access method |
|---|---|---|
| SEC EDGAR full-text search API | Whether a given phrase appears in a company's 10-K or DEF 14A filing, by date range, company, or state | `https://efts.sec.gov/LATEST/search-index` — requires a `User-Agent` header, no API key |
| `datasets/s-and-p-500-companies` (public GitHub dataset) | Current S&P 500 constituent list, with each company's CIK (SEC filer ID) and GICS sector | `https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv` |
| SEC's bulk company-exchange file | Maps each company's CIK to its listed stock exchange | `https://www.sec.gov/files/company_tickers_exchange.json` |
| Bureau of Labor Statistics public API | Monthly US unemployment rate, overall and by race/ethnicity | `https://api.bls.gov/publicAPI/v1/timeseries/data/{series_id}` — no key required for the v1 tier used here |

## EDGAR query parameters used

The core query pattern, repeated across all SEC-based charts:

```
GET https://efts.sec.gov/LATEST/search-index
    ?q="diversity, equity, and inclusion"   (exact phrase, or "DEI")
    &forms=10-K                              (or "DEF 14A" for proxy statements)
    &startdt=YYYY-MM-DD&enddt=YYYY-MM-DD      (filing date range)
    &ciks=0000XXXXXX                          (optional, for one company)
    &locationCodes=XX                         (optional, for one US state)
```

A result is counted as "mentioned" if `hits.total.value > 0` for that query.
Note: this checks whether the phrase appears in *whatever filing exists* for
a company in that period — it cannot distinguish a company that filed and
didn't mention DEI from a company that simply had no filing in that window.

EDGAR's own aggregation feature (returned in the `aggregations` field) caps
out at the top 30 values per facet. For state- and industry-level charts,
this project queried each state/company individually instead of relying on
that aggregation, to get an exact count for all 50+ states and all 500
companies.

## Files in this repository

| File | Contents |
|---|---|
| `sp500_dei_mentions.json` | Per-company, per-year: did the 10-K mention DEI language? (500 companies × 5 years) |
| `sp500_pct_by_year.json` | % of all 500 companies mentioning DEI, by year |
| `dei_company_mentions.json` | Same data for the 15 named companies shown in the company-grid chart |
| `dei_mentions_by_state.json` | Filing counts by US state, Q1 2024 vs. Q1 2026 |
| `dei_mentions_multi_term.json` | DEI / ESG / climate-risk mention counts, 2021–2026 |
| `bls_unemployment_all_races.json` | Monthly unemployment rate: national, White, Black, Hispanic, Asian, 2024–2026 |
| `*.vl.json` files | Vega-Lite chart specifications for each chart on the live site |

## How to replicate or extend this

1. All data-collection scripts were run in Google Colab, since EDGAR blocks
   direct requests from a browser (CORS). A `requests.get()` call with a
   `User-Agent` header works from Colab's Python environment.
2. Each script includes a short retry loop (3 attempts) for occasional
   server timeouts, and the two largest scripts (the full S&P 500 pull,
   ~230 queries) save checkpoint files every 25 companies in case the
   session disconnects partway through.
3. To update this project with a later period: re-run the same scripts with
   updated `startdt`/`enddt` values, and re-upload the resulting JSON files
   to this repository under the same filenames — every chart reads from
   these static files via their GitHub raw URL, so no other code changes
   are needed.
4. To extend to a new company, state, or term: the same query pattern above
   applies — just change `q`, `ciks`, or `locationCodes`.

## Known limitations

- **Filing year vs. fiscal year**: "year" throughout this project means the
  calendar year a 10-K was *filed*, not the fiscal year it describes. Most
  December fiscal-year-end companies file in Q1 of the following year.
- **Survivorship bias**: the S&P 500 list used is the *current* constituent
  list, applied retrospectively to earlier years. Companies that have since
  left the index are excluded from every year analyzed.
- **No-filing ambiguity**: a company showing "No mention" may have filed and
  genuinely not used the phrase, or may have had no filing available in
  that window at all — this method cannot distinguish the two.
- **Different wording**: several companies tested (Microsoft, Intel,
  ExxonMobil, and others) showed zero mentions under either search term in
  every year tested — almost certainly because they use different wording
  (e.g. "inclusion and diversity") rather than because they never discussed
  DEI at all.
