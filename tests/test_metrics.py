from datetime import date, timedelta
from decimal import Decimal
from math import isclose

import numpy as np
import pandas as pd
import pytest

from src.queries import Filters, PRODUCTION_KPIS
from src.simulator import project_apq

YEAR = Filters(date(2025, 1, 1), date(2025, 12, 31))
LAST = YEAR.period(YEAR.end, YEAR.end)
PERCENT_FIELDS = {
    "availability_pct": "availability", "performance_pct": "performance",
    "quality_weighted_pct": "weighted_quality", "unit_yield_pct": "unit_yield", "oee_pct": "oee",
}


def independent_oee(rows):
    planned = sum(int(row["planned_run_time_min"]) for row in rows) * 60
    operating = sum(int(row["actual_run_time_min"]) for row in rows) * 60
    total = sum(int(row["total_output"]) for row in rows)
    good = sum(int(row["good_count"]) for row in rows)
    net_seconds = sum(Decimal(row["ideal_cycle_time_sec"]) * int(row["total_output"]) for row in rows)
    good_seconds = sum(Decimal(row["ideal_cycle_time_sec"]) * int(row["good_count"]) for row in rows)
    return {
        "runs": len(rows), "planned_min": planned / 60, "operating_min": operating / 60,
        "downtime_min": (planned - operating) / 60, "total_output": total, "good_count": good,
        "rejected_count": total - good, "availability": operating / planned,
        "performance": float(net_seconds / operating), "weighted_quality": float(good_seconds / net_seconds),
        "unit_yield": good / total, "oee": float(good_seconds / planned),
        "availability_loss_sec": planned - operating, "performance_loss_sec": float(operating - net_seconds),
        "quality_loss_sec": float(net_seconds - good_seconds), "fully_productive_sec": float(good_seconds),
    }


def compare_control(kpis, control):
    for name, value in control.items():
        if name in PERCENT_FIELDS:
            assert kpis[PERCENT_FIELDS[name]] * 100 == pytest.approx(value, abs=0.0001, rel=0)
        elif name.endswith("_sec"):
            assert kpis[name] == pytest.approx(value, abs=0.00001, rel=0)
        else:
            assert kpis[name] == value


def test_baseline_reconciles_to_reference_and_independent_python(analytics, bronze, controls):
    baseline = analytics.production(YEAR).iloc[0]
    independent = independent_oee(bronze["production_records"])
    compare_control(baseline, controls["baseline"])
    for field, value in independent.items():
        assert baseline[field] == pytest.approx(value, rel=1e-12, abs=1e-6)
    assert baseline.oee == pytest.approx(baseline.availability * baseline.performance * baseline.weighted_quality)
    assert baseline.weighted_quality != pytest.approx(baseline.unit_yield, abs=1e-6)
    assert 60 * baseline.planned_min == pytest.approx(sum(baseline[field] for field in (
        "availability_loss_sec", "performance_loss_sec", "quality_loss_sec", "fully_productive_sec"
    )))
    for table, control in (("downtime_records", "baseline_downtime_records"),
                           ("maintenance_records", "maintenance_records"),
                           ("reject_records", "reject_records"), ("reject_causes", "reject_causes")):
        assert analytics.db.execute(f"SELECT count(*) FROM silver.{table}").fetchone()[0] == controls[control]


def test_daily_controls_and_weighting_for_filtered_runs(analytics, bronze):
    daily = analytics.production(LAST).iloc[0]
    assert daily.oee * 100 == pytest.approx(73.2967, abs=0.0001, rel=0)
    for grain, expected in (
        ("shift", [71.8969, 72.7886, 75.2046]), ("line", [78.4481, 71.8380, 69.6040]),
    ):
        found = analytics.production(LAST, group=grain)
        np.testing.assert_allclose(found.oee * 100, expected, atol=0.0001, rtol=0)
    matching = Filters(date(2025, 7, 1), date(2025, 7, 31), ("L02",), ("S2",), ("P003", "P004"))
    subset = [r for r in bronze["production_records"] if "2025-07-01" <= r["production_date"] <= "2025-07-31"
              and r["line_id"] == "L02" and r["shift_id"] == "S2" and r["product_id"] in ("P003", "P004")]
    expected = independent_oee(subset)
    actual = analytics.production(matching).iloc[0]
    assert actual.oee == pytest.approx(expected["oee"])
    assert actual.runs == len(subset)
    assert actual.total_output == expected["total_output"]
    assert analytics.run_details(matching).production_id.tolist() == [r["production_id"] for r in subset]


