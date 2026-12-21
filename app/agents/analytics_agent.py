"""Weekly Analytics agent (every Monday 08:00 PKT).

Input : publications + metric_snapshots (collected from Meta/YouTube APIs or Windsor), inquiries, orders.
Output: Weekly report (reports kind='weekly') + Content/weekly/YYYY-MM-DD.md.
Views are never confused with sales: inquiries and orders are reported separately and attributed per post.
Missing metrics are shown as 'unavailable', never filled in.
"""
import json
import os
from collections import Counter
from datetime import date, datetime, timedelta

import httpx

from app.agents.base import Agent
from app.agents.common import save_report
from app.agents.social_publisher import GRAPH
from app.config import CONTENT_DIR
from app.models import Inquiry, MetricSnapshot, Order, Post, Publication

IG_REEL_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "ig_reels_avg_watch_time"]


def collect_instagram_metrics(session, http: httpx.Client | None = None) -> int:
    token = os.environ["META_PAGE_ACCESS_TOKEN"]
    n = 0
    with (http or httpx.Client(timeout=60)) as c:
        for pub in session.query(Publication).filter_by(platform="instagram", status="published").all():
            r = c.get(f"{GRAPH}/{pub.platform_post_id}/insights",
                      params={"metric": ",".join(IG_REEL_METRICS), "access_token": token})
            if r.status_code >= 400:
                continue
            vals = {m["name"]: (m.get("values") or [{}])[0].get("value") for m in r.json().get("data", [])}
            session.add(MetricSnapshot(publication_id=pub.id, source="meta", views=vals.get("views"),
                                       reach=vals.get("reach"), likes=vals.get("likes"), comments=vals.get("comments"),
                                       shares=vals.get("shares"), saves=vals.get("saved"),
                                       avg_watch_seconds=(vals.get("ig_reels_avg_watch_time") or 0) / 1000 or None))
            n += 1
    return n


def _latest(session, pub_id: int) -> MetricSnapshot | None:
    return session.query(MetricSnapshot).filter_by(publication_id=pub_id).order_by(MetricSnapshot.captured_at.desc()).first()


def _sum(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) if vals else None


def build_weekly(session, week_end: date) -> dict:
    start = week_end - timedelta(days=7)
    posts = session.query(Post).filter(Post.post_date > start, Post.post_date <= week_end).all()
    rows = []
    for p in posts:
        snaps = [s for s in (_latest(session, pub.id) for pub in p.publications if pub.status == "published") if s]
        inq = session.query(Inquiry).filter_by(post_id=p.id).all()
        orders = session.query(Order).filter_by(attributed_post_id=p.id).all()
        views = _sum(s.views for s in snaps)
        saves, shares = _sum(s.saves for s in snaps), _sum(s.shares for s in snaps)
        rows.append({"post_id": p.id, "date": p.post_date.isoformat(), "slot": p.slot, "type": p.post_type,
                     "title": p.title, "hook": p.content.get("hook"), "time": p.scheduled_time,
                     "product_sku": p.product_sku, "published": any(pub.status == "published" for pub in p.publications),
                     "views": views, "reach": _sum(s.reach for s in snaps), "likes": _sum(s.likes for s in snaps),
                     "comments": _sum(s.comments for s in snaps), "shares": shares, "saves": saves,
                     "avg_watch_s": max((s.avg_watch_seconds for s in snaps if s.avg_watch_seconds), default=None),
                     "profile_visits": _sum(s.profile_visits for s in snaps), "link_clicks": _sum(s.link_clicks for s in snaps),
                     "inquiries": len(inq), "high_intent": sum(i.high_intent for i in inq),
                     "orders_confirmed": sum(o.status in ("confirmed", "delivered") for o in orders),
                     "orders_delivered": sum(o.status == "delivered" for o in orders),
                     "engagement_score": ((saves or 0) * 3 + (shares or 0) * 3 + sum(1 for _ in inq) * 5) / views if views else None})
    measured = [r for r in rows if r["engagement_score"] is not None]
    best = max(measured, key=lambda r: r["engagement_score"], default=None)
    worst = min(measured, key=lambda r: r["engagement_score"], default=None)
    week_orders = session.query(Order).filter(Order.created_at >= datetime.combine(start, datetime.min.time())).all()
    week_inq = session.query(Inquiry).filter(Inquiry.received_at >= datetime.combine(start, datetime.min.time())).all()
    by_time = Counter()
    for r in measured:
        by_time[r["time"]] += r["engagement_score"]
    totals = {k: _sum(r[k] for r in rows) for k in ("views", "reach", "likes", "comments", "shares", "saves",
                                                    "profile_visits", "link_clicks")}
    report = {
        "week": f"{(start + timedelta(days=1)).isoformat()} to {week_end.isoformat()}",
        "posts_planned": len(rows), "posts_published": sum(r["published"] for r in rows),
        "totals": totals,
        "whatsapp_and_comment_inquiries": len(week_inq),
        "orders": {"confirmed": sum(o.status in ("confirmed", "delivered") for o in week_orders),
                   "delivered": sum(o.status == "delivered" for o in week_orders),
                   "repeat_customers": sum(o.is_repeat for o in week_orders)},
        "best_post": best, "lowest_post": worst,
        "most_popular_product": (Counter(o.product_sku for o in week_orders).most_common(1) or [[None]])[0][0],
        "most_effective_hook": best["hook"] if best else None,
        "most_effective_time": by_time.most_common(1)[0][0] if by_time else None,
        "most_common_question": (Counter(i.category for i in week_inq).most_common(1) or [[None]])[0][0],
        "posts_generating_inquiries": [r["title"] for r in rows if r["inquiries"]],
        "posts_generating_sales": [r["title"] for r in rows if r["orders_confirmed"]],
        "per_post": rows,
        "unavailable": [k for k, v in totals.items() if v is None],
    }
    report["recommendations"] = recommendations(report)
    return report


