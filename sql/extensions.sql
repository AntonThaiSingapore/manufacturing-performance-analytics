CREATE TABLE {schema}.maintenance_records (
    maintenance_id VARCHAR PRIMARY KEY,
    downtime_id VARCHAR UNIQUE NOT NULL REFERENCES {schema}.downtime_records(downtime_id),
    line_id VARCHAR NOT NULL REFERENCES {schema}.production_lines(line_id),
    component_name VARCHAR NOT NULL,
    failure_mode VARCHAR NOT NULL,
    failure_start_time TIMESTAMP NOT NULL,
    repair_start_time TIMESTAMP NOT NULL,
    repair_end_time TIMESTAMP NOT NULL,
    production_resume_time TIMESTAMP NOT NULL,
    response_time_min INTEGER NOT NULL CHECK (response_time_min >= 0),
    repair_duration_min INTEGER NOT NULL CHECK (repair_duration_min > 0),
    verification_time_min INTEGER NOT NULL CHECK (verification_time_min >= 0),
    restoration_duration_min INTEGER NOT NULL CHECK (restoration_duration_min > 0),
    maintenance_action VARCHAR NOT NULL,
    maintenance_type VARCHAR NOT NULL CHECK (maintenance_type = 'Corrective'),
    failure_confirmed BOOLEAN NOT NULL CHECK (failure_confirmed),
    CHECK (restoration_duration_min = response_time_min + repair_duration_min + verification_time_min)
);

CREATE TABLE {schema}.reject_causes (
    reject_code VARCHAR PRIMARY KEY,
    reject_cause VARCHAR NOT NULL
);

CREATE TABLE {schema}.reject_records (
    reject_record_id VARCHAR PRIMARY KEY,
    production_id VARCHAR NOT NULL REFERENCES {schema}.production_records(production_id),
    reject_code VARCHAR NOT NULL REFERENCES {schema}.reject_causes(reject_code),
    reject_count BIGINT NOT NULL CHECK (reject_count >= 0),
    UNIQUE (production_id, reject_code)
);
