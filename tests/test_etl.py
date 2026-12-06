import csv
import hashlib
import json
import shutil
from collections import Counter
from datetime import datetime, timedelta

import duckdb
import pytest

from conftest import read_rows
from src.config import DATA
from src.etl import build
from src.queries import Analytics
from test_metrics import compare_control, independent_oee


def snapshot(directory):
    return {file.relative_to(directory): hashlib.sha256(file.read_bytes()).hexdigest()
            for folder in ("raw", "challenge", "scenario")
            for file in (directory / folder).iterdir() if file.is_file()}


def test_deterministic_rerun_preserves_source_hashes_and_isolation(tmp_path, controls):
    before = snapshot(DATA)
    path = tmp_path / "repeat.duckdb"
    build(path)
    with Analytics(path) as first:
        baseline = first.production()
        audit = first.challenge_audit()
        scenario = first.production(dataset="after")
    build(path)
    with Analytics(path) as second:
        assert second.production().equals(baseline)
        assert second.challenge_audit().equals(audit)
        assert second.production(dataset="after").equals(scenario)
        with pytest.raises(duckdb.InvalidInputException, match="read-only"):
            second.db.execute("CREATE TABLE forbidden (id INT)")
    assert snapshot(DATA) == before
    assert {name: before[DATA.joinpath("raw", name).relative_to(DATA)]
            for name in controls["baseline_sha256"]} == controls["baseline_sha256"]


def test_database_enforces_keys(tmp_path, database):
    path = tmp_path / "constraints.duckdb"
    shutil.copyfile(database, path)
    with duckdb.connect(str(path), config={"threads": 2}) as db:
        with pytest.raises(duckdb.ConstraintException, match="Duplicate key"):
            db.execute("INSERT INTO silver.production_records SELECT * FROM silver.production_records LIMIT 1")
        with pytest.raises(duckdb.ConstraintException, match="Duplicate key"):
            db.execute("""
                INSERT INTO silver.production_records
                SELECT * REPLACE ('NEW_ID' AS production_id) FROM silver.production_records LIMIT 1
            """)
        with pytest.raises(duckdb.ConstraintException, match="foreign key"):
            db.execute("""
                INSERT INTO silver.downtime_records
                SELECT * REPLACE ('NEW_EVENT' AS downtime_id, 'MISSING' AS production_id)
                FROM silver.downtime_records LIMIT 1
            """)
        with pytest.raises(duckdb.ConstraintException, match="Duplicate key"):
            db.execute("""
                INSERT INTO silver.reject_records
                SELECT * REPLACE ('NEW_BUCKET' AS reject_record_id) FROM silver.reject_records LIMIT 1
            """)
        with pytest.raises(duckdb.ConstraintException, match="Duplicate key"):
            db.execute("""
                INSERT INTO silver.maintenance_records
                SELECT * REPLACE ('NEW_REPAIR' AS maintenance_id) FROM silver.maintenance_records LIMIT 1
            """)


def test_overnight_events_and_all_event_windows(analytics):
    db = analytics.db
    assert db.execute("""
        SELECT count(*) FROM silver.production_records
        WHERE shift_id = 'S3' AND cast(end_time AS DATE) = production_date + 1
        AND cast(start_time AS DATE) = production_date
    """).fetchone()[0] == 939
    assert db.execute("""
        SELECT count(*) FROM gold.stop_events
        WHERE production_date = DATE '2025-12-31' AND shift_id = 'S3'
        AND start_time >= TIMESTAMP '2026-01-01'
    """).fetchone()[0] > 0
    invalid = db.execute("""
        WITH ordered AS (
            SELECT *, lag(end_time) OVER (
                PARTITION BY production_id ORDER BY start_time, downtime_id
            ) AS previous_end
            FROM silver.downtime_records
        )
        SELECT count(*) FROM ordered e JOIN silver.production_records r USING (production_id)
        WHERE e.start_time < r.start_time OR e.end_time > r.end_time
           OR e.end_time - e.start_time <> e.downtime_min * INTERVAL 1 MINUTE
           OR (e.start_time < r.start_time + INTERVAL 270 MINUTES
               AND e.end_time > r.start_time + INTERVAL 240 MINUTES)
           OR e.previous_end > e.start_time
    """).fetchone()[0]
    assert invalid == 0


def test_repair_and_reject_reconciliation_for_every_parent(analytics):
    db = analytics.db
    repairs = db.execute("""
        SELECT count(*)
        FROM silver.maintenance_records m
        JOIN gold.stop_events e USING (downtime_id)
        WHERE e.line_id <> m.line_id OR e.start_time <> m.failure_start_time
           OR e.end_time <> m.production_resume_time OR e.reason_code NOT IN ('D02', 'D08')
           OR m.repair_start_time - m.failure_start_time <> m.response_time_min * INTERVAL 1 MINUTE
           OR m.repair_end_time - m.repair_start_time <> m.repair_duration_min * INTERVAL 1 MINUTE
           OR m.production_resume_time - m.repair_end_time <> m.verification_time_min * INTERVAL 1 MINUTE
           OR e.downtime_min <> m.restoration_duration_min
    """).fetchone()[0]
    assert repairs == 0
    assert db.execute("""
        WITH rejects AS (
            SELECT production_id, sum(reject_count) AS rejects
            FROM silver.reject_records GROUP BY production_id
        )
        SELECT count(*) FROM silver.production_records LEFT JOIN rejects USING (production_id)
        WHERE rejected_count <> coalesce(rejects, 0)
    """).fetchone()[0] == 0


