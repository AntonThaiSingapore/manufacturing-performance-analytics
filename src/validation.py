"""Validate typed source rows and relationships before inserting them into DuckDB."""

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from math import floor, isfinite

from src.config import CONFIRMED_FAILURE_CODES

MASTERS = ("production_lines", "products", "operators", "shifts", "downtime_causes")
FACTS = ("production_records", "downtime_records")
EXTENSIONS = ("reject_causes", "maintenance_records", "reject_records")
SHIFT_LENGTH = 480
BREAK_LENGTH = 30
BREAK_OFFSET = timedelta(hours=4)
RUN_KEYS = {
    "shift_id": "shifts",
    "line_id": "production_lines",
    "product_id": "products",
    "operator_id": "operators",
}
UNIQUE_KEYS = {
    "production_records": ("production_date", "line_id", "shift_id"),
    "maintenance_records": ("downtime_id",),
    "reject_records": ("production_id", "reject_code"),
}


class InvalidRow(ValueError):
    """A recoverable source-row validation error with a stable audit reason."""

    def __init__(self, reason, detail):
        super().__init__(detail)
        self.reason = reason


def require(valid, reason, detail):
    if not valid:
        raise InvalidRow(reason, detail)


def minutes(start, end):
    return (end - start).total_seconds() / 60


