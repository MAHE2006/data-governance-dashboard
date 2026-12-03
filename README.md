# Data Lineage & Data Quality Pipeline System

An end-to-end pipeline that tracks data from raw ingestion through to final
reporting, with full lineage logging, automated data quality checks, a
SQL-based transformation layer, and Power BI-ready outputs.

```
raw CSV --> [01_ingest] --> staging CSV --> [02_validate] --> validated CSV
    --> [03_transform: SQL] --> SQLite warehouse (star schema)
    --> [04_generate_reports] --> reports/*.csv --> Power BI
```

Every arrow above is logged as a lineage record (source, target, row counts,
columns touched, transformation applied, timestamp) in
`metadata/lineage_log.json`.

## Project structure

```
data_lineage_project/
├── main.py                        # orchestrator — runs the whole pipeline
├── data/
│   ├── raw/                       # raw source CSV lands here
│   ├── staging/                   # intermediate ingest/validation outputs
│   └── processed/                 # warehouse.db (SQLite)
├── scripts/
│   ├── lineage_tracker.py         # reusable lineage logging module
│   ├── 00_generate_sample_data.py # creates a synthetic messy dataset
│   ├── 01_ingest.py               # raw -> staging
│   ├── 02_validate.py             # data quality checks + cleaning
│   ├── 03_transform.py            # runs SQL layer, builds star schema
│   ├── 04_generate_reports.py     # exports CSVs for Power BI
│   ├── 00b_adapt_online_retail.py # maps the real Online Retail II file to the schema
│   ├── 05_business_findings.py    # writes reports/business_findings.md
│   └── 06_build_site.py           # builds site/index.html for GitHub Pages
├── sql/
│   └── transformations.sql        # dimension/fact tables + reporting views
├── tests/                         # pytest: reconciliation, validation, adapter, findings
├── .github/workflows/             # ci.yml (tests) and deploy.yml (tests + GitHub Pages)
├── metadata/
│   ├── data_dictionary.csv        # governance: column-level catalog
│   └── lineage_log.json           # generated at runtime
└── reports/                       # generated at runtime, load into Power BI
```

## 1. Setup

Requires Python 3.11+. Developed and tested locally on Python 3.13 with
pandas 3.0; CI is configured for Python 3.11 and 3.12. pandas 2.x is allowed by
`requirements.txt` but has not been tested.

```bash
pip install -r requirements.txt
```

## 2. Get a dataset

You have two options:

**Option A — use the built-in synthetic dataset (no download needed)**
Just run the pipeline (step 3). `00_generate_sample_data.py` auto-generates
`data/raw/raw_orders.csv` — 5,000+ e-commerce order rows with realistic
problems baked in on purpose: nulls, duplicate rows, negative quantities,
mixed date formats, bad emails, inconsistent category casing. This is enough
to demonstrate every part of the system without needing internet access.

**Option B — use a real Kaggle dataset**
For a more "real-world" version of this project, use the **Online Retail II**
dataset (UK-based online retailer, ~1M real transactions, 2009–2011), which
already contains negative quantities, cancelled orders, missing Customer
IDs, and duplicate records:
- https://www.kaggle.com/datasets/mashlyn/online-retail-ii-uci
- https://archive.ics.uci.edu/dataset/502/online+retail+ii (original UCI source, no Kaggle login needed)

Other good alternatives:
- Retail Sales & Customer Demographics: https://www.kaggle.com/datasets/mohammadtalib786/retail-sales-dataset
- Online Retail (single year): https://www.kaggle.com/datasets/tunguz/online-retail

To use a real dataset:
1. Download `online_retail_II.csv` (Kaggle) or the `.xlsx` (UCI) into any folder.
2. Convert it to the pipeline's schema (writes `data/raw/raw_orders.csv`):
   ```bash
   python scripts/00b_adapt_online_retail.py path/to/online_retail_II.csv
   ```
   The adapter removes cancellation invoices, non-sales invoices and rows
   without a Customer ID, and counts each in `metadata/source_profile.json`.
   Online Retail has no category or email column, so categories are derived
   from product descriptions by keyword rules (`CATEGORY_RULES` in the script)
   and emails are surrogates. Treat category findings as illustrative.
   Because lines without a Customer ID are dropped, revenue covers identified
   customers only; `05_business_findings.py` states how much sales value that
   excludes. The adapter has been tested on a small fixture in the real file's
   layout, not yet on the full download.
3. `python main.py` detects the raw file and skips the generator.
4. `python scripts/05_business_findings.py` writes `reports/business_findings.md`.

## 3. Run the pipeline

From the project root:

```bash
python main.py
```

This runs all stages in order and prints lineage log lines like:

```
[LINEAGE] 02_validate: data/staging/staging_orders.csv -> data/staging/validated_orders.csv | rows 5150 -> 4732 (dropped 418)
Data Quality Score: 97.27 -> 100.0 (+2.73 points)
```

You can also run any stage individually (useful for debugging one step):

```bash
python scripts/00_generate_sample_data.py
python scripts/01_ingest.py
python scripts/02_validate.py
python scripts/03_transform.py
python scripts/04_generate_reports.py
```

## 4. What gets produced

