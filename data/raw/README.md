# Showcase 01 — Coffee Sachet Packing / Synthetic OEE Dataset

**All data are simulated.** No records come from a real factory or employer. The Kaggle notebook supplied as a design reference is https://www.kaggle.com/code/dubltap/factory-oee-downtime-a-beginner-s-guide-with-s/input ; its exact input headers could not be accessed. This independently designed schema covers the requested fields, not a verified replica of Kaggle's input files.

## Simulation design
- January–December 2025, Monday–Saturday, including public holidays for simplicity. Three fictional lines; three eight-hour shifts per operating day; one product/run per line-shift (2,817 production runs). Night shift is assigned to its start date and may end the following day, including 1 January 2026.
- Local timestamps are Singapore time (UTC+08:00), without an offset in the CSV. All counts refer to individual sachets. Cycle time refers to seconds per sachet, not per machine index or multi-lane stroke.
- Scheduled break is 30 minutes starting four hours into each shift. Planned production time is 450 minutes. Scheduled breaks are excluded from OEE and not logged as downtime. Planned changeover, roll replacement and cleaning during planned production are included as availability losses. Short unlogged micro-stops and speed losses are implicit in performance.
- Products have assumed ideal rates of 50–100 sachets/min. Rates are fictional, not vendor specifications. Planned output is theoretical maximum at ideal speed, not a sales demand forecast.
- Data have deliberate simulated variation by line, shift, product and time, including a Q3 sealing issue on one line. Patterns do not establish real causal effects. No missing records or intentional corruption; this is a clean starter dataset, not raw real-world instrumentation data. Operator IDs are fictional and assigned by shift/line; operator comparisons are confounded by those assignments.

## Files and joins
| File | Grain | Key |
|---|---|---|
| production_records.csv | One line-shift production run | production_id |
| downtime_records.csv | One downtime event | downtime_id; production_id links to production |
| products.csv | One product | product_id |
| production_lines.csv | One line | line_id |
| operators.csv | One operator | operator_id |
| shifts.csv | One shift definition | shift_id |
| downtime_causes.csv | One reason code | reason_code |
| data_dictionary.csv | One field description | file + column |
| validation_summary.json | Whole-dataset validation and control totals | — |
| generate_dataset.py | Reproducible generator, Python standard library only | — |

Aggregate downtime records by production_id before joining to production counts, to avoid duplicating counts when a run has multiple stops. A run without downtime has no matching event; use a LEFT JOIN and COALESCE.

## OEE calculation
Per run: Availability = actual_run_time_min / planned_run_time_min; Performance = ideal_cycle_time_sec * total_output / (60 * actual_run_time_min); Quality = good_count / total_output; OEE = Availability * Performance * Quality = ideal_cycle_time_sec * good_count / (60 * planned_run_time_min).

For a mix of products with different ideal cycle times, aggregate as:
- Availability = SUM(actual_run_time_min) / SUM(planned_run_time_min)
- Performance = SUM(ideal_cycle_time_sec * total_output / 60) / SUM(actual_run_time_min)
- Quality (ideal-time weighted) = SUM(ideal_cycle_time_sec * good_count) / SUM(ideal_cycle_time_sec * total_output)
- OEE = SUM(ideal_cycle_time_sec * good_count / 60) / SUM(planned_run_time_min)
- Unit yield (separate quality KPI) = SUM(good_count) / SUM(total_output)

Do not take an unweighted average of row-level OEE when planned times differ, or multiply mixed-product performance by simple unit yield if exact OEE reconciliation is required. All metric ratios above are fractions; multiply by 100 for display. No precomputed OEE fields are included in the production data to allow the showcase to derive them with SQL/Python.

## Reproduce
Run `python generate_dataset.py` in this directory to recreate the seven source CSVs and validation_summary.json using a fixed random seed. Use the dictionary and this README to interpret fields. The validation report is a simulation control total, not a real factory performance report.
