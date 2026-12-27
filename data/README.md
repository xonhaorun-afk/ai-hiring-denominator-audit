# Data provenance and dictionary

## Attribution and usage

- Indeed Hiring Lab, [AI Tracker](https://github.com/hiring-lab/ai-tracker/tree/b4c8b821c786ff2b2f567a96651da83ec8f549aa), pinned commit b4c8b821c786ff2b2f567a96651da83ec8f549aa, published 2026-12-16.
- Indeed Hiring Lab, [Job Postings Tracker](https://github.com/hiring-lab/job_postings_tracker/tree/783e77fd9dde68e3144043dbc051fd327e05fe4c), pinned commit 783e77fd9dde68e3144043dbc051fd327e05fe4c, published 2026-12-11.
- Both upstream datasets are licensed [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Underlying data and derived numerical datasets in this repository retain CC BY 4.0 attribution. Modifications by this project: merge by date and country, select total-posting series, restrict common complete period, average by month, calculate proxies and transformations. No raw files are redistributed; the code fetches them from the pinned source. Original analysis code/documentation licensed MIT; attribution does not imply endorsement.

`source_manifest.json` lists the exact immutable download URLs, byte counts, and SHA-256 checksums. No sign-in needed.

## Monthly panel

738 rows of unique country-months, February 2020–November 2026, 9 markets.

| field | meaning |
|---|---|
| country | ISO country code (GB=United Kingdom) |
| month | YYYY-MM, complete month |
| days | number of matched daily observations |
| share_pct | monthly mean of daily AI keyword posting share (percent) |
| jpi | monthly mean of daily total Indeed Job Posting Index (not seasonally adjusted, Feb 1 2020=100) |
| jpi_sa | same, seasonally adjusted |
| proxy | share_pct × jpi / 100, AI keyword posting-volume proxy |
| proxy_sa | share_pct × jpi_sa / 100 |
| non_ai_proxy | (1−share_pct/100) × jpi |
| avg_daily_product | monthly mean of each day's share_pct × jpi / 100 |
| avg_daily_product_sa | daily product analogue with seasonally adjusted JPI |
| *_rebased | respective country-specific series rebased to Nov 2022=100 |

## Result tables

- `primary_decomposition.csv`: nine comparisons Nov 2025→Nov 2026.
- `horizons.csv`: alternate historical comparisons.
- `rolling_yoy.csv`: 630 country-specific month-to-same-month previous year comparisons.
- `robustness.csv`: alternate proxy measures, endpoint shifts, country exclusions.
- `policy_timing.csv`: monthly Canada-vs-peer descriptive timing diagnostic, not causal.
- `contamination_sensitivity.csv`: hypothetical endpoint non-demand fraction q; baseline q=0; adjusted growth (1+observed growth)(1−q)−1.
- `summary.json`: aggregate descriptive outputs.

For decomposition files: `*_pct` denotes percentages or percentage changes as column names indicate; `share_change_pp` and `actual_minus_constant_volume_pp` are percentage points. `*_log_change` are unscaled natural log ratios. Numerator log change = log(A₁/A₀); denominator log change = −log(J₁/J₀). `constant_ai_volume_share_pct` assumes A remains at initial value, not a causal intervention; `constant_share_proxy` assumes s remains at initial value. `actual_proxy` is endpoint A. `current_non_demand_threshold_pct` is the illustrative endpoint-only contamination share that would erase A growth assuming zero baseline contamination. A negative threshold means A was already shrinking. `classification` uses observed growth signs with no causal interpretation.

In policy timing, peer median month-over-month percentage log changes are medianed separately for the eight other countries; the excess is Canada minus that median. A historical absolute rank is provided for Jan 2026 only; it is not a probability or p-value.

Cross-country index levels and proxies cannot be summed into absolute postings, and the keyword measure does not distinguish skill demand from other mentions.
