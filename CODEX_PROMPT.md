# Codex implementation prompt — Showcase 01 v2.0

Act as a senior Industrial Data Scientist, Smart Manufacturing Manager, Data Engineer and Python developer. Build a local, reproducible Manufacturing Performance Analytics & Equipment Reliability application in the current Linux VS Code workspace. This is a professional portfolio project combining manufacturing/process engineering and applied mathematics with SQL, Python and Data Science.

## Read and audit first

Read root `README.md` as the authoritative specification, `docs/data_dictionary_v2.csv`, `docs/validation_summary_v2.json`, and inspect all source CSVs, scenario metadata and challenge manifest. The original v1 README in `data/raw` is archival; v2 root specification takes precedence. Inspect existing files and environment. Explain planned architecture, assumptions and any discrepancies, then implement in logical stages. Preserve the existing source files and do not run the v1 generator or regenerate the dataset. Do not modify unrelated workspace files. Do not push to GitHub, deploy, or modify antonthai.dev.

## Stack and data architecture

Use Python, DuckDB (not SQLite), SQL, Pandas, NumPy, Streamlit, Plotly and Pytest. Create pinned tested dependencies, modular source, SQL files, .gitignore and Linux setup commands. Bronze = original CSV, Silver = typed tables, Gold = reusable SQL analytics. Persistent DB `data/database/manufacturing.duckdb`. Build offline; read-only dashboard connections after closing the writer. Build repeatably and safely (e.g. staging DB, validate then replace); no server required. Use SQL as primary dashboard analytics engine, Python for ETL, independent checks and simulator/insights. Use explicit schemas, primary/foreign keys, unique constraints, typed dates and timestamps. Ten operational tables listed in README. Load masters first; enforce cross-table reconciliation beyond DDL. Parameterize filters. Avoid one-to-many join fanout; aggregate child facts separately before joining.

## Required analytical methodology

Implement OEE using summed components P (planned seconds), R (actual seconds), N (ideal cycle seconds × total count), F (ideal cycle seconds × good count). Availability=ΣR/ΣP, Performance=ΣN/ΣR, weighted Quality=ΣF/ΣN, OEE=ΣF/ΣP; separate unit yield=Σgood/Σtotal. Never average OEE rows or use unit yield as mixed-product weighted Quality. NULL/NA for undefined ratios. Use production date = shift start date for overnight shifts. Implement availability/performance/quality loss waterfall in ideal seconds: P−R, R−N, N−F, F. Convert to hours for mixed products. Include D04 changeover duration and frequency. Do not invent startup defects/minor stops. Reject Pareto uses mutually exclusive primary reason counts.

Reliability: use only confirmed D02/D08 maintenance records; no blanket inclusion of all downtime or Equipment-category events. MTBF=operating asset hours/failures; MTTR=active repair minutes/completed repairs; restoration time separate; response and verification separate. Failures per 100 operating asset hours. Attribute entire event to parent run's production date. Pool asset-hours, not calendar hours. Zero failures -> MTBF N/A, not infinity or zero; report exposure and count. No MTTF. Do not imply actual failure modes or real-world causality.

## Dashboard (7 pages)

1. Daily OEE Overview: selected day overall OEE, each shift and line, heatmap line×shift, A/P/Q, planned and actual time, downtime, ideal capacity and actual output, good and rejects, top downtime reasons. Default latest day, all lines/shifts/products. Configurable illustrative OEE target 85%.
2. Production Performance: daily/monthly OEE and components, output/capacity, quality and rejection trends, reject cause Pareto, line/shift/product comparisons.
3. Downtime & Loss Analysis: duration and frequency Pareto, cumulative percent, planned/unplanned, loss waterfall, D04 changeover analysis, event drilldown.
4. Equipment Reliability: MTBF, MTTR active, mean restoration, response, failure frequency/rate, component and failure mode Pareto, monthly/rolling 30-day trends with exposure and counts.
5. Manufacturing Insights: deterministic rule-based findings with metric, sample size, period, baseline, magnitude, threshold and suggested investigation; configurable thresholds and minimum samples. No causal claims, operator blame, or hard-coded findings. Flag mix confounding and insufficient data.
6. What-if & Case Study: configurable A/P/Q sliders from selected baseline, OEE and pp gain, equivalent productive time; good output projections only with explicitly fixed mix/rates. D04 recovery scenario with safe caps and per-run speed/yield assumptions. SC01 matched hypothetical improvement (L02 Q3 D02 duration reduction), use separate scenario tables and compare exact matched baseline IDs. No actual post-intervention claims. No scenario repair/reject-reason metrics (not supplied).
7. About & Methodology: formulas, data provenance, ER diagram, architecture, constraints, limitations, data quality challenge audit.

