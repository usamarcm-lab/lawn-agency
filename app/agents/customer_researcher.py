"""Agent 3: Customer Psychology & Sales Research.

Input : run_date, trend evidence (customer pain points), our own inquiries table (real comments/DMs).
Output: Daily Customer Insights Report: personas, motivations, objections, questions, content answers.
"""
from collections import Counter
from datetime import date, timedelta

from app.agents.base import Agent
from app.agents.common import _str, _strs, latest_evidence, save_report
from app.models import Inquiry

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["report_date", "personas", "motivations", "objections", "content_answers", "inquiry_summary", "sources"],
    "properties": {
        "report_date": _str,
        "personas": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                     "required": ["name", "age", "situation", "wants", "worries", "budget_pkr", "best_channel"],
                     "properties": {k: _str for k in ["name", "age", "situation", "wants", "worries", "budget_pkr", "best_channel"]}}},
        "motivations": _strs,
        "objections": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                       "required": ["objection", "evidence", "source_urls"], "properties": {"objection": _str, "evidence": _str, "source_urls": _strs}}},
        "content_answers": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                            "required": ["problem", "content_idea", "format"], "properties": {"problem": _str, "content_idea": _str, "format": _str}}},
        "inquiry_summary": {"type": "object", "additionalProperties": False,
                            "required": ["window_days", "total", "by_category", "high_intent"],
                            "properties": {"window_days": {"type": "integer"}, "total": {"type": "integer"},
                                           "by_category": {"type": "object", "additionalProperties": {"type": "integer"}},
                                           "high_intent": {"type": "integer"}}},
        "sources": _strs,
    },
}
SYSTEM = """You research what Pakistani women want when buying unstitched lawn online. Use public evidence
(news, reviews, forums, Q&A) and the brand's own inquiry data provided. Cite URLs for every objection. Do not
invent survey percentages. Personas are clearly labelled as working assumptions built from the evidence."""

PERSONAS = [
    {"name": "Ayesha, university student", "age": "19-23", "situation": "Buys 1-2 suits a season, shops from Instagram on her phone",
     "wants": "Trendy prints that look premium in photos with friends", "worries": "Getting something different from the picture; wasting pocket money",
     "budget_pkr": "2,500-3,500", "best_channel": "Instagram Reels + DM / WhatsApp"},
    {"name": "Sana, working woman", "age": "25-35", "situation": "Needs office-appropriate lawn for 5 days a week",
     "wants": "Light breathable fabric, decent print, quick ordering", "worries": "Quality consistency, late delivery, stitching ideas",
     "budget_pkr": "3,500-5,000", "best_channel": "Instagram + website checkout"},
    {"name": "Farah, homemaker", "age": "30-40", "situation": "Buys for herself and sometimes daughters/mother; prefers COD",
     "wants": "Value for money, complete 3-piece, durable colours", "worries": "Paying before seeing the parcel; returns",
     "budget_pkr": "2,500-5,000", "best_channel": "Facebook + WhatsApp"},
]


def summarise_inquiries(session, run_date: date, days: int = 7) -> dict:
    since = run_date - timedelta(days=days)
    rows = session.query(Inquiry).filter(Inquiry.received_at >= since).all()
    return {"window_days": days, "total": len(rows), "by_category": dict(Counter(r.category for r in rows)),
            "high_intent": sum(r.high_intent for r in rows)}


def offline_report(run_date: date, evidence: dict, inquiries: dict) -> dict:
    def find(*keys):
        hits, urls = [], []
        for s in evidence["sources"]:
            for f in s["findings"]:
                if any(k in f.lower() for k in keys):
                    hits.append(f)
                    urls.append(s["url"]) if s["url"] not in urls else None
        return "; ".join(hits[:2]), urls
    objections = []
    for label, keys in [("What arrives may not match the photos", ["wrong parcel", "inaccurate", "replica"]),
                        ("Quality is inconsistent between orders", ["inconsistent", "quality"]),
                        ("Can't inspect the parcel before paying COD", ["inspect", "cod"]),
                        ("Returns/refunds are slow or unclear", ["returns", "refund"]),
                        ("Fake reviews and fake discounts", ["fake"])]:
        ev, urls = find(*keys)
        if urls:
            objections.append({"objection": label, "evidence": ev, "source_urls": urls})
    return {
        "report_date": run_date.isoformat(),
        "personas": PERSONAS,
        "motivations": ["Premium look within PKR 5,000", "Comfort in heat (light, breathable lawn)",
                        "Being on-trend for events and social photos", "Complete 3-piece value", "Easy ordering (WhatsApp, COD)"],
        "objections": objections,
        "content_answers": [
            {"problem": "Colours look different on screen", "content_idea": "Same suit filmed in sunlight, shade and indoor bulb", "format": "15-20s reel"},
            {"problem": "Is the price justified?", "content_idea": "Lay out every piece and measure the dupatta/shirt length on camera", "format": "Unboxing reel"},
            {"problem": "Fabric quality worry", "content_idea": "Macro texture shots + hold-to-light test", "format": "Close-up reel"},
            {"problem": "COD/inspection worry", "content_idea": "Explain our exact COD and exchange policy (once the owner confirms it)", "format": "Talking-head + text"},
            {"problem": "Doesn't know how to stitch it", "content_idea": "3 stitching ideas per fabric", "format": "Carousel / reel"},
        ],
        "inquiry_summary": inquiries,
        "sources": sorted({u for o in objections for u in o["source_urls"]}),
        "_note": "Personas are working assumptions from public evidence until real customer data accumulates.",
        "_mode": "offline",
    }


class CustomerResearcher(Agent):
    name = "customer_researcher"

    def execute(self, run_date: date, **_):
        inquiries = summarise_inquiries(self.session, run_date)
        if self.mode == "live":
            import json
            prompt = (f"Today is {run_date}. Our last 7 days of customer inquiries: {json.dumps(inquiries)}. "
                      "Research Pakistani women's buying motivations, price sensitivity, fabric preferences, objections, "
                      "delivery/COD concerns, complaints and reasons for abandoning purchases of unstitched lawn. "
                      "Build 3 personas and 5 content answers to real problems.")
            res = self.call_llm(SYSTEM, prompt, SCHEMA, web_search=True, max_searches=3)
            report, usage = res.data | {"_mode": "live"}, (res.input_tokens, res.output_tokens)
        else:
            report, usage = offline_report(run_date, latest_evidence("trends_", run_date), inquiries), (0, 0)
        save_report(self.session, "customers", run_date, report)
        return report, usage