def parse_date(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Expected YYYY-MM-DD")
    return datetime.strptime(value, "%Y-%m-%d").date()


def parse_time(value):
    if not re.fullmatch(r"\d{2}:\d{2}", value):
        raise ValueError("Expected HH:MM")
    return datetime.strptime(value, "%H:%M").time()


def parse_timestamp(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", value):
        raise ValueError("Expected YYYY-MM-DD HH:MM:SS in Singapore local time")
    return datetime.fromisoformat(value)


def parse_int(value, bits):
    if not re.fullmatch(r"[+-]?\d+", value):
        raise ValueError("Expected integer")
    result = int(value)
    if not -(2 ** (bits - 1)) <= result < 2 ** (bits - 1):
        raise ValueError("Integer outside the column range")
    return result


def parse_float(value):
    result = float(value)
    if not isfinite(result):
        raise ValueError("Expected finite number")
    return result


def parse_bool(value):
    return {"0": False, "1": True}[value]


PARSERS = {
    "VARCHAR": str,
    "DATE": parse_date,
    "TIME": parse_time,
    "TIMESTAMP": parse_timestamp,
    "INTEGER": lambda value: parse_int(value, 32),
    "BIGINT": lambda value: parse_int(value, 64),
    "DOUBLE": parse_float,
    "BOOLEAN": parse_bool,
}


def cast_row(raw, columns):
    typed = {}
    for name, kind in columns:
        value = raw[name]
        if name == "actual_cycle_time_sec" and value == "":
            typed[name] = None
            continue
        require(value is not None and value.strip(), "missing_value", name)
        try:
            typed[name] = PARSERS[kind](value)
        except (ValueError, KeyError) as exc:
            raise InvalidRow("invalid_value", f"{name}: {value!r} ({kind})") from exc
    return typed


def parent(tables, table, key, field):
    require(key in tables[table], "orphan_fk" if table in FACTS else "invalid_fk",
            f"{field}={key!r} missing from {table}")
    return tables[table][key]


def validate_run(row, tables):
    refs = {key: parent(tables, table, row[key], key) for key, table in RUN_KEYS.items()}
    shift = refs["shift_id"]
    start = datetime.combine(row["production_date"], shift["start_clock"])
    end = datetime.combine(row["production_date"], shift["end_clock"])
    if end <= start:
        end += timedelta(days=1)
    require((row["start_time"], row["end_time"]) == (start, end)
            and minutes(start, end) == row["shift_duration_min"] == SHIFT_LENGTH
            and row["planned_break_min"] == BREAK_LENGTH,
            "invalid_shift_window", "Expected the scheduled local shift and 30-minute break")

    planned = row["planned_run_time_min"]
    operating = row["actual_run_time_min"]
    downtime = row["downtime_min"]
    require(min(planned, operating, downtime) >= 0 and planned == operating + downtime
            and planned == row["shift_duration_min"] - row["planned_break_min"],
            "run_minutes_mismatch", "Shift, break, operating and downtime minutes disagree")

    cycle = row["ideal_cycle_time_sec"]
    require(cycle == refs["product_id"]["ideal_cycle_time_sec"] and cycle > 0,
            "invalid_ideal_cycle", "Run ideal cycle must match the product master")
    total, good, rejects = (row[k] for k in ("total_output", "good_count", "rejected_count"))
    require(min(total, good, rejects) >= 0 and total == good + rejects,
            "run_counts_mismatch", "Total must equal good plus rejected counts")
    require(row["planned_output"] == floor(planned * 60 / cycle)
            and total * cycle <= operating * 60 + 0.000001,
            "capacity_mismatch", "Output or ideal capacity disagrees with run time and cycle")
    actual = row["actual_cycle_time_sec"]
    require((actual is None if total == 0 else actual is not None and actual > 0
             and abs(actual - operating * 60 / total) <= 0.00000051),
            "actual_cycle_mismatch", "Actual cycle must match operating time / total output")


def validate_event(row, tables):
    run = parent(tables, "production_records", row["production_id"], "production_id")
    cause = parent(tables, "downtime_causes", row["reason_code"], "reason_code")
    start, end = row["start_time"], row["end_time"]
    require(run["start_time"] <= start < end <= run["end_time"], "invalid_event_window",
            "Event must be contained in the scheduled shift")
    break_start = run["start_time"] + BREAK_OFFSET
    break_end = break_start + timedelta(minutes=run["planned_break_min"])
    require(end <= break_start or start >= break_end, "scheduled_break_overlap",
            "Event intersects the excluded scheduled break")
    require(minutes(start, end) == row["downtime_min"], "duration_mismatch",
            "Recorded downtime differs from elapsed timestamp minutes")
    require(all(row[k] == cause[k] for k in ("downtime_cause", "category", "downtime_type")),
            "reason_metadata_mismatch", "Reported cause, category and type must match the master")


def validate_repair(row, tables):
    event = parent(tables, "downtime_records", row["downtime_id"], "downtime_id")
    run = tables["production_records"][event["production_id"]]
    require(row["line_id"] == run["line_id"], "repair_line_mismatch", "Repair line differs from run")
    require(row["failure_confirmed"] and row["maintenance_type"] == "Corrective"
            and event["reason_code"] in CONFIRMED_FAILURE_CODES,
            "invalid_failure_classification", "Only confirmed D02/D08 corrective repairs qualify")
    start, repair_start, repair_end, end = (row[k] for k in (
        "failure_start_time", "repair_start_time", "repair_end_time", "production_resume_time"
    ))
    require((start, end) == (event["start_time"], event["end_time"])
            and start <= repair_start < repair_end <= end,
            "invalid_repair_window", "Repair phases must be ordered within the linked failure")
    measured = (minutes(start, repair_start), minutes(repair_start, repair_end),
                minutes(repair_end, end), minutes(start, end))
    reported = tuple(row[k] for k in ("response_time_min", "repair_duration_min",
                                      "verification_time_min", "restoration_duration_min"))
    require(measured == reported, "repair_minutes_mismatch", "Repair phases must match timestamps")


def validate_reject(row, tables):
    parent(tables, "production_records", row["production_id"], "production_id")
    parent(tables, "reject_causes", row["reject_code"], "reject_code")
    require(row["reject_count"] >= 0, "negative_reject_count", "Reject counts must be nonnegative")


def validate_product(row, _tables):
    require(row["net_weight_g"] > 0 and row["ideal_cycle_time_sec"] > 0,
            "invalid_product_specification", "Net weight and ideal cycle must be positive")


def validate_shift(row, _tables):
    require(row["start_clock"] != row["end_clock"], "invalid_shift_clock", "Shift clocks must differ")


def validate_cause(row, _tables):
    require(row["downtime_type"] in ("Planned", "Unplanned"), "invalid_stop_type",
            "Expected Planned or Unplanned")


VALIDATORS = {
    "products": validate_product,
    "shifts": validate_shift,
    "downtime_causes": validate_cause,
    "production_records": validate_run,
    "downtime_records": validate_event,
    "maintenance_records": validate_repair,
    "reject_records": validate_reject,
}


def reconcile(tables):
    """Yield row-level integrity issues that require the full set of accepted rows."""
    by_run = defaultdict(list)
    for event in tables["downtime_records"].values():
        by_run[event["production_id"]].append(event)
    reject_counts = Counter()
    for bucket in tables.get("reject_records", {}).values():
        reject_counts[bucket["production_id"]] += bucket["reject_count"]
    for run_id, run in tables["production_records"].items():
        stops = sorted(by_run[run_id], key=lambda event: event["start_time"])
        for first, second in zip(stops, stops[1:]):
            if first["end_time"] > second["start_time"]:
                yield ("downtime_records", second["downtime_id"], "overlapping_events",
                       f"Overlaps {first['downtime_id']}")
        if sum(stop["downtime_min"] for stop in stops) != run["downtime_min"]:
            yield ("production_records", run_id, "downtime_sum_mismatch",
                   "Linked stop minutes do not sum to recorded run downtime")
        if "reject_records" in tables and reject_counts[run_id] != run["rejected_count"]:
            yield ("production_records", run_id, "reject_sum_mismatch",
                   "Linked reject bucket counts do not sum to recorded rejects")
    if "maintenance_records" in tables:
        linked = {row["downtime_id"] for row in tables["maintenance_records"].values()}
        for stop_id, stop in tables["downtime_records"].items():
            if stop["reason_code"] in CONFIRMED_FAILURE_CODES and stop_id not in linked:
                yield ("downtime_records", stop_id, "missing_confirmed_repair",
                       "Confirmed failure is missing its corrective repair record")
