"""Read-only daily snapshots for the six animated dashboard pages."""

from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go

from src.presentation import INK, MUTED, PALETTE, number, percent

OEE_AXIS = {"title": {"text": "OEE"}, "tickformat": ".0%", "range": [0, 1.14], "dtick": .25}


def calendar(window):
    return [window.start + timedelta(days=offset)
            for offset in range((window.end - window.start).days + 1)]


def on_date(data, day):
    return data[data.production_date == pd.Timestamp(day)]


def daily_rows(data, day, identifier, codes):
    return on_date(data, day).set_index(identifier).reindex(codes)


def snapshot(day, has_data, *traces, metrics=(), message=""):
    if not has_data:
        message = "No production recorded"
    return {"date": day.isoformat(), "charts": traces, "metrics": metrics, "message": message}


def page(frames, *panels, note=""):
    return {"frames": frames, "panels": panels, "note": note}


def panel(title, layout, vertical=False):
    return {"title": title, "layout": layout, "vertical": vertical}


def overview(analytics, window, lookups):
    lines = {code: name.replace("Packing ", "") for code, name in lookups["line_id"].items()}
    labels = list(lines.values())
    by_line = analytics.production(window, "day_line")
    by_shift = analytics.production(window, "day_line_shift")
    all_runs = analytics.production(window, "day")
    metric_fields = (("Plant OEE", "oee"), ("Availability", "availability"),
                     ("Performance", "performance"), ("Weighted quality", "weighted_quality"))

    frames = []
    for day in calendar(window):
        totals = daily_rows(by_line, day, "line_id", lines).oee
        traces = [go.Bar(
            x=labels, y=totals.tolist(), name="All shifts", marker_color=PALETTE[0],
            text=totals.map(lambda value: f"{value:.0%}" if pd.notna(value) else "").tolist(),
            textposition="outside", textfont={"color": INK},
            hovertemplate="%{x}<br>All shifts %{y:.2%}<extra></extra>",
        )]
        for color, (code, shift) in zip(PALETTE[1:], lookups["shift_id"].items()):
            values = daily_rows(by_shift[by_shift.shift_id == code], day, "line_id", lines).oee
            traces.append(go.Bar(x=labels, y=values.tolist(), name=shift, marker_color=color,
                                 hovertemplate=f"%{{x}}<br>{shift} %{{y:.2%}}<extra></extra>"))
        plant = on_date(all_runs, day)
        values = [(label, percent(plant[field].iloc[0]) if len(plant) else "N/A")
                  for label, field in metric_fields]
        frames.append(snapshot(day, not plant.empty, traces, metrics=values))
    layout = {"barmode": "group", "bargap": .28, "bargroupgap": .12, "yaxis": OEE_AXIS, "showlegend": True}
    return page(frames, panel("Line OEE and shift breakdown", layout, vertical=True))


def group_oee(analytics, window, lookups, dimension):
    identifier = f"{dimension}_id"
    groups = lookups[identifier]
    horizontal = dimension == "product"
    labels = [name.removesuffix(" Coffee") if horizontal else name for name in groups.values()]
    series = analytics.production(window, f"day_{dimension}")
    frames = []
    for day in calendar(window):
        records = daily_rows(series, day, identifier, groups)
        values = records.oee.tolist()
        axes = {"x": values, "y": labels} if horizontal else {"x": labels, "y": values}
        hover_axis = "x" if horizontal else "y"
        trace = go.Bar(
            **axes, orientation="h" if horizontal else "v", marker_color=PALETTE[:len(groups)],
            text=records.oee.map(lambda value: f"{value:.1%}" if pd.notna(value) else "").tolist(),
            textposition="outside", textfont={"color": INK}, cliponaxis=False,
            customdata=list(zip(groups.values(), records.runs.tolist())),
            hovertemplate=f"%{{customdata[0]}}<br>OEE %{{{hover_axis}:.2%}}<br>"
                          "%{customdata[1]:,.0f} runs<extra></extra>",
        )
        frames.append(snapshot(day, records.runs.notna().any(), [trace]))

    if horizontal:
        layout = {"bargap": .4, "xaxis": OEE_AXIS,
                  "yaxis": {"categoryorder": "array", "categoryarray": labels, "autorange": "reversed"}}
        return page(frames, panel("Daily OEE across products", layout))
    return page(frames, panel("Morning, afternoon and night", {"bargap": .4, "yaxis": OEE_AXIS}, vertical=True),
                note="Night shift belongs to its start date.")


def shifts(analytics, window, lookups):
    return group_oee(analytics, window, lookups, "shift")


def products(analytics, window, lookups):
    return group_oee(analytics, window, lookups, "product")


def rejects(analytics, window, _lookups):
    by_day = analytics.production(window, "day")
    ranking = analytics.pareto(window, "rejects", by_day=True)
    frames = []
    for day in calendar(window):
        production = on_date(by_day, day)
        reasons = on_date(ranking, day)
        trace = go.Bar(
            x=reasons.value.tolist(), y=reasons.label.tolist(), orientation="h",
            marker_color=[PALETTE[0], *([PALETTE[1]] * max(0, len(reasons) - 1))],
            text=[f"{count:,} · {share:.1%}" for count, share in zip(reasons.value, reasons.share)],
            textposition="outside", textfont={"color": INK}, cliponaxis=False,
            customdata=reasons.cumulative_share.tolist(),
            hovertemplate="%{y}<br>%{x:,} rejected sachets<br>Cumulative share %{customdata:.1%}<extra></extra>",
        )
        record = production.iloc[0] if len(production) else {}
        metrics = [("Rejected sachets", number(record.get("rejected_count"))),
                   ("Unit reject rate", percent(record.get("reject_rate"))),
                   ("Unit yield", percent(record.get("unit_yield")))]
        message = "No rejects recorded" if reasons.empty or not reasons.value.sum() else ""
        frames.append(snapshot(day, not production.empty, [trace], metrics=metrics, message=message))

    upper = max(1, ranking.value.max() * 1.48) if len(ranking) else 1
    layout = {"bargap": .39, "xaxis": {"title": {"text": "Rejected sachets"}, "range": [0, upper]},
              "yaxis": {"autorange": "reversed", "type": "category"}}
    return page(frames, panel("Daily rejects by reason", layout))