def test_run_one_reconciles_without_fact_join_fanout(analytics, bronze):
    result = analytics.db.execute("SELECT oee FROM gold.run_kpis WHERE production_id='RUN-00001'").fetchone()
    assert result[0] == pytest.approx(21861 / 27000)
    assert analytics.event_details(YEAR).shape[0] == len(bronze["downtime_records"])
    assert analytics.repair_details(YEAR).shape[0] == len(bronze["maintenance_records"])
    assert analytics.db.execute("SELECT count(*) FROM gold.reliability_components").fetchone()[0] == 2817
    assert analytics.stops(YEAR, group=None).iloc[0].minutes == analytics.production(YEAR).iloc[0].downtime_min
    assert analytics.stops(YEAR, group=None, reason="D04").iloc[0].events == sum(
        event["reason_code"] == "D04" for event in bronze["downtime_records"]
    )


@pytest.mark.parametrize("kind", ["stop_duration", "stop_frequency", "rejects", "components", "failure_modes"])
def test_pareto_order_and_cumulative_share(analytics, kind):
    pareto = analytics.pareto(YEAR, kind)
    assert pareto.value.is_monotonic_decreasing
    assert pareto.cumulative_share.is_monotonic_increasing
    assert pareto.cumulative_share.iloc[-1] == pytest.approx(1)
    np.testing.assert_allclose(pareto.cumulative_share, pareto.value.cumsum() / pareto.value.sum())


def test_reject_totals_and_filtered_buckets(analytics, controls):
    ranked = analytics.pareto(YEAR, "rejects")
    assert dict(zip(ranked.reject_code, ranked.value)) == controls["reject_totals_by_code"]
    filtered = Filters(date(2025, 12, 1), YEAR.end, ("L02",), ("S3",), ("P004",))
    assert analytics.pareto(filtered, "rejects").value.sum() == analytics.production(filtered).iloc[0].rejected_count


def test_empty_selections_and_parameter_binding(analytics):
    for filters in (Filters(date(2025, 1, 5), date(2025, 1, 5)), Filters(YEAR.start, YEAR.end, ()),
                    Filters(YEAR.start, YEAR.end, ("L02' OR TRUE --",))):
        baseline = analytics.production(filters).iloc[0]
        assert baseline.runs == 0 and pd.isna(baseline.oee) and pd.isna(baseline.availability)
        assert analytics.production(filters, "day").empty
        assert analytics.event_details(filters).empty
        reliability = analytics.reliability(filters).iloc[0]
        assert reliability.failures == 0 and pd.isna(reliability.mtbf_hours)
        assert pd.isna(reliability.failures_per_100_operating_hours)


def test_zero_output_and_zero_failure_ratios(analytics):
    values = analytics.frame(f"""
        SELECT {PRODUCTION_KPIS}
        FROM (VALUES (27000, 0, 0, 0, 0, 0, 0, 27000))
            AS run(p_sec, r_sec, n_sec, f_sec, total_output, good_count, rejected_count, planned_output)
    """).iloc[0]
    assert values.oee == 0 and values.availability == 0
    assert pd.isna(values.performance) and pd.isna(values.weighted_quality) and pd.isna(values.unit_yield)
    zero_failures = analytics.frame(
        "SELECT unnest(gold.reliability_kpis(15.0, 0, 0, 0, 0, 0, 0))"
    ).iloc[0]
    assert zero_failures.failures_per_100_operating_hours == 0
    assert pd.isna(zero_failures.mtbf_hours) and pd.isna(zero_failures.mttr_active_min)


