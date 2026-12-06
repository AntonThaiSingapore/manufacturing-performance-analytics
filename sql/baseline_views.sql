CREATE VIEW gold.run_kpis AS
SELECT production_id, production_date, line_id, shift_id, product_id,
       gold.ratio(r_sec, p_sec) AS availability,
       gold.ratio(n_sec, r_sec) AS performance,
       gold.ratio(f_sec, n_sec) AS weighted_quality,
       gold.ratio(f_sec, p_sec) AS oee,
       p_sec - r_sec AS availability_loss_sec,
       r_sec - n_sec AS performance_loss_sec,
       n_sec - f_sec AS quality_loss_sec,
       f_sec AS fully_productive_sec
FROM gold.run_components;

CREATE VIEW gold.d04_by_run AS
SELECT production_id, count(*) AS changeovers, sum(downtime_min)::BIGINT AS changeover_min
FROM silver.downtime_records
WHERE reason_code = 'D04'
GROUP BY production_id;

CREATE VIEW gold.reject_buckets AS
SELECT b.reject_record_id, b.production_id, b.reject_code, c.reject_cause, b.reject_count,
       r.production_date, r.line_id, r.shift_id, r.product_id
FROM silver.reject_records b
JOIN silver.reject_causes c USING (reject_code)
JOIN silver.production_records r USING (production_id);

CREATE VIEW gold.confirmed_repairs AS
SELECT m.*, e.production_id, e.production_date, e.shift_id, e.product_id, e.reason_code
FROM silver.maintenance_records m
JOIN gold.stop_events e USING (downtime_id)
WHERE m.failure_confirmed AND m.maintenance_type = 'Corrective' AND e.reason_code IN ('D02', 'D08');

CREATE VIEW gold.reliability_components AS
WITH repairs AS (
    SELECT production_id, count(*) AS failures, count(repair_end_time) AS completed_repairs,
           sum(repair_duration_min) AS active_min, sum(restoration_duration_min) AS restore_min,
           sum(response_time_min) AS response_min, sum(verification_time_min) AS verify_min
    FROM gold.confirmed_repairs
    GROUP BY production_id
)
SELECT r.production_id, r.production_date, r.line_id, r.shift_id, r.product_id,
       r.r_sec / 3600 AS operating_asset_hours,
       coalesce(m.failures, 0) AS failures, coalesce(m.completed_repairs, 0) AS completed_repairs,
       coalesce(m.active_min, 0) AS active_min, coalesce(m.restore_min, 0) AS restore_min,
       coalesce(m.response_min, 0) AS response_min, coalesce(m.verify_min, 0) AS verify_min
FROM gold.run_components r
LEFT JOIN repairs m USING (production_id);

CREATE VIEW scenario.before_components AS
SELECT b.* FROM gold.run_components b
SEMI JOIN scenario.production_records a USING (production_id);

CREATE VIEW scenario.before_events AS
SELECT b.* FROM gold.stop_events b
SEMI JOIN scenario.production_records a USING (production_id);