def time_waterfall(record):
    losses = [record.get(field, 0) / 3600 for field in
              ("availability_loss_sec", "performance_loss_sec", "quality_loss_sec")]
    planned = record.get("planned_min", 0) / 60
    productive = record.get("fully_productive_sec", 0) / 3600
    return go.Waterfall(
        x=["Planned", "Availability", "Speed", "Quality", "Productive"],
        y=[planned, *(-loss for loss in losses), 0] if planned else [None] * 5,
        measure=["absolute", "relative", "relative", "relative", "total"],
        customdata=[planned, *losses, productive],
        texttemplate="%{customdata:,.1f}", textposition="outside", textfont={"color": INK},
        hovertemplate="%{x}<br>%{customdata:,.2f} h<extra></extra>",
        decreasing={"marker": {"color": PALETTE[2]}}, totals={"marker": {"color": PALETTE[0]}},
        connector={"line": {"color": MUTED}},
    )


def downtime(analytics, window, _lookups):
    by_day = analytics.production(window, "day")
    ranked = analytics.pareto(window, "stop_duration", by_day=True)
    frames = []
    for day in calendar(window):
        production = on_date(by_day, day)
        top = on_date(ranked, day).head(5)
        stops = go.Bar(
            x=top.value.tolist(), y=top.reason_code.tolist(), orientation="h",
            text=top.label.tolist(), textposition="auto", textfont={"color": INK},
            customdata=top.share.tolist(), marker_color="#526EAA",
            hovertemplate="%{y} · %{text}<br>%{x:,} min · %{customdata:.1%} of downtime<extra></extra>",
        )
        waterfall = time_waterfall(production.iloc[0] if len(production) else {})
        frames.append(snapshot(day, not production.empty, [waterfall], [stops]))

    hours = (by_day.planned_min.max() / 60) * 1.19 if len(by_day) else 1
    minutes = ranked.value.max() * 1.42 if len(ranked) else 1
    return page(
        frames,
        panel("Planned to productive time", {"yaxis": {"title": {"text": "Equivalent hours"}, "range": [0, hours]}},
              vertical=True),
        panel("Leading downtime causes", {"bargap": .33,
              "xaxis": {"title": {"text": "Downtime minutes"}, "range": [0, minutes]},
              "yaxis": {"autorange": "reversed", "type": "category"}}),
    )


def reliability(analytics, window, lookups):
    exposure = analytics.reliability(window, "day")
    lines = {code: name.replace("Packing ", "") for code, name in lookups["line_id"].items()}
    series = analytics.reliability(window, "day_line")
    rate = "failures_per_100_operating_hours"
    maximum = series[rate].max()
    upper_bound = max(1.0, maximum * 1.28) if pd.notna(maximum) else 1.0
    frames = []
    for day in calendar(window):
        rows = daily_rows(series, day, "line_id", lines)
        details = [[number(hours, 1, " h"), number(failures), number(mtbf, 1, " h"),
                    number(mttr, 1, " min"), number(restore, 1, " min")]
                   for hours, failures, mtbf, mttr, restore in zip(
                       rows.operating_asset_hours, rows.failures, rows.mtbf_hours,
                       rows.mttr_active_min, rows.mean_restore_min)]
        trace = go.Bar(
            x=list(lines.values()), y=rows[rate].tolist(), marker_color=PALETTE[:len(lines)],
            text=rows[rate].map(lambda value: f"{value:.1f}" if pd.notna(value) else "").tolist(),
            textposition="outside", textfont={"color": INK}, customdata=details,
            hovertemplate=("%{x}<br>%{y:.2f} failures per 100 asset-hours"
                           "<br>Exposure %{customdata[0]}<br>Confirmed failures %{customdata[1]}"
                           "<br>MTBF %{customdata[2]}<br>Active MTTR %{customdata[3]}"
                           "<br>Restoration %{customdata[4]}<extra></extra>"),
        )
        summary = on_date(exposure, day)
        record = summary.iloc[0] if len(summary) else {}
        metrics = [("Confirmed failures", number(record.get("failures"))),
                   ("MTBF", number(record.get("mtbf_hours"), 1, " h")),
                   ("Active MTTR", number(record.get("mttr_active_min"), 1, " min")),
                   ("Mean restoration", number(record.get("mean_restore_min"), 1, " min"))]
        frames.append(snapshot(day, rows.operating_asset_hours.notna().any(), [trace], metrics=metrics))

    layout = {"bargap": .42, "yaxis": {"title": {"text": "Failures per 100 asset-hours"}, "range": [0, upper_bound]}}
    return page(frames, panel("Confirmed failure rate by line", layout, vertical=True),
                note="D02 and D08 confirmed failures. Exposure follows the parent run’s production date.")