def test_case_exact_pairs_and_controls(analytics, bronze, controls):
    results = controls["scenario"]
    assert analytics.production(dataset="before").iloc[0].runs == 237
    before = analytics.production(dataset="before").iloc[0]
    after = analytics.production(dataset="after").iloc[0]
    compare_control(before, results["before"])
    compare_control(after, results["after"])
    for name, value in independent_oee(read_rows(DATA / "scenario" / "production_after.csv")).items():
        assert after[name] == pytest.approx(value)
    case_stops = analytics.case_stops()
    assert case_stops.d02_events.tolist() == [results["d02_event_count"]] * 2
    assert case_stops.d02_minutes.tolist() == [results["d02_minutes_before"], results["d02_minutes_after"]]
    assert (after.oee - before.oee) * 100 == pytest.approx(results["oee_change_pp"], abs=0.0001)
    assert after.good_count - before.good_count == results["good_output_change"]
    before_ids = analytics.db.execute("SELECT production_id FROM scenario.before_components ORDER BY 1").fetchall()
    after_ids = analytics.db.execute("SELECT production_id FROM scenario.production_records ORDER BY 1").fetchall()
    assert before_ids == after_ids
    assert analytics.production().iloc[0].runs == len(bronze["production_records"])
    assert analytics.db.execute("""
        SELECT count(*) FROM information_schema.tables
        WHERE table_schema = 'scenario' AND table_name IN ('maintenance_records', 'reject_records')
    """).fetchone()[0] == 0


def test_challenge_matches_manifest_and_retains_reduced_coverage(analytics, controls):
    expected = controls["challenge"]
    compare_control(analytics.production(dataset="challenge").iloc[0], expected["expected_metrics"])
    counts = analytics.challenge_counts().set_index("source_table")
    for table, name in (("production_records", "production_rows"), ("downtime_records", "downtime_rows"),
                        ("reject_records", "reject_rows"), ("maintenance_records", "maintenance_rows")):
        assert counts.loc[table, "valid_rows"] == expected[f"expected_valid_{name}"]
    assert (counts.valid_rows + counts.deduplicated_rows + counts.quarantined_rows == counts.input_rows).all()
    audit = analytics.challenge_audit()
    truth = read_rows(DATA / "challenge" / "defect_manifest.csv")
    manifest = {(row["table"], row["record_id"], row["issue"]) for row in truth}
    recorded = set(audit.loc[audit.reason != "quarantined_parent",
                             ["source_table", "record_id", "reason"]].itertuples(index=False, name=None))
    assert recorded == manifest
    quarantined = analytics.challenge_audit(quarantined=True)
    assert Counter(quarantined.source_table) == {
        "production_records": 1, "downtime_records": 4, "reject_records": 5,
    }
    assert all(json.loads(record) for record in quarantined.original_row)
    assert expected["quarantined_parent"] not in set(analytics.challenge_clean("production_records").production_id)
    assert expected["quarantined_parent"] in set(
        analytics.db.execute("SELECT production_id FROM silver.production_records").fetchnumpy()["production_id"]
    )


def test_challenge_etl_does_not_require_manifest(tmp_path):
    directory = tmp_path / "sources"
    shutil.copytree(DATA, directory, ignore=shutil.ignore_patterns("database", "defect_manifest.csv"))
    path = build(tmp_path / "independent.duckdb", directory)
    with Analytics(path) as analytics:
        assert analytics.challenge_audit().shape[0] == 15


@pytest.mark.parametrize("defect, reason", [
    ("duration", "duration_mismatch"),
    ("overlap", "overlapping_events"),
    ("break", "scheduled_break_overlap"),
])
def test_invalid_refresh_preserves_published_db_and_saves_quarantine(tmp_path, database, defect, reason):
    directory = tmp_path / "sources"
    shutil.copytree(DATA, directory, ignore=shutil.ignore_patterns("database"))
    csv_path = directory / "raw/downtime_records.csv"
    rows = read_rows(csv_path)
    if defect == "duration":
        rows[0]["downtime_min"] = str(int(rows[0]["downtime_min"]) + 1)
    else:
        start = (datetime(2025, 1, 1, 6, 1) if defect == "overlap"
                 else datetime(2025, 1, 1, 10, 5))
        end = start + timedelta(minutes=int(rows[1]["downtime_min"]))
        rows[1].update(start_time=str(start), end_time=str(end))
    with csv_path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    path = tmp_path / "existing.duckdb"
    shutil.copyfile(database, path)
    published_hash = hashlib.sha256(path.read_bytes()).digest()
    with pytest.raises(ValueError, match="Quarantined records"):
        build(path, directory)
    assert published_hash == hashlib.sha256(path.read_bytes()).digest()
    audit = json.loads(path.with_suffix(".failed.json").read_text())
    assert reason in {entry["reason"] for entry in audit}