| File | What it's for |
|---|---|
| `data/staging/validated_orders.csv` | Cleaned dataset after quality checks |
| `data/processed/warehouse.db` | SQLite warehouse: `dim_customer`, `dim_product`, `dim_date`, `fact_orders`, plus reporting views |
| `reports/quality_score_summary.csv` | Before/after data quality score, % rows with issues, duplicates removed |
| `reports/data_quality_report.csv` | Per-column null counts before/after cleaning |
| `reports/monthly_revenue.csv`, `category_performance.csv`, `region_performance.csv`, `top_customers.csv` | Business reporting tables |
| `reports/anomalies_amount_mismatch.csv`, `anomalies_high_value_orders.csv` | Anomaly detection outputs |
| `metadata/lineage_log.json` / `reports/lineage_log_flat.csv` | Full data lineage history (every stage, every run) |
| `metadata/data_dictionary.csv` | Governance catalog: column descriptions, source stage, transformation applied, PII flag |

## 5. Inspect the SQL warehouse directly (optional)

```bash
sqlite3 data/processed/warehouse.db
.tables
SELECT * FROM vw_category_performance;
.quit
```

Or open `data/processed/warehouse.db` with DB Browser for SQLite (free, GUI)
if you'd rather click around than write queries.

## 6. Build the Power BI dashboard

1. Open Power BI Desktop → **Get Data → Text/CSV**, then load each file from
   `reports/` (or use **Get Data → Folder** and point it at the whole
   `reports/` folder to load them all at once).
2. Suggested visuals:
   - **Line chart**: `monthly_revenue.csv` → `order_month` (x-axis) vs
     `total_revenue` (y-axis), split by `order_year`.
   - **Bar chart**: `category_performance.csv` → `product_category` vs
     `revenue`.
   - **Map or bar chart**: `region_performance.csv` → `region` vs `revenue`.
   - **Table**: `top_customers.csv` for a top-10 customers leaderboard.
   - **KPI cards**: pull `quality_score_before`, `quality_score_after`, and
     `pct_rows_with_any_issue_before` from `quality_score_summary.csv` to
     show the data-quality improvement front and center.
   - **Table with conditional formatting**: `anomalies_high_value_orders.csv`
     to flag outlier orders for review.
3. If you re-run `main.py` after loading into Power BI, just hit **Refresh**
   in Power BI — the file paths don't change, only their contents.

## 7. What the quality metrics measure

`02_validate.py` computes a composite quality score (completeness +
uniqueness + validity, each 0–100%) both **before** and **after** cleaning,
plus the % of rows with *at least one* problem (null, duplicate, invalid email,
non-positive quantity/price, unrecognised category, or a date that is not ISO
`YYYY-MM-DD`). Both are computed from the data on every run and written to
`reports/quality_score_summary.csv`.

On the seeded synthetic data in this repo: quality score 97.27 → 100.0, and rows
with at least one issue 26.5% → 0%. Of the raw rows, 742 had DD/MM/YYYY dates
(converted to ISO) and 141 were exact duplicates.

How to read these numbers:
- They describe defects that the generator injects on purpose, so they show the
  checks work, not that a real dataset improved by that much.
- "After = 100" is partly by construction: the validator fixes or removes what it
  checks for, and "Unknown" counts as a valid placeholder category.
- Quote the numbers your own run produces. This pipeline does not measure a
  "30% improvement", so don't claim one unless your own before/after data shows it.

## 8. How lineage is tracked

`scripts/lineage_tracker.py` is a small logger every stage calls once it
finishes: `source`, `target`, `rows_in`, `rows_out`, `columns`, a plain-English
`transformation` description, and a shared `run_id` for that pipeline run.
Records append to `metadata/lineage_log.json`, so you get a full audit trail
across every run, not just the latest one — answer "where did this table
come from, and what happened to it?" by reading that file or
`reports/lineage_log_flat.csv`.

## 9. Tests

```bash
pip install -r requirements.txt
pytest -v
```

The tests run the whole pipeline in a temporary folder, on both generated data
and a fixture in the real Online Retail II layout, and check that:

- category, monthly and region revenue (views and the exported CSVs) each equal
  total revenue, which is computed independently with pandas;
- `dim_product` has one row per product and the category join does not change the
  row count (the fan-out bug);
- every order has a valid ISO date and a real month (the blank-month bug);
- the lineage log row counts chain from stage to stage.

To test your own file: `RAW_ORDERS_CSV=data/raw/raw_orders.csv pytest`.

## 10. Continuous integration and deployment

`.github/workflows/ci.yml` runs `pytest` on every push and pull request.
`.github/workflows/deploy.yml` runs the tests, the pipeline, builds
`site/index.html` and publishes it to GitHub Pages on every push to `main`,
every Monday, and on demand. It stops before publishing if any reconciliation
test fails. Build the same page locally with:

```bash
python main.py && python scripts/05_business_findings.py && python scripts/06_build_site.py
```

The published page uses generated demo data and says so. To publish real-data
results, build the page locally from the real run and screenshot it for your README.

### Deploy to GitHub Pages, step by step

1. Create an empty repository on GitHub (no README, no .gitignore) and push the
   project to its `main` branch (`git init`, `git add .`, `git commit`,
   `git remote add origin ...`, `git push -u origin main`).
2. On GitHub open **Settings → Pages**. Under **Build and deployment → Source**
   choose **GitHub Actions**. Do this before the first deploy run, or the deploy
   job fails.
3. Open the **Actions** tab. The **CI** workflow should be green. If a push
   happened before step 2, open **Build and deploy report** and choose
   **Run workflow**.
4. When **Build and deploy report** finishes, the `deploy` job shows the page
   URL, normally `https://<your-username>.github.io/<repository-name>/`. It is
   also listed under Settings → Pages.
5. Put that URL and a screenshot at the top of this README.
6. It rebuilds on every push to `main` and every Monday at 06:00 UTC. If tests
   fail, nothing is published and the previous page stays up.

Fixing a red run: open the failed job, read the failing test name, reproduce it
locally with `pytest -x`.
