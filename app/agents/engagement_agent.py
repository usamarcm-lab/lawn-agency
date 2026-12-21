"""Customer Engagement agent (part of Agent 6's job, kept separate for safety).

Input : public comments on our published posts (Instagram Graph API, or imported from Windsor / CSV), catalogue.
Output: inquiries rows: category, high-intent flag, drafted reply. Replies are NEVER sent automatically:
        the owner marks a reply 'approved' in the dashboard, then `send_approved_replies` posts it publicly.
No private messages are ever initiated.
"""
import os
import re

import httpx

from app.agents.social_publisher import GRAPH
from app.config import brand
from app.models import Inquiry, Product, Publication
from app.security.audit import audit

CATEGORIES = [  # (category, regex) checked in order
    ("price", r"\b(price|prize|kitne ka|kitnay|qeemat|rate|pkr|rs\.?|how much)\b|\?{0,1}\bp+r+i+c+e\b"),
    ("ordering", r"\b(order|buy|book|cod|cash on delivery|lena hai|chahiye|dm|inbox|whatsapp|wa)\b"),
    ("delivery", r"\b(deliver|delivery|shipping|ship|courier|karachi|lahore|islamabad|rawalpindi|multan|faisalabad|city)\b"),
    ("availability", r"\b(available|stock|size|aur colou?r|other colou?r|restock|mil jaye|milay ga)\b"),
    ("fabric", r"\b(fabric|lawn|cotton|original|quality|thick|thin|patla|mota|shrink|colou?r fast|kapra|kapra)\b"),
]
HIGH_INTENT = r"\b(order|buy|lena hai|chahiye|book|price|kitne|how much|cod|available)\b"


def categorise(text: str) -> tuple[str, bool]:
    t = text.lower()
    cat = next((c for c, rx in CATEGORIES if re.search(rx, t)), "feedback")
    return cat, bool(re.search(HIGH_INTENT, t))


def draft_reply(category: str, product: Product | None) -> str:
    links = brand()["sales_channels"]
    link = (product.product_url if product and product.product_url else links["website"])
    verified_price = product and product.price_pkr and product.verified_by_owner and not product.is_sample
    if category == "price":
        if verified_price:
            return f"Thank you for your interest! This design is PKR {product.price_pkr:,}. Full details here: {link}"
        return f"Thank you for your interest! Please check the price and details here: {link} or message us on WhatsApp: {links['whatsapp']}"
    if category == "availability":
        if product and product.stock > 0 and product.verified_by_owner and not product.is_sample:
            return f"Yes, this design is currently available. Details here: {link}"
        return f"Thank you for asking! Please message us on WhatsApp ({links['whatsapp']}) and we'll confirm current availability."
    if category == "fabric":
        return f"Thank you for asking! The verified fabric details are on the product page: {link}. Feel free to message us for daylight photos."
    if category == "delivery":
        return f"We deliver across Pakistan, subject to our current courier coverage. Please share your city and preferred design on WhatsApp: {links['whatsapp']}"
    if category == "ordering":
        return f"Thank you! You can order here: {link} or on WhatsApp: {links['whatsapp']}"
    return "Thank you so much for your kind words! 💐"


def ingest_comment(session, *, platform: str, external_id: str, author: str, text: str,
                   post_id: int | None = None, product_sku: str | None = None) -> Inquiry | None:
    if session.query(Inquiry).filter_by(external_id=external_id).one_or_none():
        return None
    cat, hi = categorise(text)
    product = session.query(Product).filter_by(sku=product_sku).one_or_none() if product_sku else None
    inq = Inquiry(platform=platform, external_id=external_id, post_id=post_id, author_handle=author, text=text,
                  category=cat, high_intent=hi, draft_reply=draft_reply(cat, product), reply_status="draft")
    session.add(inq)
    return inq


def fetch_instagram_comments(session, http: httpx.Client | None = None) -> int:
    token = os.environ["META_PAGE_ACCESS_TOKEN"]
    n = 0
    with (http or httpx.Client(timeout=60)) as c:
        for pub in session.query(Publication).filter_by(platform="instagram", status="published").all():
            r = c.get(f"{GRAPH}/{pub.platform_post_id}/comments",
                      params={"fields": "id,text,username,timestamp", "access_token": token})
            r.raise_for_status()
            for cm in r.json().get("data", []):
                if ingest_comment(session, platform="instagram", external_id=cm["id"], author=cm.get("username", ""),
                                  text=cm.get("text", ""), post_id=pub.post_id, product_sku=pub.post.product_sku):
                    n += 1
    return n


def send_approved_replies(session, http: httpx.Client | None = None) -> int:
    """Posts ONLY replies the owner approved, as public comment replies."""
    token = os.environ["META_PAGE_ACCESS_TOKEN"]
    sent = 0
    with (http or httpx.Client(timeout=60)) as c:
        for inq in session.query(Inquiry).filter_by(platform="instagram", reply_status="approved").all():
            r = c.post(f"{GRAPH}/{inq.external_id}/replies", data={"message": inq.draft_reply, "access_token": token})
            if r.status_code < 400:
                inq.reply_status = "sent"
                sent += 1
                audit(session, "engagement_agent", "reply_sent", f"inquiry:{inq.id}")
    return sent
