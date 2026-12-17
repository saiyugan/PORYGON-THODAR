"""K! Hacks imaging preparation library (pre-event, research/education only).

Not a medical device. Models trained here are practice baselines on public
datasets; they are not validated for clinical use and must never be presented
as a diagnosis.
"""
import os
from pathlib import Path

RAW = Path(os.environ.get("KHACKS_IMAGING_RAW", Path.home() / "khacks-data" / "imaging_raw"))
PROCESSED = Path(os.environ.get("KHACKS_IMAGING_PROCESSED", Path.home() / "khacks-data" / "imaging_processed"))
PROJECT = Path(__file__).resolve().parents[2]
REPORTS = Path(os.environ.get("KHACKS_IMAGING_REPORTS", PROJECT / "imaging" / "data" / "reports"))
MODELS_DOC = Path(os.environ.get("KHACKS_IMAGING_MODELS_DOC", PROJECT / "imaging" / "models"))
