"""Orchestrator: runs the daily pipeline up to the approval stage. Never publishes."""
import json
from datetime import date

from app.agents.competitor_analyst import CompetitorAnalyst
from app.agents.content_strategist import ContentStrategist
from app.agents.customer_researcher import CustomerResearcher
from app.agents.video_producer import VideoProducer, estimate_credits
from app.agents.guardrails import check_post
from app.agents.trend_researcher import TrendResearcher
from app.config import CONTENT_DIR, DATA_DIR, brand
from app.creative.thumbnail import render_cover
from app.models import Post, Product, SessionLocal, init_db
from app.security.audit import audit


def load_sample_products(session) -> None:
    data = json.loads((DATA_DIR / "sample_products" / "sample_catalogue.json").read_text())
    for p in data["products"]:
        if not session.query(Product).filter_by(sku=p["sku"]).one_or_none():
            session.add(Product(**p))
    session.flush()


def _product_dict(p: Product) -> dict:
    return {k: getattr(p, k) for k in ("sku", "name", "pieces", "components", "fabric", "colors", "print_style",
                                       "price_pkr", "stock", "product_url", "photos", "is_sample")}


def write_assets(run_date: date, slot_idx: int, post: dict, product: dict | None) -> str:
    b = brand()
    folder = CONTENT_DIR / run_date.isoformat() / f"Post-{slot_idx}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "caption.txt").write_text(post["caption"] + "\n")
    (folder / "hashtags.txt").write_text(" ".join(post["hashtags"]) + "\n")
    (folder / "brief.json").write_text(json.dumps(post, indent=2, ensure_ascii=False))
    scenes = "\n".join(f"| {s['seconds']} | {s['visual']} | {s['on_screen_text']} | {s['transition']} |" for s in post["scenes"])
    (folder / "script.md").write_text(
        f"# {post['title']}\n\n**Objective:** {post['objective']}\n\n**Audience:** {post['target_audience']}\n\n"
        f"**Concept:** {post['concept']}\n\n**Hook (0-3s):** {post['hook']}\n\n"
        f"**Voiceover ({post['voiceover_language']}):**\n\n{post['voiceover']}\n\n"
        f"| Seconds | Visual | On-screen text | Transition |\n|---|---|---|---|\n{scenes}\n\n"
        f"**CTA:** {post['cta']}\n\n**Publish:** {post['publish_time']} PKT on {', '.join(post['platforms'])}\n\n"
        f"**Expected action:** {post['expected_customer_action']}\n")
    photo = (product or {}).get("photos", [None])[0] if (product or {}).get("photos") else None
    render_cover(folder / "thumbnail.png", title=post["title"],
                 kicker="Lawn guide" if post["post_type"] == "discovery" else "Natural light • No filter",
                 brand_name=b["brand_name"], colors=b["colors"], product_photo=photo,
                 sample_watermark=bool(product and product.get("is_sample")))
    return str(folder)


def run_daily(run_date: date, mode: str | None = None, llm=None, session=None, render: bool = True,
              voiceover_approved: bool = False) -> dict:
    """Agents 1-3 -> Agent 4 -> guardrails -> Agent 5 assets + video -> approval queue. Never publishes."""
    init_db()
    own = session is None
    session = session or SessionLocal()
    try:
        if session.query(Product).count() == 0:
            load_sample_products(session)
        products = [_product_dict(p) for p in session.query(Product).all()]

        def research(cls):
            try:
                return cls(session, mode, llm).run(run_date)
            except Exception as e:  # noqa: BLE001 - live research failed: fall back to saved evidence, and say so
                if (mode or "") != "live":
                    raise
                out = cls(session, "offline").run(run_date)
                out["_warning"] = f"Live research failed ({type(e).__name__}); used the latest saved evidence instead."
                return out
        trends = research(TrendResearcher)
        competitors = research(CompetitorAnalyst)
        customers = research(CustomerResearcher)
        plan = ContentStrategist(session, mode, llm).run(run_date, trends=trends, products=products,
                                                         competitors=competitors, customers=customers)

        by_sku = {p["sku"]: p for p in products}
        saved = []
        for idx, post in enumerate(sorted(plan["posts"], key=lambda p: p["post_type"] != "discovery"), start=1):
            product = by_sku.get(post.get("product_sku")) if post["post_type"] == "product_sales" else None
            blockers = check_post(post, product)
            slot = f"post_{idx}"
            row = session.query(Post).filter_by(post_date=run_date, slot=slot).one_or_none()
            if row and row.status in ("approved", "published"):
                saved.append(row)  # never overwrite approved/published content
                continue
            asset_dir = write_assets(run_date, idx, post, product)
            production = {"voiceover": {"estimate": estimate_credits(post["voiceover"])}}
            if render:
                production = VideoProducer(session, mode).run(run_date, post=post, asset_dir=asset_dir, product=product,
                                                              voiceover_approved=voiceover_approved)
            post = dict(post, production=production)
            fields = dict(post_type=post["post_type"], title=post["title"], content=post, caption=post["caption"],
                          hashtags=post["hashtags"], product_sku=post.get("product_sku"),
                          scheduled_time=post["publish_time"], platforms=post["platforms"],
                          status="pending_approval", blockers=blockers, asset_dir=asset_dir)
            if row:
                for k, v in fields.items():
                    setattr(row, k, v)
                row.revision += 1
            else:
                row = Post(post_date=run_date, slot=slot, **fields)
                session.add(row)
            saved.append(row)
            audit(session, "daily_generator", "post_ready_for_approval", f"{run_date}/{slot}", blockers=blockers)
        session.commit()
        credits = sum(p.content.get("production", {}).get("voiceover", {}).get("estimate", {}).get("total_credits", 0) for p in saved)
        package = {"date": run_date.isoformat(), "trends": trends, "competitors": competitors, "customers": customers,
                   "sales_plan": plan["organic_sales_plan"], "elevenlabs_credits_needed": credits,
                   "posts": [{"id": p.id, "slot": p.slot, "title": p.title, "status": p.status,
                              "blockers": p.blockers, "asset_dir": p.asset_dir} for p in saved]}
        (CONTENT_DIR / run_date.isoformat() / "approval_package.json").write_text(
            json.dumps(package, indent=2, ensure_ascii=False))
        return package
    finally:
        if own:
            session.close()
