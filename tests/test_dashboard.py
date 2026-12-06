import json
from datetime import date, timedelta

import pytest
from streamlit.testing.v1 import AppTest

from src.config import ROOT
from src.dashboard import ABOUT_SECONDS, DAY_SECONDS, WINDOW_DAYS
from src.export_dashboard import export_dashboard
from src.insights import Thresholds, evaluate
from src.queries import Filters


@pytest.fixture(scope="module")
def dashboard(database):
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("MANUFACTURING_DATABASE", str(database))
        return AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()


def dashboard_doc(dashboard):
    return dashboard.get("iframe")[0].proto.srcdoc


def test_static_export_matches_streamlit(dashboard, database, tmp_path):
    exported = export_dashboard(database, tmp_path / "dist" / "index.html")
    assert exported.read_text(encoding="utf-8") == dashboard_doc(dashboard)


@pytest.fixture(scope="module")
def payload(dashboard):
    doc = dashboard_doc(dashboard)
    return json.loads(doc.split('id="dashboard-data">', 1)[1].split("</script>", 1)[0])


def test_single_view_dashboard_served_with_requested_branding(dashboard, payload):
    assert not dashboard.exception
    assert not dashboard.sidebar.children
    assert [page["label"] for page in payload["pages"]] == [
        "Overview", "Shifts", "Products", "Rejects", "Downtime", "Reliability", "About"
    ]
    doc = dashboard_doc(dashboard).split('<script type="application/json"', 1)[0]
    assert "Singapore Plant" in doc and "Replay 7 days" not in doc
    assert 'id="frame-date"' in doc and 'id="week-range"' not in doc
    assert "Disclaimer: All datasets displayed in this application are synthetic and provided for sample showcase purposes only." in doc
    assert "<animateMotion" in doc
    assert doc.count("<math>") == 20
    assert len(payload["audit"]["downloads"]) == 8


def test_six_seven_day_animations_and_five_second_about(analytics, payload):
    assert payload["daySeconds"] == DAY_SECONDS == 1
    assert payload["aboutSeconds"] == ABOUT_SECONDS == 5
    latest = analytics.scope()[1]
    dates = [(latest - timedelta(days=offset)).isoformat() for offset in reversed(range(WINDOW_DAYS))]
    for page in payload["pages"][:-1]:
        frames = page["frames"]
        assert [frame["date"] for frame in frames] == dates
        assert len(frames) == 7
        sunday = next(frame for frame in frames if date.fromisoformat(frame["date"]).weekday() == 6)
        assert sunday["message"] == "No production recorded"
        assert not frames[-1]["message"]
    assert "frames" not in payload["pages"][-1]


def test_oee_frames_use_sql_grain(analytics, payload):
    _, latest, lookups = analytics.scope()
    last_day = Filters(latest, latest)
    for index, group, measure_axis in ((0, "line", "y"), (1, "shift", "y"), (2, "product", "x")):
        last = payload["pages"][index]["frames"][-1]
        identifier = f"{group}_id"
        daily = analytics.production(last_day, group).set_index(identifier).oee.to_dict()
        values = last["charts"][0][0][measure_axis]
        assert len(values) == len(lookups[identifier])
        for code, value in zip(lookups[identifier], values):
            assert value == (pytest.approx(daily[code]) if code in daily else None)
    overview = payload["pages"][0]["frames"][-1]
    assert overview["metrics"][0] == ["Plant OEE", "73.30%"]
    traces = overview["charts"][0]
    assert [trace["name"] for trace in traces] == ["All shifts", "Morning", "Afternoon", "Night"]
    breakdown = analytics.production(last_day, "line_shift")
    for trace, code in zip(traces[1:], ("S1", "S2", "S3")):
        assert trace["y"] == pytest.approx(breakdown.loc[breakdown.shift_id == code, "oee"].tolist())


def test_daily_reject_and_downtime_charts_reconcile(analytics, payload):
    reject_frames = payload["pages"][3]["frames"]
    loss_frames = payload["pages"][4]["frames"]
    for rejects, loss in zip(reject_frames, loss_frames):
        day = date.fromisoformat(rejects["date"])
        filters = Filters(day, day)
        ranking = analytics.pareto(filters, "rejects")
        reject_trace = rejects["charts"][0][0]
        assert reject_trace["x"] == ranking.value.tolist()
        assert reject_trace["customdata"] == pytest.approx(ranking.cumulative_share.tolist())
        stops = analytics.pareto(filters, "stop_duration").head(5)
        assert loss["charts"][1][0]["x"] == stops.value.tolist()
        planned = analytics.production(filters).iloc[0].planned_min
        if loss["message"]:
            assert loss["charts"][0][0]["y"] == [None] * 5
        else:
            waterfall = loss["charts"][0][0]["customdata"]
            assert waterfall[0] == pytest.approx(planned / 60)
            assert sum(waterfall[1:]) == pytest.approx(waterfall[0])


def test_reliability_animation_uses_daily_exposure_per_line(analytics, payload):
    frames = payload["pages"][5]["frames"]
    latest = analytics.scope()[1]
    daily = analytics.reliability(Filters(latest, latest), "line")
    assert frames[-1]["charts"][0][0]["y"] == pytest.approx(daily.failures_per_100_operating_hours.tolist())
    sunday = next(frame for frame in frames if date.fromisoformat(frame["date"]).weekday() == 6)
    assert sunday["charts"][0][0]["y"] == [None, None, None]


def test_insights_traceable_and_sample_guarded(analytics):
    available = date(2025, 1, 1)
    day = Filters(date(2025, 12, 31), date(2025, 12, 31))
    limited = evaluate(analytics, day, Thresholds(), available)
    assert "Insufficient data" in set(limited.status)
    selection = Filters(date(2025, 7, 1), date(2025, 9, 30))
    rules = Thresholds(oee_gap_pp=1.0)
    findings = evaluate(analytics, selection, rules, available)
    assert {"Investigate", "Within threshold"} <= set(findings.status)
    assert findings.equals(evaluate(analytics, selection, rules, available))
    assert all(findings[name].str.len().gt(0).all()
               for name in ("evidence", "comparison", "period", "threshold", "investigation"))
    prior = findings.loc[findings.rule == "OEE deterioration", "comparison"].iloc[0]
    assert "31 Mar 2025 to 30 Jun 2025" in prior
