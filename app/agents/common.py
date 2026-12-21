"""Helpers shared by research agents."""
import json
from datetime import date

from app.config import DATA_DIR
from app.models import Report

_str = {"type": "string"}
_strs = {"type": "array", "items": _str}


def latest_evidence(prefix: str, run_date: date) -> dict:
    folder = DATA_DIR / "research_evidence"
    files = sorted(p for p in folder.glob(f"{prefix}*.json") if p.stem[len(prefix):] <= run_date.isoformat())
    if not files:
        raise FileNotFoundError(f"No saved evidence '{prefix}*' on or before {run_date}. Run in live mode.")
    return json.loads(files[-1].read_text())


def save_report(session, kind: str, run_date: date, payload: dict) -> None:
    row = session.query(Report).filter_by(kind=kind, report_date=run_date).one_or_none()
    if row:
        row.payload = payload
    else:
        session.add(Report(kind=kind, report_date=run_date, payload=payload))
