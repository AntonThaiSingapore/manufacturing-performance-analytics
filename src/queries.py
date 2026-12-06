"""Read-only analytical queries. Filter values are bound before SQL aggregation."""

from dataclasses import dataclass, replace
from datetime import date

import duckdb

from src.config import DATABASE

PRODUCTION_KPIS = """unnest(gold.production_kpis(
    p_sec, r_sec, n_sec, f_sec, total_output, good_count, rejected_count, planned_output
))"""
RELIABILITY_COLUMNS = (
    "operating_asset_hours", "failures", "completed_repairs",
    "active_min", "restore_min", "response_min", "verify_min"
)
DIMENSIONS = {
    "day": ("production_date",),
    "month": ("date_trunc('month', production_date)::DATE AS month",),
    "line": ("line_id",),
    "shift": ("shift_id",),
    "product": ("product_id",),
    "line_shift": ("line_id", "shift_id"),
    "day_line": ("production_date", "line_id"),
    "day_shift": ("production_date", "shift_id"),
    "day_product": ("production_date", "product_id"),
    "day_line_shift": ("production_date", "line_id", "shift_id"),
    "downtime_type": ("downtime_type",),
    "reason": ("reason_code", "downtime_cause"),
    "reject": ("reject_code", "reject_cause"),
    "component": ("component_name",),
    "failure_mode": ("failure_mode",),
}
RUN_SOURCES = {
    "baseline": "gold.run_components", "challenge": "challenge.run_components",
    "before": "scenario.before_components", "after": "scenario.run_components",
}
LOOKUPS = (
    ("line_id", "production_lines", "line_name"),
    ("shift_id", "shifts", "shift_name"),
    ("product_id", "products", "product_name"),
)


@dataclass(frozen=True)
class Filters:
    start: date
    end: date
    lines: tuple[str, ...] | None = None
    shifts: tuple[str, ...] | None = None
    products: tuple[str, ...] | None = None

    def __post_init__(self):
        if self.start > self.end:
            raise ValueError("Start date must be on or before end date")

    def where(self):
        conditions = ["production_date BETWEEN ? AND ?"]
        parameters = [self.start, self.end]
        for (column, _, _), selected in zip(LOOKUPS, (self.lines, self.shifts, self.products)):
            if selected is None:
                continue
            if selected:
                placeholders = ", ".join("?" for _ in selected)
                conditions.append(f"{column} IN ({placeholders})")
                parameters.extend(selected)
            else:
                conditions.append("FALSE")
        return " AND ".join(conditions), parameters

    def period(self, start, end):
        return replace(self, start=start, end=end)


def group_select(group):
    expressions = DIMENSIONS[group] if group is not None else ()
    if not expressions:
        return "", ""
    positions = ", ".join(str(i) for i in range(1, len(expressions) + 1))
    return ", ".join(expressions) + ", ", f"GROUP BY {positions} ORDER BY {positions}"


def reliability_kpis(aggregate):
    args = ", ".join(f"sum({column})" if aggregate else column for column in RELIABILITY_COLUMNS)
    return f"unnest(gold.reliability_kpis({args}))"


