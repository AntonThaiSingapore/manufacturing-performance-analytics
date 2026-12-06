"""Deterministic manufacturing observations with explicit evidence and guardrails."""

from dataclasses import asdict, dataclass, replace
from datetime import timedelta

import pandas as pd


@dataclass(frozen=True)
class Thresholds:
    min_runs: int = 10
    min_failures: int = 5
    min_asset_hours: float = 24.0
    min_changeovers: int = 5
    oee_gap_pp: float = 3.0
    repair_gap_min: float = 2.0
    top_share_pct: float = 20.0
    changeover_min: float = 25.0


@dataclass(frozen=True)
class Finding:
    rule: str
    status: str
    period: str
    evidence: str
    comparison: str
    threshold: str
    investigation: str


GROUPS = (
    ("line", "line_id", "lines", "Line"),
    ("shift", "shift_id", "shifts", "Shift"),
    ("product", "product_id", "products", "Product"),
)
MIX_CHECK = "Compare like product, line and shift combinations. The current grouping can reflect mix and assignment."


def evaluate(analytics, filters, thresholds, available_since):
    findings = []
    period = f"{filters.start:%d %b %Y} to {filters.end:%d %b %Y}"

    def add(rule, status, evidence, comparison, threshold, investigation):
        findings.append(Finding(rule, status, period, evidence, comparison, threshold, investigation))

    current = analytics.production(filters).iloc[0]
    n = thresholds.min_runs
    gap = thresholds.oee_gap_pp
    run_limit = f"At least {n} runs per sample and a gap of {gap:g} pp"
    for group, key, attribute, label in GROUPS:
        groups = analytics.production(filters, group)
        eligible = groups[groups.runs.ge(n) & groups.oee.notna()].sort_values(["oee", key])
        if len(eligible) < 2:
            add(f"{label} OEE gap", "Insufficient data",
                f"{len(eligible)} qualifying groups out of {len(groups)}", "Other qualifying groups",
                run_limit, MIX_CHECK)
            continue
        weak = eligible.iloc[0]
        others = tuple(eligible.iloc[1:][key])
        reference = analytics.production(replace(filters, **{attribute: others})).iloc[0]
        difference = (reference.oee - weak.oee) * 100
        add(f"{label} OEE gap", "Investigate" if difference >= gap else "Within threshold",
            f"{weak[key]} at {weak.oee:.2%} across {weak.runs:,.0f} runs",
            f"{reference.oee:.2%} across {reference.runs:,.0f} other qualifying runs. Gap {difference:.2f} pp",
            run_limit, MIX_CHECK)

    loss_names = {
        "availability_loss_sec": ("Availability", "Inspect stop codes and event durations for the selected runs."),
        "performance_loss_sec": ("Performance", "Check speed settings and collect finer-grained cycle and short-stop data."),
        "quality_loss_sec": ("Quality", "Review reject records, inspection settings and product conditions."),
    }
    if current.runs < n or pd.isna(current.planned_min) or current.planned_min <= 0:
        add("Largest loss", "Insufficient data", f"{current.runs:,.0f} runs",
            "Equivalent ideal seconds", f"At least {n} runs and positive planned time",
            "Expand the selected exposure to compare losses.")
    else:
        largest = max(loss_names, key=lambda field: current[field])
        label, action = loss_names[largest]
        comparison = ", ".join(f"{name} {current[field] / 3600:,.2f} h"
                               for field, (name, _) in loss_names.items() if field != largest)
        add("Largest loss", "Investigate" if current[largest] > 0 else "Within threshold",
            f"{label} {current[largest] / 3600:,.2f} h across {current.runs:,.0f} runs",
            comparison, f"At least {n} runs and a positive loss", action)

    for kind, label, unit, action in (
        ("stop_duration", "Leading stop reason", "min", "Review event logs and the equipment or setup conditions tied to this reason."),
        ("rejects", "Leading reject reason", "sachets", "Review inspection records and confirm primary reason coding."),
    ):
        ranked = analytics.pareto(filters, kind)
        cutoff = thresholds.top_share_pct
        minimum = f"At least {n} runs and {cutoff:g}% of the measured total"
        if current.runs < n or ranked.empty or ranked.value.sum() == 0:
            add(label, "Insufficient data", f"{current.runs:,.0f} runs and {ranked.value.sum():,} {unit}",
                "All recorded reasons in the selection", minimum, action)
            continue
        top = ranked.iloc[0]
        if "sealing" in top.label.lower():
            action = "Check jaw temperature, alignment and seal-test records for comparable runs."
        add(label, "Investigate" if top.share * 100 >= cutoff else "Within threshold",
            f"{top.label} accounts for {top.value:,} {unit} ({top.share:.1%})",
            f"{ranked.value.sum():,} {unit} across all reasons and {current.runs:,.0f} runs", minimum, action)

    previous_end = filters.start - timedelta(days=1)
    previous_start = previous_end - (filters.end - filters.start)
    previous_period = f"{previous_start:%d %b %Y} to {previous_end:%d %b %Y}"
    prior = analytics.production(filters.period(previous_start, previous_end)).iloc[0]
    if (previous_start < available_since or min(current.runs, prior.runs) < n
            or pd.isna(current.oee) or pd.isna(prior.oee)):
        add("OEE deterioration", "Insufficient data", f"Current sample has {current.runs:,.0f} runs",
            f"Prior window {previous_period} has {prior.runs:,.0f} available runs", run_limit,
            "Select two fully covered adjacent periods with comparable run exposure.")
    else:
        difference = (prior.oee - current.oee) * 100
        add("OEE deterioration", "Investigate" if difference >= gap else "Within threshold",
            f"Current OEE {current.oee:.2%} over {current.runs:,.0f} runs",
            f"{previous_period} OEE {prior.oee:.2%} over {prior.runs:,.0f} runs. Change {-difference:+.2f} pp",
            run_limit, "Compare loss components and check product, line and shift mix in each period.")

    changeovers = analytics.stops(filters, group="line", reason="D04")
    sampled = changeovers[changeovers.events.ge(thresholds.min_changeovers)]
    change_limit = (f"At least {thresholds.min_changeovers} D04 events per line. "
                    f"Mean duration above {thresholds.changeover_min:g} min")
    if sampled.empty:
        add("Changeover duration", "Insufficient data", f"{changeovers.events.sum():,} D04 events",
            "Per-line mean against an illustrative duration threshold", change_limit,
            "Expand the period or line selection to compare changeovers.")
    else:
        worst = sampled.sort_values(["mean_event_min", "line_id"], ascending=[False, True]).iloc[0]
        difference = worst.mean_event_min - thresholds.changeover_min
        add("Changeover duration", "Investigate" if difference > 0 else "Within threshold",
            f"{worst.line_id} averaged {worst.mean_event_min:.2f} min over {worst.events:,} events",
            f"{difference:+.2f} min vs threshold", change_limit,
            "Observe setup activities and evaluate SMED while preserving sanitation and safety steps.")

    repairs = analytics.reliability(filters, "line")
    qualified = repairs[
        repairs.completed_repairs.ge(thresholds.min_failures)
        & repairs.operating_asset_hours.ge(thresholds.min_asset_hours)
        & repairs.mttr_active_min.notna()
    ].sort_values(["mttr_active_min", "line_id"], ascending=[False, True])
    repair_limit = (f"At least {thresholds.min_failures} repairs and {thresholds.min_asset_hours:g} asset-hours "
                    f"per line. Gap at least {thresholds.repair_gap_min:g} min")
    if len(qualified) < 2:
        add("Active repair duration", "Insufficient data",
            f"{len(qualified)} qualifying lines out of {len(repairs)}", "Pooled mean of other qualifying lines",
            repair_limit, "Expand exposure to compare completed repairs and failure modes.")
    else:
        slow = qualified.iloc[0]
        reference = analytics.reliability(replace(filters, lines=tuple(qualified.iloc[1:].line_id))).iloc[0]
        difference = slow.mttr_active_min - reference.mttr_active_min
        add("Active repair duration", "Investigate" if difference >= thresholds.repair_gap_min else "Within threshold",
            f"{slow.line_id} averaged {slow.mttr_active_min:.2f} min across {slow.completed_repairs:,.0f} repairs "
            f"and {slow.operating_asset_hours:,.1f} asset-hours",
            f"Other qualifying lines averaged {reference.mttr_active_min:.2f} min across "
            f"{reference.completed_repairs:,.0f} repairs and {reference.operating_asset_hours:,.1f} asset-hours. "
            f"Gap {difference:+.2f} min",
            repair_limit, "Compare active repair phases within the same component and failure mode.")

    return pd.DataFrame(asdict(finding) for finding in findings)
