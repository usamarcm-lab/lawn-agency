"""Agent 2: Competitor Intelligence.

Input : run_date, competitor list (config/competitors.json), (offline) saved evidence.
Output: Daily Competitor Intelligence Report, stored in reports(kind='competitors').
Rule  : public information only; metrics that cannot be seen are listed as unavailable, never estimated.
"""
import json
from datetime import date

from app.agents.base import Agent
from app.agents.common import _str, _strs, latest_evidence, save_report
from app.config import CONFIG_DIR

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["report_date", "competitors", "insights", "gaps", "unavailable_metrics"],
    "properties": {
        "report_date": _str,
        "competitors": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["brand", "observations", "source_urls"],
            "properties": {"brand": _str, "source_urls": _strs, "observations": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["area", "observation", "why_it_works"],
                "properties": {"area": {"type": "string", "enum": [
                    "product_presentation", "hooks", "formats", "captions", "hashtags", "pricing",
                    "promotions", "engagement", "launch_strategy", "content_marketing"]},
                    "observation": _str, "why_it_works": _str}}}}}},
        "insights": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                     "required": ["insight", "source_urls"], "properties": {"insight": _str, "source_urls": _strs}}},
        "gaps": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                 "required": ["gap", "our_move"], "properties": {"gap": _str, "our_move": _str}}},
        "unavailable_metrics": _strs,
    },
}

SYSTEM = """You are a social media competitor analyst for a small Pakistani unstitched-lawn reseller
(affordable premium, PKR 2,500-5,000). Study only publicly accessible content from the last 30 days
(brand sites, public Instagram/Facebook/YouTube pages, press). Explain WHY content appears to work.
Never invent views, likes, sales or engagement rates; if you cannot see a number, list it under
unavailable_metrics. Identify gaps a small, relatable brand can win without copying anyone."""

AREA_RULES = [  # keyword -> (area, why it works)
    ("concept", "launch_strategy", "Named sub-lines give each drop its own story and a reason to post again."),
    ("Volume", "launch_strategy", "Staggered drops keep the feed fresh across the whole season."),
    ("capsule", "launch_strategy", "Small named capsules create urgency without discounting."),
    ("editorial", "content_marketing", "Story-led content sells a feeling before the product."),
    ("celebrit", "engagement", "Familiar faces borrow trust and reach."),
    ("Shop", "content_marketing", "Every piece of content has one clear next step."),
    ("SEO", "content_marketing", "Search guides capture buyers who are already shopping."),
    ("price tiers", "pricing", "Being open about price ranges reduces hesitation."),
    ("sale", "promotions", "Discount events drive spikes but train buyers to wait."),
    ("Product names", "product_presentation", "Consistent naming makes products easy to search and compare."),
    ("embroidered", "product_presentation", "Embroidery signals value in thumbnails."),
    ("mix-and-match", "product_presentation", "Separates widen use cases per purchase."),
]


def offline_report(run_date: date, evidence: dict) -> dict:
    comps = []
    for c in evidence["competitors"]:
        obs = []
        for src in c["sources"]:
            for f in src["findings"]:
                area, why = next(((a, w) for k, a, w in AREA_RULES if k.lower() in f.lower()),
                                 ("product_presentation", "Clear, consistent presentation helps buyers decide."))
                obs.append({"area": area, "observation": f, "why_it_works": why})
        comps.append({"brand": c["brand"], "source_urls": [s["url"] for s in c["sources"]], "observations": obs})

    def urls_for(*brands):
        return [u for c in comps if c["brand"] in brands for u in c["source_urls"]]
    return {
        "report_date": run_date.isoformat(),
        "competitors": comps,
        "insights": [
            {"insight": "Big brands launch in named capsules and volumes rather than one big drop, giving them repeated reasons to post.",
             "source_urls": urls_for("Sapphire", "Gul Ahmed", "Khaadi")},
            {"insight": "Large brands lean on celebrity/editorial storytelling; trust comes from famous faces, not from showing the product unfiltered.",
             "source_urls": urls_for("Sapphire")},
            {"insight": "Discount banners (flat 30-40%) are common; competing on discounts is a race a small reseller cannot win.",
             "source_urls": urls_for("Alkaram (reference)", "Gul Ahmed")},
        ],
        "gaps": [
            {"gap": "Big brands rarely show the unfiltered parcel and every piece in daylight.",
             "our_move": "Own 'what you see is what arrives': daily no-filter unboxing and fabric-in-sunlight reels."},
            {"gap": "Celebrity content feels distant for students and housewives on a PKR 5,000 budget.",
             "our_move": "Relatable real-customer styling (with consent) and 'darzi ko kya design dein' stitching ideas."},
            {"gap": "Search guides are long blog posts, not short videos.",
             "our_move": "Turn each buying-guide question into a 20-30s Roman Urdu reel with a searchable caption."},
            {"gap": "Collections are huge (hundreds of listings), which makes choosing hard.",
             "our_move": "Curate: 'Top 3 under PKR 5,000 this week' posts that do the choosing for her."},
        ],
        "unavailable_metrics": ["Instagram/Facebook/TikTok views, likes, saves and shares for competitor posts (not readable without platform access)",
                                "Competitor sales and conversion (private)",
                                "Reel durations and hooks from the last 30 days (needs Instagram access or a social listening tool)"],
        "_mode": "offline",
    }


class CompetitorAnalyst(Agent):
    name = "competitor_analyst"

    def execute(self, run_date: date, **_):
        competitors = json.loads((CONFIG_DIR / "competitors.json").read_text())["competitors"]
        if self.mode == "live":
            prompt = (f"Today is {run_date}. Analyse these competitors' public content from the last 30 days: "
                      f"{json.dumps(competitors)}. Cover top reels/posts you can see, presentation, hooks, formats, "
                      "captions, hashtags, pricing, promotions and launch strategy. Then list gaps for our brand.")
            res = self.call_llm(SYSTEM, prompt, SCHEMA, web_search=True, max_searches=4)
            report, usage = res.data | {"_mode": "live", "_search_results_seen": res.sources}, (res.input_tokens, res.output_tokens)
        else:
            report, usage = offline_report(run_date, latest_evidence("competitors_", run_date)), (0, 0)
        save_report(self.session, "competitors", run_date, report)
        return report, usage