def recommendations(r: dict) -> list[str]:
    recs = []
    if r["posts_published"] < r["posts_planned"]:
        recs.append(f"Only {r['posts_published']} of {r['posts_planned']} planned posts went live. Approve earlier (by 12:00) to hit two a day.")
    if r["best_post"]:
        recs.append(f"Repeat the format of '{r['best_post']['title']}' (best saves+shares+inquiries per view).")
    if r["most_common_question"]:
        recs.append(f"Make a reel answering the most common question type ('{r['most_common_question']}') and pin it.")
    if r["whatsapp_and_comment_inquiries"] and not r["orders"]["confirmed"]:
        recs.append("Inquiries are not turning into orders: reply faster and add the WhatsApp order link to every product caption.")
    if r["most_effective_time"]:
        recs.append(f"The {r['most_effective_time']} slot performed best; test moving the other post closer to it.")
    if r["unavailable"]:
        recs.append("Connect analytics for: " + ", ".join(r["unavailable"]) + " so next week's report is complete.")
    while len(recs) < 5:
        recs.append("Keep the trust format (daylight, every piece shown) in at least one post a day.")
    return recs[:5]


def to_markdown(r: dict) -> str:
    fmt = lambda v: "unavailable" if v is None else f"{v:,}" if isinstance(v, int) else str(v)  # noqa: E731
    lines = [f"# Weekly report: {r['week']}", "", f"Posts published: {r['posts_published']} of {r['posts_planned']}", "",
             "| Metric | Value |", "|---|---|"]
    lines += [f"| {k.replace('_', ' ').title()} | {fmt(v)} |" for k, v in r["totals"].items()]
    lines += [f"| Inquiries | {r['whatsapp_and_comment_inquiries']} |", f"| Orders confirmed | {r['orders']['confirmed']} |",
              f"| Orders delivered | {r['orders']['delivered']} |", f"| Repeat customers | {r['orders']['repeat_customers']} |", "",
              f"**Best post:** {r['best_post']['title'] if r['best_post'] else 'not enough data'}",
              f"**Lowest post:** {r['lowest_post']['title'] if r['lowest_post'] else 'not enough data'}",
              f"**Most popular product (orders):** {fmt(r['most_popular_product'])}",
              f"**Most common question:** {fmt(r['most_common_question'])}", "", "## Next week", ""]
    lines += [f"{i}. {x}" for i, x in enumerate(r["recommendations"], 1)]
    return "\n".join(lines) + "\n"


class AnalyticsAgent(Agent):
    name = "analytics_agent"

    def execute(self, run_date: date, **_):
        report = build_weekly(self.session, run_date - timedelta(days=1))
        if self.mode == "live":  # let Claude write five content ideas from the real numbers
            from app.agents.common import _strs
            schema = {"type": "object", "additionalProperties": False, "required": ["ideas", "what_worked", "what_did_not"],
                      "properties": {"ideas": _strs, "what_worked": _strs, "what_did_not": _strs}}
            res = self.call_llm("You are a fashion social media analyst. Use only the numbers given; say when data is missing.",
                                json.dumps(report, default=str), schema, effort="medium")
            report["ai_analysis"], usage = res.data, (res.input_tokens, res.output_tokens)
        else:
            usage = (0, 0)
        save_report(self.session, "weekly", run_date, report)
        out = CONTENT_DIR / "weekly" / f"{run_date.isoformat()}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(to_markdown(report))
        return report, usage
