"""Build validated, isolated analytical datasets from immutable CSVs."""

import argparse
import csv
import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from datetime import datetime, timedelta
from math import floor
from pathlib import Path

import duckdb
import pandas as pd

from src.config import DATA, DATABASE, ROOT, SQL
from src.validation import (
    EXTENSIONS, FACTS, MASTERS, UNIQUE_KEYS, VALIDATORS, InvalidRow,
    cast_row, minutes, parse_int, parse_timestamp, reconcile, require,
)


def repair_fields(table, row):
    """Yield field repairs derivable from the dirty row itself."""
    if table == "production_records":
        value = row["production_date"]
        if value and re.fullmatch(r"\d{2}/\d{2}/\d{4}", value):
            yield "production_date", datetime.strptime(value, "%d/%m/%Y").date().isoformat(), "non_iso_date"
        if row["good_count"] == "":
            good = parse_int(row["total_output"] or "", 64) - parse_int(row["rejected_count"] or "", 64)
            yield "good_count", str(good), "missing_derived_value"
    if table == "downtime_records":
        duration = minutes(parse_timestamp(row["start_time"] or ""),
                           parse_timestamp(row["end_time"] or ""))
        if duration > 0 and duration.is_integer() and row["downtime_min"] != str(int(duration)):
            yield "downtime_min", str(int(duration)), "duration_mismatch"