@pytest.mark.parametrize("line", ["ALL", "L01", "L02", "L03"])
def test_reliability_controls_and_independent_exposure(analytics, bronze, controls, line):
    filters = Filters(YEAR.start, YEAR.end, None if line == "ALL" else (line,))
    runs = [r for r in bronze["production_records"] if line == "ALL" or r["line_id"] == line]
    repairs = [r for r in bronze["maintenance_records"] if line == "ALL" or r["line_id"] == line]
    exposure = sum(int(run["actual_run_time_min"]) for run in runs) / 60
    result = analytics.reliability(filters).iloc[0]
    for field, value in controls["reliability"][line].items():
        assert result[field] == pytest.approx(value, abs=0.000001, rel=0)
    assert result.operating_asset_hours == pytest.approx(exposure)
    assert result.failures == result.completed_repairs == len(repairs)
    assert result.mtbf_hours == pytest.approx(exposure / len(repairs))
    assert result.failures_per_100_operating_hours == pytest.approx(100 * len(repairs) / exposure)
    for key, column in (("mttr_active_min", "repair_duration_min"), ("mean_restore_min", "restoration_duration_min"),
                        ("mean_response_min", "response_time_min"), ("mean_verification_min", "verification_time_min")):
        assert result[key] == pytest.approx(sum(int(r[column]) for r in repairs) / len(repairs))


def test_rolling_uses_calendar_days_and_honors_scope(analytics):
    filters = Filters(date(2025, 11, 15), date(2025, 12, 31), ("L02",), ("S3",), ("P004",))
    rolling = analytics.rolling_reliability(filters)
    assert len(rolling) == (filters.end - filters.start).days + 1
    assert pd.Timestamp("2025-11-16") in set(rolling.production_date)  # Sunday
    closing = analytics.reliability(filters.period(filters.end - timedelta(days=29), filters.end)).iloc[0]
    for field in ("operating_asset_hours", "failures", "mtbf_hours", "mttr_active_min"):
        assert rolling.iloc[-1][field] == pytest.approx(closing[field])
    monthly = analytics.reliability(filters, "month")
    assert monthly.failures.sum() == analytics.reliability(filters).iloc[0].failures


def test_simulators_use_planned_time_and_observed_run_speed(analytics, bronze):
    summary = analytics.production(YEAR).iloc[0]
    result = project_apq(0.9, 0.95, 0.98, summary.planned_min, summary.oee)
    assert result.oee == pytest.approx(0.8379)
    assert result.oee_change_pp == pytest.approx(100 * (0.8379 - summary.oee))
    assert result.productive_hours_change == pytest.approx(
        summary.planned_min / 60 * (0.8379 - summary.oee)
    )
    result = analytics.d04_projection(YEAR, 0).iloc[0]
    assert result.oee == pytest.approx(summary.oee) and result.recovered_min == 0

    by_run = {r["production_id"]: r for r in bronze["production_records"]}
    d04 = [event for event in bronze["downtime_records"] if event["reason_code"] == "D04"]
    expected_saving = sum(int(event["downtime_min"]) for event in d04)
    growth = sum(int(event["downtime_min"]) * int(by_run[event["production_id"]]["good_count"])
                 / int(by_run[event["production_id"]]["actual_run_time_min"]) for event in d04)
    result = analytics.d04_projection(YEAR, 1).iloc[0]
    assert result.recovered_min == expected_saving
    assert result.projected_good_units == pytest.approx(summary.good_count + growth)
    assert result.planned_min == summary.planned_min and result.operating_min <= result.planned_min
    assert result.performance <= 1 and result.weighted_quality <= 1
    assert result.oee > summary.oee
    with pytest.raises(ValueError, match="fraction"):
        analytics.d04_projection(YEAR, 1.01)
    with pytest.raises(ValueError, match="fractions"):
        project_apq(1.01, 1, 1, 450, 0.8)
    assert isclose(project_apq(0, 1, 1, 450, 0.8).oee, 0)
