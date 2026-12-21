"""Audit trail + per-agent logging."""
import logging
from pathlib import Path

from app.config import ROOT
from app.models import AuditLog

LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)


def agent_logger(name: str) -> logging.Logger:
    log = logging.getLogger(f"agent.{name}")
    if not log.handlers:
        h = logging.FileHandler(Path(LOG_DIR) / f"{name}.log")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    return log


def audit(session, actor: str, action: str, target: str, **detail) -> None:
    session.add(AuditLog(actor=actor, action=action, target=target, detail=detail))
