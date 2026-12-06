CREATE VIEW {schema}.run_components AS
SELECT r.*, l.line_name, s.shift_name, p.product_name,
       r.planned_run_time_min * 60.0 AS p_sec,
       r.actual_run_time_min * 60.0 AS r_sec,
       r.ideal_cycle_time_sec * r.total_output AS n_sec,
       r.ideal_cycle_time_sec * r.good_count AS f_sec
FROM {source}.production_records r
JOIN {source}.production_lines l USING (line_id)
JOIN {source}.shifts s USING (shift_id)
JOIN {source}.products p USING (product_id);

CREATE VIEW {schema}.stop_events AS
SELECT e.*, r.production_date, r.line_id, r.shift_id, r.product_id
FROM {source}.downtime_records e
JOIN {source}.production_records r USING (production_id);
