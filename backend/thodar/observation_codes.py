"""Accepted observation types and their units.

This is a structural check only (right kind of value, right unit). It holds
no clinical reference ranges or alert thresholds: those need a cited source
and arrive in a later phase.
"""
from __future__ import annotations

NUMERIC = "numeric"
TEXT = "text"

# code -> (kind, allowed units)
OBSERVATION_CODES: dict[str, tuple[str, tuple[str, ...]]] = {
    "heart_rate": (NUMERIC, ("bpm",)),
    "spo2": (NUMERIC, ("%",)),
    "temperature": (NUMERIC, ("degC",)),
    "resp_rate": (NUMERIC, ("breaths/min",)),
    "bp_systolic": (NUMERIC, ("mmHg",)),
    "bp_diastolic": (NUMERIC, ("mmHg",)),
    "blood_glucose": (NUMERIC, ("mg/dL", "mmol/L")),
    "body_weight": (NUMERIC, ("kg",)),
    "symptom": (TEXT, ()),
    "clinical_observation": (TEXT, ()),
}
