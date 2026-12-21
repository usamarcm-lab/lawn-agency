"""Shared agent plumbing: run bookkeeping, logging, retries."""
import time
from datetime import UTC, date, datetime

from app.config import AGENT_MODE
from app.models import AgentRun
from app.security.audit import agent_logger, audit


class Agent:
    name = "agent"
    max_attempts = 3

    def __init__(self, session, mode: str | None = None, llm=None):
        self.session = session
        self.mode = mode or AGENT_MODE
        self.llm = llm                 # injectable for tests; defaults to app.llm.call_json
        self.log = agent_logger(self.name)

    def run(self, run_date: date, **inputs) -> dict:
        run = AgentRun(agent=self.name, run_date=run_date, mode=self.mode, status="running")
        self.session.add(run)
        self.session.flush()
        last_err = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                self.log.info("start %s attempt=%s mode=%s", run_date, attempt, self.mode)
                output, usage = self.execute(run_date, **inputs)
                run.status, run.finished_at = "ok", datetime.now(UTC)
                run.input_tokens, run.output_tokens = usage
                audit(self.session, self.name, "run_ok", str(run_date), mode=self.mode)
                self.log.info("ok %s tokens=%s", run_date, usage)
                self.run_id = run.id
                return output
            except Exception as e:  # noqa: BLE001 - log and retry any failure
                last_err = e
                self.log.exception("attempt %s failed", attempt)
                if attempt < self.max_attempts:
                    time.sleep(0 if self.mode == "offline" else 2 ** attempt)
        run.status, run.finished_at, run.error = "failed", datetime.now(UTC), repr(last_err)
        audit(self.session, self.name, "run_failed", str(run_date), error=repr(last_err))
        raise last_err

    def call_llm(self, *args, **kwargs):
        if self.llm is None:
            from app.llm import call_json
            self.llm = call_json
        return self.llm(*args, **kwargs)

    def execute(self, run_date: date, **inputs):
        raise NotImplementedError