All applicable filters (date/date range, line, shift, product) update metrics and exports consistently. Case SC01 uses fixed documented cohort or identically filtered before/after runs, labelled explicitly. Clear empty states, accessible professional styling, mobile/desktop friendly. Synthetic data badge everywhere. No financial impact, predictive models or LLM.

## Data quality challenge (separate mode)

Process `data/challenge/production_records.csv` and `downtime_records.csv` as alternate inputs, using other raw master/extension files. Do not use clean baseline rows or manifest to repair dirty records. Manifest is testing truth only. Deduplicate exact copies; explicit supported date parsing; derive missing good count and incorrect duration from internal fields; quarantine invalid product run and its dependent events/reject/maintenance rows, plus orphan event. No silent row drops. Create audit report with reasons, counts and cleaned/quarantined outputs; validate post-clean integrity and flag reduced coverage. Keep clean baseline intact. Expected 2816 valid runs, 8897 stops, 14080 reject buckets, 1658 maintenance records. See JSON for reduced-coverage KPIs.

## Tests and acceptance

Create unit/integration tests, using independent Python calculations to reconcile SQL. Reference full-year: 2817 production, 8900 downtime, 1658 maintenance, 14085 reject buckets; total 78524445, good 76792958, rejected 1731487; A 86.9692%, P 91.3081%, weighted Q 97.7929%, OEE 77.6573%; MTBF 11.082278h, active MTTR 19.092883min, mean restore 25.443908min. Daily 2025-12-31 OEE 73.2967%; shifts S1 71.8969%, S2 72.7886%, S3 75.2046%; lines L01 78.4481%, L02 71.8380%, L03 69.6040%. SC01 237 runs, D02 events 191, minutes 5541→3321, OEE 75.516452%→77.354671%, good 6388493→6543223. Verify actual source values and report discrepancies; use exact count comparisons and tolerance 0.0001 pp for rounded percentages. Full validation JSON includes more controls.

Test FK/unique checks, source hashes, timestamps and overnight shift, event duration/no overlaps/no scheduled break overlap, repair phase reconciliation, reject totals, zero denominators, no-data filters, mixed cycle weighting, no join fanout, idempotent ETL, scenario pairing, challenge quarantine and no baseline pollution. Test dashboard smoke startup and report test results honestly. If a dependency or runtime blocks testing, explain which checks remain unverified.

## Deliverables and sequence

1. Audit inputs and plan. 2. DDL and ETL, validation and audit. 3. Gold analytical SQL views and tests. 4. Dashboard pages and filter/export logic. 5. Insights, scenario and challenge mode. 6. Run tests and local smoke check. 7. Update root README with actual file structure, installation and run commands, test results, limitations and screenshots if possible. Keep root documentation and prompt scope consistent; no publication yet.

Suggested entrypoints: `python -m src.etl`, `pytest -q`, `streamlit run app.py`. Create `requirements.txt`, `sql/`, `src/`, `tests/`, `app.py`, `data/database/` (generated DB ignored), `.gitignore` and setup documentation. Include a reproducible command for challenge ETL. Do not hard-code output values except test fixtures/expected controls. Begin with dataset audit and implementation plan, then implement and test locally.