class Dataset:
    def __init__(self, db, schema, directory, challenge=False):
        self.db = db
        self.schema = schema
        self.directory = directory
        self.challenge = challenge
        self.tables = {}
        self.audit = []
        self.counts = []
        self.rejected = {}
        self.source_rows = {}
        db.execute((SQL / "tables.sql").read_text().format(schema=schema))
        if schema != "scenario":
            db.execute((SQL / "extensions.sql").read_text().format(schema=schema))

    def track(self, table, record_id, source, line_no, action, reason, detail,
              raw=None, field=None, previous=None, cleaned=None):
        self.audit.append({
            "source_table": table, "record_id": record_id, "source_path": source,
            "source_row": line_no, "action": action, "reason": reason, "detail": detail,
            "field": field, "previous_value": previous, "cleaned_value": cleaned,
            "original_row": json.dumps(raw, ensure_ascii=False) if raw is not None else None,
        })

    def insert(self, table, rows):
        if rows:
            self.db.register("source_batch", pd.DataFrame(rows))
            try:
                self.db.execute(f"INSERT INTO {self.schema}.{table} BY NAME SELECT * FROM source_batch")
            finally:
                self.db.unregister("source_batch")

    def load(self, table, path):
        columns = self.db.execute(f"DESCRIBE {self.schema}.{table}").fetchall()
        fields = [col[0] for col in columns]
        types = [(col[0], col[1]) for col in columns]
        primary = fields[0]
        keys = UNIQUE_KEYS.get(table, ())
        unique_values = set()
        accepted = self.tables[table] = {}
        rejected = self.rejected[table] = set()
        seen = set()
        actions = Counter()
        source = str(path.relative_to(self.directory))
        with path.open(newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames != fields:
                raise ValueError(f"{path}: unexpected CSV header")
            for line_no, raw in enumerate(reader, 2):
                actions["input"] += 1
                record_id = raw[primary]
                row = raw.copy()
                fixes = []
                try:
                    require(None not in raw and None not in raw.values(), "invalid_row_width",
                            "Input does not have the expected number of fields")
                    fingerprint = tuple(raw.values())
                    if self.challenge and fingerprint in seen:
                        actions["deduplicated"] += 1
                        self.track(table, record_id, source, line_no, "deduplicated",
                                   "exact_duplicate", "Removed an identical source row")
                        continue
                    seen.add(fingerprint)
                    require(record_id not in accepted, "duplicate_key", f"Duplicate {primary}")
                    if self.challenge:
                        try:
                            fixes = list(repair_fields(table, row))
                        except ValueError as exc:
                            raise InvalidRow("invalid_repair_inputs", str(exc)) from exc
                        for field, value, _ in fixes:
                            row[field] = value
                    typed = cast_row(row, types)
                    if table in VALIDATORS:
                        VALIDATORS[table](typed, self.tables)
                    unique = tuple(typed[key] for key in keys)
                    require(not keys or unique not in unique_values, "duplicate_grain",
                            f"Duplicate values for {', '.join(keys)}")
                except InvalidRow as exc:
                    dependent = (
                        raw.get("production_id") in self.rejected.get("production_records", set())
                        and table in ("downtime_records", "reject_records")
                    ) or (
                        table == "maintenance_records"
                        and raw.get("downtime_id") in self.rejected.get("downtime_records", set())
                    )
                    reason = "quarantined_parent" if exc.reason == "orphan_fk" and dependent else exc.reason
                    self.track(table, record_id, source, line_no, "quarantined", reason, str(exc), raw)
                    actions["quarantined"] += 1
                    rejected.add(record_id)
                    continue

                for field, value, reason in fixes:
                    self.track(table, record_id, source, line_no, "repaired", reason,
                               "Derived from fields in this source row", field=field,
                               previous=raw[field], cleaned=value)
                actions["repaired"] += bool(fixes)
                accepted[record_id] = typed
                self.source_rows[table, record_id] = (source, line_no, raw)
                unique_values.add(unique)
        self.counts.append({
            "source_table": table, "input_rows": actions["input"], "valid_rows": len(accepted),
            "repaired_rows": actions["repaired"], "deduplicated_rows": actions["deduplicated"],
            "quarantined_rows": actions["quarantined"],
        })
        self.insert(table, list(accepted.values()))

    def finish(self):
        issues = list(reconcile(self.tables))
        for table, record_id, reason, detail in issues:
            source, line_no, raw = self.source_rows[table, record_id]
            self.track(table, record_id, source, line_no, "quarantined", reason, detail, raw)
        if issues or (self.audit and not self.challenge):
            raise InvalidDataset(self.schema, self.audit)

    def store_audit(self):
        self.db.execute("""
            CREATE TABLE challenge.audit (
                source_table VARCHAR NOT NULL, record_id VARCHAR, source_path VARCHAR NOT NULL,
                source_row INTEGER NOT NULL, action VARCHAR NOT NULL, reason VARCHAR NOT NULL,
                detail VARCHAR NOT NULL, field VARCHAR, previous_value VARCHAR,
                cleaned_value VARCHAR, original_row JSON
            );
            CREATE TABLE challenge.load_counts (
                source_table VARCHAR PRIMARY KEY, input_rows BIGINT, valid_rows BIGINT,
                repaired_rows BIGINT, deduplicated_rows BIGINT, quarantined_rows BIGINT
            );
            CREATE VIEW challenge.quarantine AS
                SELECT source_table, record_id, source_path, source_row, reason, detail, original_row
                FROM challenge.audit WHERE action = 'quarantined';
        """)
        self.insert("load_counts", self.counts)
        self.insert("audit", self.audit)


class InvalidDataset(ValueError):
    def __init__(self, schema, audit):
        super().__init__(f"{schema}: source integrity checks failed")
        self.audit = audit


def load_dataset(db, schema, directory):
    dataset = Dataset(db, schema, directory, challenge=schema == "challenge")
    for table in MASTERS + FACTS + (() if schema == "scenario" else EXTENSIONS):
        path = directory / "raw" / f"{table}.csv"
        if table in FACTS and schema == "challenge":
            path = directory / "challenge" / path.name
        if table in FACTS and schema == "scenario":
            path = directory / "scenario" / path.name.replace("_records", "_after")
        dataset.load(table, path)
    dataset.finish()
    if dataset.challenge:
        dataset.store_audit()
    return dataset


def validate_pair(baseline, after, metadata):
    before_runs = {k: v for k, v in baseline.tables["production_records"].items()
                   if v["line_id"] == metadata["line_id"]
                   and metadata["start_date"] <= v["production_date"].isoformat() <= metadata["end_date"]}
    before_stops = {k: v for k, v in baseline.tables["downtime_records"].items()
                    if v["production_id"] in before_runs}
    after_runs, after_stops = (after.tables[name] for name in FACTS)
    if not before_runs or before_runs.keys() != after_runs.keys() or before_stops.keys() != after_stops.keys():
        raise ValueError("SC01: before and after run and event IDs must match the documented cohort")
    variable = {"actual_run_time_min", "downtime_min", "actual_cycle_time_sec",
                "total_output", "good_count", "rejected_count"}
    for key, before in before_runs.items():
        changed = after_runs[key]
        if any(changed[k] != v for k, v in before.items() if k not in variable):
            raise ValueError(f"SC01: fixed run fields changed for {key}")
        rate_minutes = before["actual_run_time_min"]
        operating_minutes = changed["actual_run_time_min"]
        old_output = before["total_output"]
        output = old_output
        good = before["good_count"]
        if rate_minutes > 0 and old_output > 0 and operating_minutes != rate_minutes:
            output = min(round(old_output * operating_minutes / rate_minutes),
                         floor(operating_minutes * 60 / before["ideal_cycle_time_sec"]))
            good = round(output * before["good_count"] / old_output)
        if (changed["total_output"], changed["good_count"]) != (output, good):
            raise ValueError(f"SC01: output or yield deviates from its paired run for {key}")
    for key, before in before_stops.items():
        expected = before.copy()
        if before["reason_code"] == "D02":
            duration = max(1, round(before["downtime_min"] * 0.6))
            expected.update(downtime_min=duration, end_time=before["start_time"] + timedelta(minutes=duration))
        if after_stops[key] != expected:
            raise ValueError(f"SC01: unexpected change to event {key}")


def verify_baseline_hashes(directory):
    controls = json.loads((ROOT / "docs/validation_summary_v2.json").read_text())
    for name, expected in controls["baseline_sha256"].items():
        actual = hashlib.sha256((directory / "raw" / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Original Bronze SHA-256 mismatch: {name}")


def build(database=DATABASE, directory=DATA, include_challenge=True):
    """Publish a complete database atomically after the writer closes."""
    database, directory = Path(database), Path(directory)
    database.parent.mkdir(parents=True, exist_ok=True)
    failure_report = database.with_suffix(".failed.json")
    try:
        with tempfile.TemporaryDirectory(prefix=".build-", dir=database.parent) as staging:
            temporary_db = Path(staging) / database.name
            with duckdb.connect(str(temporary_db), config={"threads": 2}) as db:
                baseline = load_dataset(db, "silver", directory)
                verify_baseline_hashes(directory)
                after = load_dataset(db, "scenario", directory)
                metadata = json.loads((directory / "scenario/scenario_metadata.json").read_text())
                validate_pair(baseline, after, metadata)
                if include_challenge:
                    load_dataset(db, "challenge", directory)
                db.execute((SQL / "gold.sql").read_text())
                components = (SQL / "components.sql").read_text()
                for schema, source in (("gold", "silver"), ("scenario", "scenario")):
                    db.execute(components.format(schema=schema, source=source))
                db.execute((SQL / "baseline_views.sql").read_text())
                if include_challenge:
                    db.execute(components.format(schema="challenge", source="challenge"))
                db.execute("CHECKPOINT")
            os.replace(temporary_db, database)
    except InvalidDataset as exc:
        failure_report.write_text(json.dumps(exc.audit, indent=2) + "\n", encoding="utf-8")
        raise ValueError(f"{exc}. Quarantined records: {failure_report}") from exc
    failure_report.unlink(missing_ok=True)
    return database


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DATABASE,
                        help="Destination DuckDB file")
    parser.add_argument("--skip-challenge", action="store_true",
                        help="Build baseline and SC01 only")
    args = parser.parse_args()
    path = build(args.database, include_challenge=not args.skip_challenge)
    print(f"Built validated DuckDB: {path}")


if __name__ == "__main__":
    main()
