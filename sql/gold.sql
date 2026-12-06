CREATE SCHEMA gold;

CREATE MACRO gold.ratio(numerator, denominator) AS
    numerator::DOUBLE / NULLIF(denominator, 0);

-- Arguments are additive run components. Ratios are derived only after grouping.
CREATE MACRO gold.production_kpis(p_sec, r_sec, n_sec, f_sec, units, good, rejected, capacity) AS
    struct_pack(
        runs := count(*),
        planned_min := sum(p_sec) / 60,
        operating_min := sum(r_sec) / 60,
        downtime_min := (sum(p_sec) - sum(r_sec)) / 60,
        total_output := sum(units)::BIGINT,
        good_count := sum(good)::BIGINT,
        rejected_count := sum(rejected)::BIGINT,
        ideal_capacity := sum(capacity)::BIGINT,
        availability := gold.ratio(sum(r_sec), sum(p_sec)),
        performance := gold.ratio(sum(n_sec), sum(r_sec)),
        weighted_quality := gold.ratio(sum(f_sec), sum(n_sec)),
        oee := gold.ratio(sum(f_sec), sum(p_sec)),
        unit_yield := gold.ratio(sum(good), sum(units)),
        reject_rate := gold.ratio(sum(rejected), sum(units)),
        availability_loss_sec := sum(p_sec) - sum(r_sec),
        performance_loss_sec := sum(r_sec) - sum(n_sec),
        quality_loss_sec := sum(n_sec) - sum(f_sec),
        fully_productive_sec := sum(f_sec)
    );

CREATE MACRO gold.reliability_kpis(hours, incidents, repairs, repair_min, restore_min,
                                  response_min, verify_min) AS
    struct_pack(
        operating_asset_hours := hours::DOUBLE,
        failures := coalesce(incidents, 0)::BIGINT,
        completed_repairs := coalesce(repairs, 0)::BIGINT,
        mtbf_hours := gold.ratio(hours, incidents),
        mttr_active_min := gold.ratio(repair_min, repairs),
        mean_restore_min := gold.ratio(restore_min, repairs),
        mean_response_min := gold.ratio(response_min, repairs),
        mean_verification_min := gold.ratio(verify_min, repairs),
        failures_per_100_operating_hours := gold.ratio(100 * incidents, hours)
    );
