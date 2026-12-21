"""Command line for every scheduled job.

  python -m scripts.cli daily [--date YYYY-MM-DD] [--live] [--no-video] [--voiceover-approved]   # CREATE DAILY CONTENT
  python -m scripts.cli publish-due            # publish approved posts whose slot time has passed (needs AUTO_PUBLISH_ENABLED=true)
  python -m scripts.cli publish --post ID --platform instagram   # one approved post, one platform
  python -m scripts.cli engagement             # pull comments, categorise, draft replies (never sends)
  python -m scripts.cli send-replies           # send only owner-approved replies
  python -m scripts.cli metrics                # collect performance data
  python -m scripts.cli weekly [--live]        # CREATE WEEKLY REPORT
"""
import argparse
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.models import Post, SessionLocal, init_db

PKT = ZoneInfo("Asia/Karachi")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("--date")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--voiceover-approved", action="store_true")
    ap.add_argument("--post", type=int)
    ap.add_argument("--platform")
    a = ap.parse_args()
    init_db()
    today = date.fromisoformat(a.date) if a.date else datetime.now(PKT).date()
    mode = "live" if a.live else None
    with SessionLocal() as s:
        if a.cmd == "daily":
            from app.agents.daily_generator import run_daily
            pkg = run_daily(today, mode=mode, session=s, render=not a.no_video, voiceover_approved=a.voiceover_approved)
            print(json.dumps({k: pkg[k] for k in ("date", "posts", "sales_plan", "elevenlabs_credits_needed")}, indent=2, ensure_ascii=False))
        elif a.cmd == "publish-due":
            from app.agents.social_publisher import publish_due
            res = publish_due(s, datetime.now(PKT).strftime("%H:%M"), today)
            print([(p.platform, p.status, p.permalink or p.error) for p in res] or "Nothing published (not due, not approved, or auto-publish disabled).")
        elif a.cmd == "publish":
            from app.agents.social_publisher import publish
            p = publish(s, s.get(Post, a.post), a.platform)
            print(p.platform, p.status, p.permalink or p.error)
        elif a.cmd == "engagement":
            from app.agents.engagement_agent import fetch_instagram_comments
            print("new comments:", fetch_instagram_comments(s))
        elif a.cmd == "send-replies":
            from app.agents.engagement_agent import send_approved_replies
            print("replies sent:", send_approved_replies(s))
        elif a.cmd == "metrics":
            from app.agents.analytics_agent import collect_instagram_metrics
            print("snapshots:", collect_instagram_metrics(s))
        elif a.cmd == "weekly":
            from app.agents.analytics_agent import AnalyticsAgent
            r = AnalyticsAgent(s, mode).run(today)
            print(json.dumps(r["recommendations"], indent=2))
        else:
            ap.error(f"unknown command {a.cmd}")
        s.commit()


if __name__ == "__main__":
    main()
