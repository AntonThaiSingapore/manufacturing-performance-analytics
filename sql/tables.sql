CREATE SCHEMA {schema};

CREATE TABLE {schema}.production_lines (
    line_id VARCHAR PRIMARY KEY,
    line_name VARCHAR NOT NULL,
    machine_type VARCHAR NOT NULL
);

CREATE TABLE {schema}.products (
    product_id VARCHAR PRIMARY KEY,
    product_name VARCHAR NOT NULL,
    net_weight_g INTEGER NOT NULL CHECK (net_weight_g > 0),
    ideal_cycle_time_sec DOUBLE NOT NULL CHECK (ideal_cycle_time_sec > 0)
);

CREATE TABLE {schema}.operators (
    operator_id VARCHAR PRIMARY KEY,
    operator_name VARCHAR NOT NULL
);

CREATE TABLE {schema}.shifts (
    shift_id VARCHAR PRIMARY KEY,
    shift_name VARCHAR NOT NULL,
    start_clock TIME NOT NULL,
    end_clock TIME NOT NULL CHECK (end_clock <> start_clock)
);

CREATE TABLE {schema}.downtime_causes (
    reason_code VARCHAR PRIMARY KEY,
    downtime_cause VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    downtime_type VARCHAR NOT NULL CHECK (downtime_type IN ('Planned', 'Unplanned'))
);

CREATE TABLE {schema}.production_records (
    production_id VARCHAR PRIMARY KEY,
    production_date DATE NOT NULL,
    shift_id VARCHAR NOT NULL REFERENCES {schema}.shifts(shift_id),
    line_id VARCHAR NOT NULL REFERENCES {schema}.production_lines(line_id),
    product_id VARCHAR NOT NULL REFERENCES {schema}.products(product_id),
    operator_id VARCHAR NOT NULL REFERENCES {schema}.operators(operator_id),
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL CHECK (end_time > start_time),
    shift_duration_min INTEGER NOT NULL CHECK (shift_duration_min > 0),
    planned_break_min INTEGER NOT NULL CHECK (planned_break_min >= 0),
    planned_run_time_min INTEGER NOT NULL CHECK (planned_run_time_min >= 0),
    actual_run_time_min INTEGER NOT NULL CHECK (actual_run_time_min >= 0),
    downtime_min INTEGER NOT NULL CHECK (downtime_min >= 0),
    ideal_cycle_time_sec DOUBLE NOT NULL CHECK (ideal_cycle_time_sec > 0),
    actual_cycle_time_sec DOUBLE CHECK (actual_cycle_time_sec > 0),
    planned_output BIGINT NOT NULL CHECK (planned_output >= 0),
    total_output BIGINT NOT NULL CHECK (total_output >= 0),
    good_count BIGINT NOT NULL CHECK (good_count >= 0),
    rejected_count BIGINT NOT NULL CHECK (rejected_count >= 0),
    UNIQUE (production_date, line_id, shift_id),
    CHECK (shift_duration_min = planned_break_min + planned_run_time_min),
    CHECK (planned_run_time_min = actual_run_time_min + downtime_min),
    CHECK (total_output = good_count + rejected_count),
    CHECK (total_output <= planned_output),
    CHECK (total_output * ideal_cycle_time_sec <= actual_run_time_min * 60 + 0.000001),
    CHECK ((total_output = 0) = (actual_cycle_time_sec IS NULL))
);

CREATE TABLE {schema}.downtime_records (
    downtime_id VARCHAR PRIMARY KEY,
    production_id VARCHAR NOT NULL REFERENCES {schema}.production_records(production_id),
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL CHECK (end_time > start_time),
    downtime_min INTEGER NOT NULL CHECK (downtime_min > 0),
    reason_code VARCHAR NOT NULL REFERENCES {schema}.downtime_causes(reason_code),
    downtime_cause VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    downtime_type VARCHAR NOT NULL CHECK (downtime_type IN ('Planned', 'Unplanned'))
);
