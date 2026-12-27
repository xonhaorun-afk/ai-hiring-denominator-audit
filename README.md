# AI Hiring or AI Mentions?
### A nine-country denominator and disclosure audit, 2020–2026

**AI招聘热潮的两种测量陷阱：分母变化与算法招聘披露——九国Indeed职位数据实证**

[中文研究报告 · Chinese research report](docs/report_zh.md) | [Data dictionary and attribution](data/README.md) | [Results](results/) | [Replication code](src/study.py)

![Median trajectories of AI keyword share and posting volume proxy](figures/01_median_trajectories.svg)

## Research question

In late 2026, AI-related phrases appear in a growing fraction of online job ads. Does that mean the number of AI-related postings is also growing, or are other job ads simply disappearing? More importantly, can a regulatory change cause a keyword measure to change meaning?

We combine two independently published Indeed Hiring Lab series for nine countries, from February 2020 through November 2026 (22,455 country-days, 738 complete country-months). The analysis separates **AI keyword share, total posting volume and an AI-keyword posting-volume proxy**. It does not measure actual vacancies, employment, wages, or the number of roles requiring AI skills.

### Main findings | 核心发现

| Finding | Evidence |
|---|---|
| Growth is not merely a shrinking-denominator story | Nov 2025 → Nov 2026: 9/9 markets show rising share **and** rising AI-keyword volume proxy, while total postings decline in 5/9. |
| Denominators still matter | In 630 historical country-year endpoint comparisons, 427 show rising AI share; 64 of those (15.0%) show a non-increasing AI volume proxy. |
| Regulation can shift the meaning of a keyword | Ontario's AI-screening disclosure requirement took effect Jan 1, 2026. Canada's AI share rises from 7.41% in Nov 2025 to 12.04% in Jan 2026 and 19.85% in Nov 2026. The Canadian data cannot separately identify disclosure-only ads. |
| Results are robust to several measurement choices | Median AI-keyword proxy growth is 44.02%; 44.65% with the seasonally adjusted denominator, 44.03% using mean daily products, and 41.68% excluding Canada. |

These are descriptive accounting and sensitivity results, not causal estimates about AI replacing or creating jobs. All medians give countries equal weight, not pooled job-count weights.

![Exact log decomposition](figures/02_log_decomposition.svg)

![Policy timing and measurement sensitivity](figures/05_measurement_regime.svg)

## Replication

Python 3.12; no credentials, API key, or paid data required.

```bash
python -m pip install -r requirements.txt
python src/study.py --refresh
python -m unittest discover -s tests -v
```

The script retrieves two pinned public GitHub snapshots, validates complete daily coverage, creates the monthly data, runs the empirical and sensitivity calculations, and regenerates PNG and SVG plots. Subsequent runs use an ignored local cache. The published CSV and JSON results can be inspected without running Python.

## Reading map

- [Detailed Chinese report](docs/report_zh.md): theory, hypotheses, findings, policy mechanism, robustness and boundaries.
- [Monthly panel](data/monthly_panel.csv) and [source manifest](data/source_manifest.json): immutable upstream URLs and SHA-256 hashes.
- [Latest-year decomposition](results/primary_decomposition.csv), [rolling year-on-year comparisons](results/rolling_yoy.csv), [robustness](results/robustness.csv), [policy timing diagnostic](results/policy_timing.csv), [measurement error sensitivity](results/contamination_sensitivity.csv).
- [Constant AI-volume counterfactual](figures/03_constant_numerator.svg) and [historical classification](figures/04_rolling_classification.svg).

## Attribution

Original code and documentation: MIT. Source data and derived numerical data: Indeed Hiring Lab, CC BY 4.0, with modifications and computations by this project. See [attribution and pinned releases](data/README.md). The Ontario labor ministry and Indeed's related policy analysis are cited in the report; no claim of priority is made.