class Analytics:
    def __init__(self, path=DATABASE):
        self.db = duckdb.connect(str(path), read_only=True, config={"threads": 2})

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def frame(self, sql, parameters=()):
        return self.db.execute(sql, list(parameters)).df()

    def scope(self):
        start, end = self.db.execute(
            "SELECT min(production_date), max(production_date) FROM silver.production_records"
        ).fetchone()
        lookups = {
            key: dict(self.db.execute(f"SELECT {key}, {label} FROM silver.{table} ORDER BY {key}").fetchall())
            for key, table, label in LOOKUPS
        }
        return start, end, lookups

    def production(self, filters=None, group=None, dataset="baseline"):
        where, params = filters.where() if filters else ("TRUE", [])
        columns, grouping = group_select(group)
        return self.frame(f"""
            SELECT {columns}{PRODUCTION_KPIS}
            FROM {RUN_SOURCES[dataset]} WHERE {where}
            {grouping}
        """, params)

    def run_details(self, filters):
        where, params = filters.where()
        return self.frame(f"""
            SELECT c.production_date, c.production_id, c.line_id, c.shift_id, c.product_id,
                   c.product_name, c.start_time, c.end_time, c.planned_run_time_min,
                   c.actual_run_time_min, c.downtime_min, c.planned_output, c.total_output,
                   c.good_count, c.rejected_count, k.availability, k.performance, k.weighted_quality, k.oee
            FROM (SELECT * FROM gold.run_components WHERE {where}) c
            JOIN gold.run_kpis k USING (production_id)
            ORDER BY c.production_date, c.start_time, c.line_id
        """, params)

    def event_details(self, filters, reason=None):
        where, params = filters.where()
        if reason is not None:
            where += " AND reason_code = ?"
            params.append(reason)
        return self.frame(f"""
            SELECT * FROM gold.stop_events WHERE {where} ORDER BY start_time, downtime_id
        """, params)

    def stops(self, filters, group="reason", reason=None):
        where, params = filters.where()
        if reason is not None:
            where += " AND reason_code = ?"
            params.append(reason)
        columns, grouping = group_select(group)
        return self.frame(f"""
            SELECT {columns}count(*) AS events, coalesce(sum(downtime_min), 0)::BIGINT AS minutes,
                   avg(downtime_min) AS mean_event_min
            FROM gold.stop_events WHERE {where} {grouping}
        """, params)

    def pareto(self, filters, kind, *, by_day=False):
        source, grouping, value, label = {
            "stop_duration": ("gold.stop_events", "reason_code, downtime_cause", "sum(downtime_min)", "downtime_cause"),
            "stop_frequency": ("gold.stop_events", "reason_code, downtime_cause", "count(*)", "downtime_cause"),
            "rejects": ("gold.reject_buckets", "reject_code, reject_cause", "sum(reject_count)", "reject_cause"),
            "components": ("gold.confirmed_repairs", "component_name", "count(*)", "component_name"),
            "failure_modes": ("gold.confirmed_repairs", "failure_mode", "count(*)", "failure_mode"),
        }[kind]
        where, params = filters.where()
        keys = f"production_date, {grouping}" if by_day else grouping
        partition = "PARTITION BY production_date" if by_day else ""
        order = f"production_date, value DESC, {grouping}" if by_day else f"value DESC, {grouping}"
        return self.frame(f"""
            WITH counts AS (
                SELECT {keys}, {value}::BIGINT AS value
                FROM {source} WHERE {where}
                GROUP BY {keys}
            )
            SELECT {keys}, value, gold.ratio(value, sum(value) OVER ({partition})) AS share,
                   gold.ratio(sum(value) OVER (
                        {partition} ORDER BY value DESC, {grouping} ROWS UNBOUNDED PRECEDING
                    ), sum(value) OVER ({partition})) AS cumulative_share
            FROM counts ORDER BY {order}
        """, params).rename(columns={label: "label"})

    def reliability(self, filters, group=None):
        where, params = filters.where()
        columns, grouping = group_select(group)
        return self.frame(f"""
            SELECT {columns}{reliability_kpis(aggregate=True)}
            FROM gold.reliability_components WHERE {where}
            {grouping}
        """, params)

    def rolling_reliability(self, filters):
        where, params = filters.where()
        daily = ", ".join(f"sum({name}) AS {name}" for name in RELIABILITY_COLUMNS)
        windows = ", ".join(f"sum(coalesce({name}, 0)) OVER rolling_window AS {name}"
                            for name in RELIABILITY_COLUMNS)
        return self.frame(f"""
            WITH days AS (
                SELECT day::DATE AS production_date
                FROM generate_series(?::DATE, ?::DATE, INTERVAL 1 DAY) AS series(day)
            ), exposure AS (
                SELECT production_date, {daily}
                FROM gold.reliability_components WHERE {where} GROUP BY production_date
            ), rolling AS (
                SELECT production_date, {windows}
                FROM days LEFT JOIN exposure USING (production_date)
                WINDOW rolling_window AS (ORDER BY production_date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW)
            )
            SELECT production_date, {reliability_kpis(aggregate=False)}
            FROM rolling ORDER BY production_date
        """, [filters.start, filters.end, *params])

    def repair_details(self, filters):
        where, params = filters.where()
        return self.frame(f"""
            SELECT * FROM gold.confirmed_repairs WHERE {where} ORDER BY failure_start_time, maintenance_id
        """, params)

    def case_stops(self):
        return self.frame("""
            SELECT 'Matched baseline' AS dataset, count(*) AS d02_events, sum(downtime_min) AS d02_minutes
            FROM scenario.before_events WHERE reason_code = 'D02'
            UNION ALL
            SELECT 'Simulated after', count(*), sum(downtime_min)
            FROM scenario.stop_events WHERE reason_code = 'D02'
            ORDER BY dataset
        """)

    def d04_projection(self, filters, recovery):
        if not 0 <= recovery <= 1:
            raise ValueError("D04 recovery must be a fraction from 0 to 1")
        where, params = filters.where()
        return self.frame(f"""
            WITH eligible AS (
                SELECT * FROM gold.run_components WHERE {where}
            ), savings AS (
                SELECT eligible.*, least(
                    coalesce(d.changeover_min, 0) * ? * 60.0,
                    downtime_min * 60.0, p_sec - r_sec
                ) AS saved_sec
                FROM eligible LEFT JOIN gold.d04_by_run d USING (production_id)
            ), projected AS (
                SELECT p_sec, r_sec + saved_sec AS r_sec,
                       n_sec + coalesce(gold.ratio(n_sec, r_sec), 0) * saved_sec AS n_sec,
                       f_sec + coalesce(gold.ratio(f_sec, r_sec), 0) * saved_sec AS f_sec,
                       (total_output + coalesce(gold.ratio(total_output, r_sec), 0) * saved_sec) AS total_output,
                       (good_count + coalesce(gold.ratio(good_count, r_sec), 0) * saved_sec) AS good_count,
                       (rejected_count + coalesce(gold.ratio(rejected_count, r_sec), 0) * saved_sec) AS rejected_count,
                       planned_output, saved_sec, r_sec AS baseline_r_sec
                FROM savings
            )
            SELECT {PRODUCTION_KPIS},
                   sum(good_count) AS projected_good_units,
                   sum(saved_sec) / 60 AS recovered_min,
                   sum(CASE WHEN baseline_r_sec = 0 THEN saved_sec ELSE 0 END) / 60
                       AS recovered_min_without_observed_speed
            FROM projected
        """, [*params, recovery])

    def challenge_available(self):
        return self.db.execute("""
            SELECT count(*) FROM information_schema.tables
            WHERE table_schema = 'challenge' AND table_name = 'load_counts'
        """).fetchone()[0] > 0

    def challenge_counts(self):
        return self.frame("SELECT * FROM challenge.load_counts ORDER BY source_table")

    def challenge_audit(self, quarantined=False):
        source = "challenge.quarantine" if quarantined else "challenge.audit"
        return self.frame(f"SELECT * FROM {source} ORDER BY source_table, source_row, reason")

    def challenge_clean(self, table):
        if table not in ("production_records", "downtime_records", "maintenance_records", "reject_records"):
            raise ValueError("Unsupported challenge export")
        return self.frame(f"SELECT * FROM challenge.{table} ORDER BY 1")
