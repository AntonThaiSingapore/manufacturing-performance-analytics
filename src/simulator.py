"""A fixed-planned-time OEE projection."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Projection:
    oee: float
    oee_change_pp: float
    productive_hours: float
    productive_hours_change: float


def project_apq(availability, performance, quality, planned_minutes, baseline_oee):
    if any(not 0 <= ratio <= 1 for ratio in (availability, performance, quality, baseline_oee)):
        raise ValueError("A/P/Q and baseline OEE must be fractions in [0, 1]")
    if not planned_minutes > 0:
        raise ValueError("The projection requires positive planned production time")
    oee = availability * performance * quality
    hours = planned_minutes / 60
    return Projection(oee, (oee - baseline_oee) * 100, oee * hours, (oee - baseline_oee) * hours)
