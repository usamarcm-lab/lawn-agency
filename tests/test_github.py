import json
from datetime import date

from app.agents.daily_generator import run_daily
from app.models import Post, SessionLocal

DAY = date(2026, 12, 27)


def test_issue_and_post_it_comment(monkeypatch, tmp_path):
    run_daily(DAY, mode="offline", render=False)
    import scripts.github_issue as gi
    calls = []
    monkeypatch.setattr(gi, "gh", lambda m, path, **kw: calls.append((m, path, kw)) or {"html_url": "u", "number": 5})
    md = gi.approval_markdown(DAY.isoformat(), "123")
    assert "lawn-date: 2026-12-27" in md and "POST IT" in md and "Blocked" in md
    ev = {"comment": {"body": "POST IT", "user": {"login": "owner"}}, "repository": {"owner": {"login": "owner"}},
          "issue": {"number": 5, "body": md}}
    f = tmp_path / "ev.json"
    f.write_text(json.dumps(ev))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(f))
    gi.handle_comment()
    with SessionLocal() as s:
        st = {p.slot: p.status for p in s.query(Post).filter_by(post_date=DAY)}
    assert st == {"post_1": "approved", "post_2": "pending_approval"}   # sample product stays blocked
    note = calls[-1][2]["json"]["body"]
    assert "post_2: NOT approved" in note
    # someone else's comment does nothing
    ev["comment"]["user"]["login"] = "stranger"
    f.write_text(json.dumps(ev))
    n = len(calls)
    gi.handle_comment()
    assert len(calls) == n
