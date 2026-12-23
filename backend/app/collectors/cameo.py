# SPDX-License-Identifier: AGPL-3.0-only
# Ported from orodruin@a8ae009:backend/app/cameo.py
"""Human-readable labels for CAMEO event root codes and GDELT QuadClass values (#95)."""

QUAD_CLASS = {
    1: "Verbal Cooperation",
    2: "Material Cooperation",
    3: "Verbal Conflict",
    4: "Material Conflict",
}

# CAMEO root event codes (01-20) -> label
EVENT_ROOT = {
    "01": "Make public statement",
    "02": "Appeal",
    "03": "Express intent to cooperate",
    "04": "Consult",
    "05": "Engage in diplomatic cooperation",
    "06": "Engage in material cooperation",
    "07": "Provide aid",
    "08": "Yield",
    "09": "Investigate",
    "10": "Demand",
    "11": "Disapprove",
    "12": "Reject",
    "13": "Threaten",
    "14": "Protest",
    "15": "Exhibit force posture",
    "16": "Reduce relations",
    "17": "Coerce",
    "18": "Assault",
    "19": "Fight",
    "20": "Use unconventional mass violence",
}


def quad_label(quad_class: int | None) -> str:
    return QUAD_CLASS.get(quad_class, "Unknown")


def root_label(code: str | None) -> str:
    return EVENT_ROOT.get((code or "").zfill(2), code or "")
