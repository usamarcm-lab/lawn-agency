from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.daily_generator import run_daily
from app.agents.guardrails import check_post
from app.agents.social_publisher import PublishBlocked, approve, publish
from app.agents.trend_researcher import TREND_REPORT_SCHEMA
from app.llm import LLMResult
from app.models import AgentRun, Post, Product, Publication, SessionLocal

DAY = date(2026, 12, 21)


@pytest.fixture(scope="module")
def package():
    return run_daily(DAY, mode="offline", render=True)


def test_trend_report_cites_sources(package):
    t = package["trends"]
    assert set(TREND_REPORT_SCHEMA["required"]) <= set(t)
    assert len(t["trends"]) == 5
    for trend in t["trends"]:
        assert trend["source_urls"] and all(u.startswith("https://") for u in trend["source_urls"])
    assert len(t["colors"]) == 5 and len(t["prints"]) == 5
    assert t["predictions"] and t["unavailable_data"]


def test_exactly_two_posts_with_assets(package):
    assert [p["slot"] for p in package["posts"]] == ["post_1", "post_2"]
    for p in package["posts"]:
        d = Path(p["asset_dir"])
        for f in ("video.mp4", "thumbnail.png", "caption.txt", "hashtags.txt", "script.md", "brief.json", "production.json"):
            assert (d / f).exists(), f
    with SessionLocal() as s:
        posts = s.query(Post).filter_by(post_date=DAY).order_by(Post.slot).all()
        assert [p.post_type for p in posts] == ["discovery", "product_sales"]
        assert all(p.status == "pending_approval" for p in posts)
        for p in posts:
            for field in ("title", "objective", "target_audience", "concept", "hook", "script", "voiceover",
                          "scenes", "on_screen_text", "caption", "hashtags", "cta", "publish_time", "platforms",
                          "expected_customer_action"):
                assert p.content[field], field


def test_product_post_uses_catalogue_facts_and_is_blocked_for_samples(package):
    with SessionLocal() as s:
        p2 = s.query(Post).filter_by(post_date=DAY, slot="post_2").one()
        prod = s.query(Product).filter_by(sku=p2.product_sku).one()
        assert prod.stock > 0, "never promote out-of-stock items"
        assert f"PKR {prod.price_pkr:,}" in p2.caption
        assert any("SAMPLE" in b for b in p2.blockers)
        assert any("photos" in b for b in p2.blockers)
        p1 = s.query(Post).filter_by(post_date=DAY, slot="post_1").one()
        assert "PKR" not in p1.caption and p1.blockers == []


def test_guardrails_catch_bad_copy():
    prod = {"sku": "X", "price_pkr": 4500, "stock": 3, "is_sample": False, "photos": ["a.jpg"], "product_url": "https://x"}
    assert check_post({"caption": "Only PKR 4,500"}, prod) == []
    assert any("does not match" in b for b in check_post({"caption": "Now PKR 3,999"}, prod))
    assert any("discount" in b for b in check_post({"caption": "Flat 30% off today"}, prod))
    assert any("delivery" in b.lower() for b in check_post({"caption": "Delivery in 2 days"}, prod))
    assert any("engagement" in b for b in check_post({"caption": "Join 50k followers"}, None))


def test_approval_requires_phrase_and_no_blockers(package):
    with SessionLocal() as s:
        p1 = s.query(Post).filter_by(post_date=DAY, slot="post_1").one()
        p2 = s.query(Post).filter_by(post_date=DAY, slot="post_2").one()
        with pytest.raises(PublishBlocked):
            approve(s, p1, "ok go")
        with pytest.raises(PublishBlocked):
            approve(s, p2, "POST IT")          # blocked: sample product
        with pytest.raises(PublishBlocked):
            publish(s, p1, "instagram")        # not approved yet
        approve(s, p1, "POST IT")
        assert p1.status == "approved"
        pub = publish(s, p1, "facebook")       # no credentials -> honest failure, nothing published
        assert pub.status == "failed" and "Not configured" in pub.error
        s.commit()
        assert s.query(Publication).filter_by(post_id=p1.id, platform="facebook", status="published").count() == 0


def test_rerun_does_not_overwrite_approved(package):
    run_daily(DAY, mode="offline")
    with SessionLocal() as s:
        assert s.query(Post).filter_by(post_date=DAY, slot="post_1").one().status == "approved"
        assert s.query(Post).filter_by(post_date=DAY).count() == 2


def test_live_mode_wiring_with_fake_llm():
    """Exercises the live code path with a stubbed Claude call (no network, no cost)."""
    import json
    from app.agents.trend_researcher import offline_report
    from app.agents.content_strategist import offline_plan
    from app.config import DATA_DIR
    ev = json.loads((DATA_DIR / "research_evidence" / "trends_2026-12-21.json").read_text())
    calls = []

    from app.agents import competitor_analyst as ca, customer_researcher as cr
    from app.agents.common import latest_evidence

    def fake_llm(system, prompt, schema, **kw):
        calls.append(kw)
        if "gaps" in schema["properties"]:
            return LLMResult(ca.offline_report(date(2026, 12, 22), latest_evidence("competitors_", DAY)), 100, 50, [])
        if "personas" in schema["properties"]:
            return LLMResult(cr.offline_report(date(2026, 12, 22), ev, {}), 100, 50, [])
        if "trends" in schema["properties"]:
            data = offline_report(date(2026, 12, 22), ev)
            return LLMResult(data, 1000, 500, sorted({u for t in data["trends"] for u in t["source_urls"]}))
        with SessionLocal() as s:
            prods = [{k: getattr(p, k) for k in ("sku", "name", "pieces", "components", "colors", "print_style",
                      "price_pkr", "stock", "product_url")} for p in s.query(Product).all()]
        return LLMResult(offline_plan(date(2026, 12, 22), offline_report(date(2026, 12, 22), ev), prods), 2000, 1500, [])

    pkg = run_daily(date(2026, 12, 22), mode="live", llm=fake_llm, render=False)
    assert calls[0].get("web_search") is True
    assert len(pkg["posts"]) == 2
    with SessionLocal() as s:
        runs = s.query(AgentRun).filter_by(run_date=date(2026, 12, 22)).all()
        assert {r.mode for r in runs} == {"live"} and sum(r.input_tokens for r in runs) == 3200


def test_dashboard_pages_and_approval_flow(package):
    from app.dashboard.main import app
    c = TestClient(app)
    assert c.get(f"/?d={DAY}").status_code == 200
    with SessionLocal() as s:
        p2 = s.query(Post).filter_by(post_date=DAY, slot="post_2").one()
    r = c.get(f"/posts/{p2.id}")
    assert r.status_code == 200 and "SAMPLE" in r.text
    assert c.get(f"/posts/{p2.id}/thumbnail.png").headers["content-type"] == "image/png"
    assert c.post(f"/posts/{p2.id}/approve", data={"phrase": "POST IT", "token": "wrong"}).status_code == 403
    r = c.post(f"/posts/{p2.id}/approve", data={"phrase": "POST IT", "token": "test-token"}, follow_redirects=True)
    assert "unresolved blockers" in r.text
    assert c.get("/products").status_code == 200 and c.get("/audit").status_code == 200
