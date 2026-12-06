# Production Performance

**Version 2.0 | Smart Manufacturing & Industrial AI portfolio**  
**Status:** Live static showcase on Vercel, with a local Streamlit app and a DuckDB data pipeline.

**Data:** Fictional coffee sachet packing facility. No real employer, machine or production data.

[Open Showcase 01](https://manufacturing-01.antonthai.dev/)

## Run locally

From the project root, create a Linux virtual environment with Python 3.10. The tested version is Python 3.10.20.

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m src.etl
python -m pytest -q
python -m streamlit run app.py
```

Open the [local dashboard](http://127.0.0.1:8501). It starts on Overview. The counter beside **Singapore Plant** shows the seconds until the next page. Each operational page shows seven daily frames at one second each. About displays for five seconds and returns to Overview. A bottom navigation button opens its page and pauses page rotation. **Resume rotation** starts the current page’s sequence from the beginning. Stop the dashboard before rebuilding the database.

## Build the static showcase

Run the following from the project root with the Python environment activated.

```bash
python -m src.etl
python -m src.export_dashboard
python -m http.server 8504 --bind 127.0.0.1 --directory dist
```

The exporter writes `dist/index.html` with the same seven pages, charts, and synthetic CSV downloads as Streamlit. Preview it at [http://127.0.0.1:8504](http://127.0.0.1:8504) and deploy the contents of `dist/` to the `manufacturing-01` Vercel project. Regenerate the export and redeploy whenever the data or dashboard changes.

## 1. Business objective

Build an end-to-end manufacturing analytics and decision-support solution: ingest and validate raw production data, store typed relational tables in DuckDB, calculate trustworthy KPIs using SQL, diagnose losses, prioritize investigations, simulate improvements and demonstrate their potential impact. This combines manufacturing/process engineering, applied mathematics, data engineering and Data Science. It does not claim actual operational improvements, causality, or financial savings.

## 2. Operating assumptions and inputs

Three packing lines (L01–L03), three 8-hour shifts (06–14, 14–22, 22–06 next day), 30-minute break from shift hour 4, five coffee products, 18 operators; Monday–Saturday throughout 2025 including public holidays. Local Singapore timestamps; production date = shift start date. Grain: one product per line-shift, one row per downtime event. Unit: sachet; ideal cycle time in seconds/sachet. Planned production time = 450 min per run; planned changeover, cleaning and other stops during this time are availability losses. No rework simulated. Original Kaggle reference inspired the design; schema is independently designed.

`data/raw/` contains the seven original v1 operational CSVs unchanged (SHA-256 in `docs/validation_summary_v2.json`), three new v2 CSVs, and the original v1 README, dictionary, generator and validation JSON. The v2 dictionary is `docs/data_dictionary_v2.csv`. Do not run the original generator in the raw folder during implementation. The v2 extension script `scripts/extend_dataset.py` reads the baseline and deterministically regenerates only extension/scenario/challenge files. No private or external production data required.

| Table / CSV | Grain | PK | FK | Rows |
|---|---|---|---|---:|
| production_records | Run | production_id | shift_id, line_id, product_id, operator_id | 2817 |
| downtime_records | Stop | downtime_id | production_id, reason_code | 8900 |
| production_lines | Line | line_id | — | 3 |
| products | Product | product_id | — | 5 |
| operators | Operator | operator_id | — | 18 |
| shifts | Shift | shift_id | — | 3 |
| downtime_causes | Downtime cause | reason_code | — | 11 |
| maintenance_records | Corrective repair for confirmed failure | maintenance_id | downtime_id (unique), line_id | 1658 |
| reject_causes | Primary rejection cause | reject_code | — | 5 |
| reject_records | Run × primary reject cause | reject_record_id | production_id, reject_code | 14085 |

Maintenance includes response, active repair, verification and full restoration time; these intervals add up to downtime. Only D02 sealing jaw/heater and D08 sensor/photoeye events are classified as confirmed equipment failures in this simulation. Other downtime codes are excluded even when their original broad category is Equipment; D01/D03 may be real failures in practice, but confirmation is not present in v1. Reject reasons are mutually exclusive primary reasons, allocated synthetically and correlated with D02 for poor sealing. Reject bucket totals exactly match run reject counts; no actual defect inspections were performed.

## 3. Architecture and stack

- Bronze stores immutable CSV inputs, with separate folders for the challenge and scenario.
- Silver holds typed operational tables in `data/database/manufacturing.duckdb`, with primary keys, foreign keys and grain constraints.
- Gold exposes reusable SQL component views and aggregate macros. The query layer binds filters before aggregation and computes the trends, waterfall, Pareto series and reliability metrics.
- The `challenge` schema stores cleaned alternate facts, load counts, field repairs and quarantined rows. The `scenario` schema stores the matched SC01 after facts and views of their exact before IDs.
- Python handles input validation, processing and rule-based insights. DuckDB is the analytical engine. Pandas and NumPy support tabular handling and validation, Streamlit and Plotly handle presentation, and Pytest runs the acceptance checks.
- The ETL builds a staging database, checkpoints it, closes its writer and publishes the completed file atomically. Streamlit connects in read-only mode and issues filtered queries against that file.

```mermaid
flowchart LR
    A[Bronze: immutable CSV] --> B[Python ETL and audit]
    B --> C[(DuckDB Silver)]
    C --> D[Gold SQL analytics]
    D --> E[Streamlit and Plotly]
    E --> F[Rotating production dashboard]
    G[Dirty input copies] --> H[Challenge schema and audit]
    H --> E
    I[Counterfactual CSV] --> J[Scenario schema and matched views]
```

```mermaid
erDiagram
    PRODUCTS ||--o{ PRODUCTION_RECORDS : product_id
    PRODUCTION_LINES ||--o{ PRODUCTION_RECORDS : line_id
    OPERATORS ||--o{ PRODUCTION_RECORDS : operator_id
    SHIFTS ||--o{ PRODUCTION_RECORDS : shift_id
    PRODUCTION_RECORDS ||--o{ DOWNTIME_RECORDS : production_id
    DOWNTIME_CAUSES ||--o{ DOWNTIME_RECORDS : reason_code
    DOWNTIME_RECORDS ||--o| MAINTENANCE_RECORDS : downtime_id
    PRODUCTION_LINES ||--o{ MAINTENANCE_RECORDS : line_id
    PRODUCTION_RECORDS ||--o{ REJECT_RECORDS : production_id
    REJECT_CAUSES ||--o{ REJECT_RECORDS : reject_code
```

The ETL loads masters before facts, casts CSV values to the declared column types and checks redundant fields against their parents. It reconciles timestamps, breaks, event overlap, time, counts and capacity. Primary and foreign keys enforce entity references. Unique constraints enforce one run per production date, line and shift, one reject bucket per run and reason, and one corrective repair per linked stop. Reliability and simulator queries aggregate repair and D04 facts to one row per run before joining. Other child facts are queried separately at their own grain.

## 4. OEE and production loss methodology

For each run, define P = planned production seconds, R = actual operating seconds, C = ideal seconds per sachet, T = total count, G = good count. N = C×T (net productive seconds), F = C×G (fully productive seconds).

- Availability = R/P; Performance = N/R; Quality = G/T (single product); OEE = A×Performance×Quality = F/P.
- Mixed products/lines/shifts: sum P, R, N and F first, then A = ΣR/ΣP, Performance = ΣN/ΣR, weighted Quality = ΣF/ΣN, OEE = ΣF/ΣP. Also display unit yield = ΣG/ΣT, labelled separately. Never average row OEE percentages. Use NULL/“N/A” for zero denominators; do not coerce to zero. OEE may still be zero if planned time is positive and F=0.
- Example RUN-00001: 450 min planned, 401 min running, 1 sec ideal, 22567 total, 21861 good. OEE = 21861/(450×60) = 80.97%.
- Loss waterfall in equivalent ideal seconds (convert to hours for chart): availability loss = P−R; performance loss = R−N; quality loss = N−F; productive time = F. All reconcile to P. A single-product view may use sachet equivalents; mixed product totals use time. Avoid implying startup reject vs steady-state reject or minor stop breakdowns; not separately recorded. Reject reason Pareto uses units, not hours.

Example DuckDB SQL (fractional KPIs):

```sql
WITH components AS (
  SELECT production_date, line_id, shift_id, product_id,
    planned_run_time_min * 60.0 AS p,
    actual_run_time_min * 60.0 AS r,
    ideal_cycle_time_sec * total_output AS n,
    ideal_cycle_time_sec * good_count AS f,
    total_output, good_count
  FROM silver.production_records
)
SELECT production_date,
  SUM(r)/NULLIF(SUM(p),0) AS availability,
  SUM(n)/NULLIF(SUM(r),0) AS performance,
  SUM(f)/NULLIF(SUM(n),0) AS weighted_quality,
  SUM(f)/NULLIF(SUM(p),0) AS oee,
  SUM(good_count)::DOUBLE/NULLIF(SUM(total_output),0) AS unit_yield
FROM components
GROUP BY production_date ORDER BY production_date;
```

Apply filters before grouping. Multiply ratios by 100 only for display. Date/shift groups use production date (night shift attributed to start date). For reliability, this same run-based allocation assigns entire linked failure and repair to its parent run.

## 5. Reliability methodology

Confirmed repairable line failures only (D02/D08): one maintenance row per failure, no MTTF (requires non-repairable component life data).

- MTBF = total actual operating asset hours / confirmed failure count.
- Active MTTR = total active repair minutes / completed repair count.
- Mean restoration time = total failure-to-resume minutes / completed repair count.
- Failure rate = count / operating asset hours × 100 (per 100 asset-hours).
- Response time and verification time also reported separately. Do not equate downtime to active repair.
- Pool lines by summing asset-hours and counts. The dashboard charts the daily line failure rate alongside hover details for exposure and confirmed failures. MTBF displays as N/A when zero failures are observed. A zero failure rate requires positive operating exposure.

## 6. Dashboard display

All operational pages use a read-only seven-calendar-day window ending on the latest baseline production date. The supplied baseline shows 25–31 December 2025. Dates with no recorded production appear with a status label and empty charts. Plotly, the countdown and the page changes run within a single viewport-sized display served by Streamlit. The display loads its data from DuckDB and uses a browser clock to keep the countdown and daily frames aligned.

| Page | Display |
|---|---|
| 1 Overview | Daily OEE, availability, performance and weighted quality for the current frame. Animated daily OEE for Lines 1–3 with a shift breakdown |
| 2 OEE by shift | Animated daily OEE for morning, afternoon and night shifts |
| 3 OEE by product | Animated daily OEE across the five products |
| 4 Primary reject reasons | Animated daily reject counts and shares by primary reason, unit reject rate and unit yield |
| 5 Downtime & loss analysis | Animated daily loss waterfall and leading downtime causes |
| 6 Equipment reliability | Animated daily failure rate by line, with exposure and repair metrics in the hover details |
| 7 About & methodology | Animated operational data flow, mathematical OEE and loss formulas, plus separate views for reliability, quality and the data audit |

At narrower widths, About separates the schema and OEE formulas into two views. Choosing a methodology view pauses rotation to allow time to read it. The synthetic data disclaimer appears below every About view.

The rotating display focuses on these operational pages. The existing insights engine and scenario calculations remain available in the analytical code and test suite.

## 7. Paired before-and-after improvement case study (SC01)

`data/scenario/production_after.csv` and `downtime_after.csv` contain the same 237 L02 July–September 2025 runs with all linked events, but D02 durations reduced by 40% (minute rounding), frequency unchanged. The baseline is selected from the original raw data using the same IDs. In affected runs recovered minutes are added to operating time; output and good counts are recomputed at approximately the original run speed/yield, with integer rounding. Other stops and planned time unchanged. This is a matched hypothetical scenario, not a time-series observation after a real action. No scenario maintenance/reject detail is provided; use only production and downtime metrics for this case, not MTTR or reject-reason Pareto. Same IDs must live in separate schema; do not append to baseline.

| KPI | Before | Simulated after |
|---|---:|---:|
| Runs | 237 | 237 |
| D02 events | 191 | 191 |
| D02 downtime (min) | 5541 | 3321 |
| Availability | 84.779184% | 86.860759% |
| OEE | 75.516452% | 77.354671% |
| Good output | 6388493 | 6543223 |

The analytical tests reproduce **+1.838219 percentage points OEE**, **154,730 additional good sachets** and **2,220 recovered minutes** for the fixed SC01 cohort. Small aggregate performance and yield changes follow from rounding and the change in how runs are weighted. See [the scenario metadata](data/scenario/scenario_metadata.json) for precise controls.

## 8. Data quality challenge

`data/challenge/` contains corrupted run and stop copies. The challenge uses the same approved masters and extensions from `data/raw/`. The ETL deduplicates exact rows, explicitly parses DD/MM/YYYY, derives good count from total minus rejected count, and derives stop duration from timestamps. An unknown product quarantines the run and its linked records. The orphan stop is also quarantined. Tests compare the audit to [the defect manifest](data/challenge/defect_manifest.csv).

The validated challenge retains **2,816 runs**, **8,897 stops**, **14,080 reject buckets** and **1,658 repairs**. It deduplicates two rows, repairs three rows and quarantines ten rows, including eight records with a quarantined parent. The About page displays full-dataset coverage, with downloads for load counts, the audit, quarantined records and cleaned fact tables.

To build a separately named local database for challenge review, run the standard ETL with a different destination. To omit the challenge from a build, add `--skip-challenge`.

```bash
python -m src.etl --database data/database/challenge_review.duckdb
MANUFACTURING_DATABASE=data/database/challenge_review.duckdb python -m streamlit run app.py
```

Source-row validation failures in the baseline or scenario ETL write a row-level report to a sibling `*.failed.json` file. Invalid source hashes, incomplete run-level totals and failed SC01 pairing checks also prevent publication. The last successful database remains in place.

## 9. Validation control totals

The reference controls come from an independent Python calculation on the source CSVs. The test suite independently recomputes OEE and reliability from Bronze rows and compares them with DuckDB. Counts match exactly and the tolerance for rounded OEE controls is 0.0001 percentage points. See [the v2 control totals](docs/validation_summary_v2.json) and [v2 data dictionary](docs/data_dictionary_v2.csv).

| Control | Validated value |
|---|---:|
| Planned production / operating / downtime | 1,267,650 / 1,102,465 / 165,185 min |
| Total / good / rejected output | 78,524,445 / 76,792,958 / 1,731,487 sachets |
| Availability / performance / weighted quality | 86.9692% / 91.3081% / 97.7929% |
| Full-year OEE | 77.6573% |
| OEE on 31 Dec 2025 | 73.2967% |
| 31 Dec OEE by shift S1 / S2 / S3 | 71.8969% / 72.7886% / 75.2046% |
| 31 Dec OEE by line L01 / L02 / L03 | 78.4481% / 71.8380% / 69.6040% |
| Confirmed failures / failures per 100 asset-hours | 1,658 / 9.023416 |
| MTBF / active MTTR / mean restoration | 11.082278 h / 19.092883 min / 25.443908 min |

**34 automated tests passed on Linux.** The tests cover source hashes, keys, shift and break boundaries, repairs, rejects, weighted aggregation, repeated builds, scenario separation, the seven-page interface, and parity between the static export and Streamlit. The UI tests reconcile all six animated series to SQL and check dates with no production. Chromium verified the frame timing, countdown, manual navigation and challenge CSV download. Every display and methodology view fit without scrolling at 1280 × 720, 390 × 844 and 360 × 640. The pinned Pandas and NumPy versions emit deprecation warnings during testing.

## 10. Workspace layout

```text
manufacturing-performance-analytics/
  README.md
  CODEX_PROMPT.md
  data/raw/                 # immutable baseline + new tables
  data/challenge/           # intentionally dirty copies + manifest
  data/scenario/            # matched counterfactual + metadata
  data/database/            # generated DuckDB file (gitignore)
  docs/                     # dictionary and validation controls
  scripts/extend_dataset.py # supplied synthetic extension generator
  sql/                      # Table constraints, analytical views and KPI macros
  src/                      # ETL, validation, SQL queries, insights, simulation and display data
  src/assets/               # Viewport layout, browser playback and methodology diagram
  tests/                    # Reference controls, ETL and Streamlit acceptance tests
  .streamlit/config.toml    # Dashboard theme and local-only server binding
  app.py                    # Streamlit entrypoint
  requirements.txt          # Pinned Python dependencies
```

The supplied extension generator documents synthetic data provenance. A standard build uses the supplied CSVs as-is. This version uses scheduled operating assumptions and synthetic failure labels. Group comparisons and counterfactual outputs support investigation and scenario exploration. They cannot establish operational causality.

## 11. Dashboard screenshots

![Production Performance overview with daily line OEE and shift breakdown](docs/screenshots/production-overview.png)

![Downtime and loss analysis with two read-only charts](docs/screenshots/production-downtime.png)

![About and methodology with the operational data schema and production formulas](docs/screenshots/production-methodology.png)
