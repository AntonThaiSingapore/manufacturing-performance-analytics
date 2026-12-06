"""Prepare the separate data quality audit for the methodology view."""

import pandas as pd

from src.presentation import number, percent


def challenge_payload(analytics):
    if not analytics.challenge_available():
        return None

    baseline = analytics.production().assign(dataset="Baseline")
    cleaned = analytics.production(dataset="challenge").assign(dataset="Cleaned challenge")
    audit = analytics.challenge_audit()
    counts = audit.action.value_counts()
    load_counts = analytics.challenge_counts()
    repaired = audit.loc[audit.action == "repaired", ["source_table", "source_row"]].drop_duplicates()
    facts = ("production_records", "downtime_records", "maintenance_records", "reject_records")
    downloads = [
        ("KPI coverage", "challenge_kpi_coverage", pd.concat([baseline, cleaned], ignore_index=True)),
        ("Load counts", "challenge_load_counts", load_counts),
        ("Audit", "challenge_audit", audit.drop(columns="original_row")),
        ("Quarantined rows", "challenge_quarantine", analytics.challenge_audit(quarantined=True)),
    ]
    downloads.extend((table.replace("_", " ").capitalize(), f"challenge_clean_{table}",
                      analytics.challenge_clean(table)) for table in facts)
    return {
        "metrics": [("Valid run coverage", percent(cleaned.loc[0, "runs"] / baseline.loc[0, "runs"])),
                    ("Deduplicated", number(counts.get("deduplicated", 0))),
                    ("Repaired", number(len(repaired))),
                    ("Quarantined", number(counts.get("quarantined", 0)))],
        "loads": load_counts.loc[load_counts.source_table.isin(facts),
                                 ["source_table", "input_rows", "valid_rows", "quarantined_rows"]].to_dict("records"),
        "downloads": [(label, f"{name}.csv", data.to_csv(index=False)) for label, name, data in downloads],
    }
