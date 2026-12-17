"""Vēr curated reference knowledge (prototype).

Deliberately small. Each entry names a well-known, label-listed possible
adverse effect and where the association is described. The citations were
written from the team's knowledge and have NOT yet been checked against the
current product labels or the papers (`source_checked: False`). A clinician
or pharmacist must check them before any real use; until then every finding
says so.

Changing any entry means bumping KB_VERSION, so findings record which
knowledge produced them.
"""
from __future__ import annotations

import re

KB_VERSION = "ver-kb-0.1-prototype"

# ingredient -> drug class
INGREDIENT_CLASS = {
    "amlodipine": "dihydropyridine calcium channel blocker",
    "nifedipine": "dihydropyridine calcium channel blocker",
    "felodipine": "dihydropyridine calcium channel blocker",
    "furosemide": "loop diuretic",
    "torsemide": "loop diuretic",
    "bumetanide": "loop diuretic",
    "enalapril": "ACE inhibitor",
    "lisinopril": "ACE inhibitor",
    "ramipril": "ACE inhibitor",
    "perindopril": "ACE inhibitor",
    "dextromethorphan": "antitussive",
    "simvastatin": "statin",
    "atorvastatin": "statin",
    "rosuvastatin": "statin",
    "metoclopramide": "dopamine antagonist antiemetic",
    "levodopa": "antiparkinson agent",
    "metformin": "biguanide",
    "telmisartan": "angiotensin receptor blocker",
}

# brand name -> ingredient (only widely known, unambiguous pairs)
BRANDS = {
    "norvasc": "amlodipine", "lasix": "furosemide", "zocor": "simvastatin", "lipitor": "atorvastatin",
    "crestor": "rosuvastatin", "zestril": "lisinopril", "prinivil": "lisinopril", "reglan": "metoclopramide",
    "glucophage": "metformin",
}

# effect id -> label and deterministic text matcher for symptoms/conditions
EFFECTS = {
    "peripheral_oedema": {
        "label": "peripheral oedema (ankle/leg swelling)",
        "pattern": re.compile(r"o?edema|(swoll\w*|swell\w*)\W+(?:\w+\W+){0,3}(ankle|feet|foot|leg)|(ankle|feet|foot|leg)s?\W+(?:\w+\W+){0,3}(swoll|swell)", re.I),
    },
    "dry_cough": {"label": "dry cough", "pattern": re.compile(r"\bcough", re.I)},
    "myalgia": {"label": "muscle pain (myalgia)", "pattern": re.compile(r"myalgia|muscle\W+(pain|ache|aches|cramp)", re.I)},
    "parkinsonism": {"label": "tremor / parkinsonism", "pattern": re.compile(r"tremor|parkinson", re.I)},
}

# drug class -> possible effects, the class that may be prescribed to treat that effect (cascade), source
ADVERSE_EFFECTS = [
    {
        "id": "kb-001", "drug_class": "dihydropyridine calcium channel blocker", "effect": "peripheral_oedema",
        "cascade_classes": ["loop diuretic"],
        "source": "Peripheral oedema is listed as a common, dose-related adverse reaction in amlodipine prescribing "
                  "information; the CCB-to-loop-diuretic prescribing cascade is described by Savage RD et al., "
                  "JAMA Internal Medicine, 2020.",
        "source_checked": False,
    },
    {
        "id": "kb-002", "drug_class": "ACE inhibitor", "effect": "dry_cough", "cascade_classes": ["antitussive"],
        "source": "Cough is a listed adverse reaction in ACE-inhibitor prescribing information.",
        "source_checked": False,
    },
    {
        "id": "kb-003", "drug_class": "statin", "effect": "myalgia", "cascade_classes": [],
        "source": "Myalgia is a listed adverse reaction in statin prescribing information.",
        "source_checked": False,
    },
    {
        "id": "kb-004", "drug_class": "dopamine antagonist antiemetic", "effect": "parkinsonism",
        "cascade_classes": ["antiparkinson agent"],
        "source": "Extrapyramidal symptoms are listed in metoclopramide prescribing information; the metoclopramide-to-"
                  "levodopa cascade is the classic example in Rochon PA & Gurwitz JH, Lancet, 1997.",
        "source_checked": False,
    },
]

_SKIP = {"mg", "mcg", "tablet", "tablets", "tab", "capsule", "oral", "synthetic", "record", "sr", "er", "xl"}


def ingredient(name: str | None) -> str | None:
    """Normalise a medication name (generic or brand, with dose text) to an
    ingredient from the reference list. None if unknown: never guessed."""
    if not name:
        return None
    text = re.sub(r"\([^)]*\)", " ", name.lower())
    for tok in re.findall(r"[a-z]+", text):
        if tok in _SKIP:
            continue
        if tok in INGREDIENT_CLASS:
            return tok
        if tok in BRANDS:
            return BRANDS[tok]
    return None


def drug_class(name: str | None) -> str | None:
    ing = ingredient(name)
    return INGREDIENT_CLASS.get(ing) if ing else None


def effects_for(name: str | None) -> list[dict]:
    cls = drug_class(name)
    return [e for e in ADVERSE_EFFECTS if e["drug_class"] == cls] if cls else []


def matching_effects(text: str | None) -> list[str]:
    if not text:
        return []
    return [k for k, e in EFFECTS.items() if e["pattern"].search(text)]


def symptom_vocabulary() -> dict[str, str]:
    """Allowed structured symptom terms (used to constrain AI suggestions)."""
    return {k: e["label"] for k, e in EFFECTS.items()}
