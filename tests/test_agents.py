import json
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest

from app.agents.analytics_agent import AnalyticsAgent
from app.agents.engagement_agent import categorise, ingest_comment, send_approved_replies
from app.agents.social_publisher import PublishBlocked, approve, publish, publish_due
from app.agents.video_producer import estimate_credits
from app.models import Inquiry, MetricSnapshot, Order, Post, Publication, Report, SessionLocal

DAY = date(2026, 12, 24)


@pytest.fixture(scope="module", autouse=True)
def _pipeline():
    from app.agents.daily_generator import run_daily
    run_daily(DAY, mode="offline", render=True)


def test_competitor_and_customer_reports_saved():
    with SessionLocal() as s:
        comp = s.query(Report).filter_by(kind="competitors", report_date=DAY).one().payload
        cust = s.query(Report).filter_by(kind="customers", report_date=DAY).one().payload
    assert {c["brand"] for c in comp["competitors"]} >= {"Khaadi", "Sapphire", "Gul Ahmed"}
    assert all(c["source_urls"] for c in comp["competitors"])
    assert comp["unavailable_metrics"] and len(comp["gaps"]) >= 3
    assert len(cust["personas"]) == 3 and all(o["source_urls"] for o in cust["objections"])


def test_video_spec():
    import subprocess
    with SessionLocal() as s:
        p = s.query(Post).filter_by(post_date=DAY, slot="post_1").one()
    v = Path(p.asset_dir) / "video.mp4"
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(v)],
                                     capture_output=True, text=True).stdout)
    vs = next(x for x in info["streams"] if x["codec_type"] == "video")
    assert (vs["width"], vs["height"], vs["codec_name"]) == (1080, 1920, "h264")
    assert any(x["codec_type"] == "audio" for x in info["streams"])
    assert 20 <= float(info["format"]["duration"]) <= 45
    prod = json.loads((Path(p.asset_dir) / "production.json").read_text())
    assert prod["voiceover"]["status"].startswith("not generated")   # no credits spent without approval


def test_credit_estimate():
    assert estimate_credits("x" * 450)["total_credits"] == 450
    assert estimate_credits("x" * 450, "eleven_flash_v2_5")["total_credits"] == 225


def _mock_meta(calls):
    def handler(req: httpx.Request):
        calls.append((req.method, req.url.host, req.url.path))
        path = req.url.path
        if path.endswith("/media") and req.method == "POST":
            return httpx.Response(200, json={"id": "C1"})
        if path.endswith("/C1"):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "M1"})
        if path.endswith("/M1"):
            return httpx.Response(200, json={"permalink": "https://www.instagram.com/reel/abc/"})
        return httpx.Response(404, json={"error": "unexpected"})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_publish_instagram_with_mocked_api_and_no_duplicates(monkeypatch):
    monkeypatch.setenv("META_PAGE_ACCESS_TOKEN", "t")
    monkeypatch.setenv("META_IG_USER_ID", "17841400000000000")
    monkeypatch.setenv("MEDIA_PUBLIC_BASE_URL", "https://cdn.example.com")
    with SessionLocal() as s:
        p1 = s.query(Post).filter_by(post_date=DAY, slot="post_1").one()
        with pytest.raises(PublishBlocked):
            publish(s, p1, "instagram")            # not approved
        with pytest.raises(PublishBlocked):
            approve(s, p1, "post it please")      # wrong phrase
        approve(s, p1, "POST IT")
        calls = []
        pub = publish(s, p1, "instagram", http=_mock_meta(calls))
        assert pub.status == "published" and pub.permalink.startswith("https://www.instagram.com/")
        n = len(calls)
        again = publish(s, p1, "instagram", http=_mock_meta(calls))
        assert again.id == pub.id and len(calls) == n           # no second API call
        assert publish(s, p1, "youtube").error.startswith("Not configured")
        s.commit()


def test_blocked_product_post_cannot_be_approved():
    with SessionLocal() as s:
        p2 = s.query(Post).filter_by(post_date=DAY, slot="post_2").one()
        with pytest.raises(PublishBlocked):
            approve(s, p2, "POST IT")


def test_auto_publish_off_by_default():
    with SessionLocal() as s:
        assert publish_due(s, "23:59", DAY) == []


def test_engagement_drafts_but_never_sends_unapproved(monkeypatch):
    assert categorise("Price?")[0] == "price"
    assert categorise("Delivery available in Lahore?")[0] == "delivery"
    with SessionLocal() as s:
        p2 = s.query(Post).filter_by(post_date=DAY, slot="post_2").one()
        q = ingest_comment(s, platform="instagram", external_id="c1", author="sara", text="Price?",
                           post_id=p2.id, product_sku=p2.product_sku)
        assert "PKR" not in q.draft_reply          # sample/unverified product: no price quoted
        assert ingest_comment(s, platform="instagram", external_id="c1", author="sara", text="Price?") is None
        s.commit()
        monkeypatch.setenv("META_PAGE_ACCESS_TOKEN", "t")
        sent = []
        client = httpx.Client(transport=httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200, json={"id": "r"})))
        assert send_approved_replies(s, http=client) == 0 and not sent
        q.reply_status = "approved"
        client = httpx.Client(transport=httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200, json={"id": "r"})))
        assert send_approved_replies(s, http=client) == 1 and q.reply_status == "sent"
        s.commit()


def test_weekly_report_separates_views_from_sales():
    with SessionLocal() as s:
        pub = s.query(Publication).filter_by(platform="instagram", status="published").first()
        s.add(MetricSnapshot(publication_id=pub.id, source="test", views=1000, reach=800, likes=50, comments=4, shares=6, saves=20))
        s.add(Order(channel="whatsapp", product_sku="SAMPLE-EMB-004", attributed_post_id=pub.post_id,
                    status="confirmed", customer_ref="h1", created_at=datetime(2026, 12, 25)))
        s.commit()
        r = AnalyticsAgent(s, "offline").run(date(2026, 12, 26))
        s.commit()
    assert r["totals"]["views"] == 1000 and r["orders"]["confirmed"] == 1
    assert r["best_post"]["orders_confirmed"] == 1
    assert "profile_visits" in r["unavailable"]
    assert len(r["recommendations"]) == 5
