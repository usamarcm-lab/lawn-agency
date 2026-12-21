"""Agent 1: Fashion Trend Researcher.

Input : run_date, brand settings, (offline) saved evidence file data/research_evidence/<date>.json
Output: Daily Fashion Trend Report (dict, schema TREND_REPORT_SCHEMA), stored in reports(kind='trends').

live    -> Claude + web search; every trend must cite a URL found in this run.
offline -> deterministic extraction from the saved evidence file. No API cost; used for tests and demos.
"""
import json
import re
from datetime import date

from app.agents.base import Agent
from app.config import DATA_DIR, brand
from app.models import Report

_str = {"type": "string"}
_strs = {"type": "array", "items": _str}
TREND_ITEM = {
    "type": "object", "additionalProperties": False,
    "required": ["name", "source_urls", "observed_date", "evidence", "verified",
                 "relevance", "content_opportunity", "video_concept"],
    "properties": {"name": _str, "source_urls": _strs, "observed_date": _str, "evidence": _str,
                   "verified": {"type": "boolean"}, "relevance": _str,
                   "content_opportunity": _str, "video_concept": _str},
}
CITED = {"type": "object", "additionalProperties": False, "required": ["value", "source_urls"],
         "properties": {"value": _str, "source_urls": _strs}}
TREND_REPORT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["report_date", "trends", "colors", "prints", "collections", "outfit_combinations",
                 "hooks", "video_formats", "customer_questions", "seasonal_interests",
                 "predictions", "unavailable_data"],
    "properties": {
        "report_date": _str,
        "trends": {"type": "array", "items": TREND_ITEM},
        "colors": {"type": "array", "items": CITED},
        "prints": {"type": "array", "items": CITED},
        "collections": {"type": "array", "items": CITED},
        "outfit_combinations": _strs,
        "hooks": _strs,
        "video_formats": _strs,
        "customer_questions": {"type": "array", "items": CITED},
        "seasonal_interests": _strs,
        "predictions": _strs,
        "unavailable_data": _strs,
    },
}

SYSTEM = """You are the Daily Fashion Intelligence Specialist for a Pakistani women's unstitched lawn brand
(affordable premium, PKR 2,500-5,000, audience women 18-40). Research with web search and report only what
you can cite. Rules: every trend and list item cites URLs you actually opened in this run; mark verified=false
for anything that is your inference and put pure forecasts in `predictions`; never invent hashtags, view counts,
engagement figures or sales; list what you could not access (e.g. Instagram/TikTok metrics behind login)
in `unavailable_data`. Prefer sources from the last 60 days; give each source's date."""

# ---- offline extraction ---------------------------------------------------
COLOR_WORDS = ["powder blue", "mint green", "butter yellow", "tea pink", "ivory", "coral", "mustard",
               "emerald", "turquoise", "electric blue", "black", "white", "blush pink", "earthy"]
PRINT_WORDS = {"clean florals with white space": ["white space", "cleaner layouts", "less crowded", "florals redrawn"],
               "subtle geometric": ["geometric"],
               "chunri / tie-dye": ["chunri", "tie-dye"],
               "digital high-saturation prints": ["digital print"],
               "placement prints / borders": ["placement print"],
               "abstract and nature motifs": ["abstract", "nature"]}
THEMES = [
    {"name": "Soft pastels as the everyday lawn palette", "keys": ["pastel", "powder blue", "mint green"],
     "relevance": "Pastels photograph well in daylight and suit daily wear for students and working women.",
     "opportunity": "Pastel colour-matching education: which dupatta/trouser shade works with each pastel shirt.",
     "video": "3 pastel shirts, 3 ways to style each: quick cuts in natural window light with colour name captions."},
    {"name": "Minimal prints with more white space", "keys": ["white space", "cleaner layouts", "less crowded"],
     "relevance": "Matches an 'affordable premium' look: refined without heavy embellishment cost.",
     "opportunity": "'Less is more' styling content and close-ups showing print detail and clarity.",
     "video": "Macro pan across a print in natural light, then the full suit laid flat: 'simple, but not boring'."},
    {"name": "Restrained neckline embroidery instead of heavy work", "keys": ["neckline", "threadwork", "restrained"],
     "relevance": "Lets a PKR 5,000 suit feel special without designer pricing.",
     "opportunity": "Show embroidered neckline detail and suggest stitching styles that keep it the focus.",
     "video": "Slow tilt over neckline embroidery, overlay 'office se dawat tak' styling text."},
    {"name": "Chunri / tie-dye prints returning", "keys": ["chunri", "tie-dye"],
     "relevance": "Colourful, festive look that works for summer get-togethers.",
     "opportunity": "Trend explainer: what chunri is and how to wear it without looking too loud.",
     "video": "Before/after styling: chunri dupatta with a plain shirt vs full chunri suit."},
    {"name": "Trust is the deciding factor for online lawn buyers", "keys": ["wrong parcels", "replica", "inconsistent", "fake reviews", "inspect"],
     "relevance": "A reseller brand wins by proving what arrives matches what is shown.",
     "opportunity": "Real-light fabric close-ups, full component unboxing, honest note on screen colour differences.",
     "video": "Unbox a 3-piece on camera: show every piece, the fabric in sunlight and the print alignment."},
    {"name": "Simpler silhouettes: straight shirts, co-ords, shalwar comeback", "keys": ["straight-cut", "co-ord", "shalwar", "kaftan"],
     "relevance": "Unstitched buyers decide on stitching; styling ideas help them picture the final outfit.",
     "opportunity": "'Darzi ko kya design dein?' stitching-idea series for each fabric.",
     "video": "Same fabric shown as 3 stitched sketches/looks: straight shirt, frock kurta, co-ord."},
]


def _cite(evidence: dict, keys: list[str]) -> tuple[list[str], list[str], str]:
    urls, hits, dates = [], [], []
    for src in evidence["sources"]:
        for f in src["findings"]:
            if any(k.lower() in f.lower() for k in keys):
                hits.append(f)
                if src["url"] not in urls:
                    urls.append(src["url"])
                    dates.append(src["published"])
    return urls, hits, max(dates) if dates else ""


def offline_report(run_date: date, evidence: dict) -> dict:
    trends = []
    for t in THEMES:
        urls, hits, latest = _cite(evidence, t["keys"])
        if not urls:
            continue
        trends.append({"name": t["name"], "source_urls": urls, "observed_date": evidence["collected_at"],
                       "evidence": f"Mentioned in {len(urls)} source(s), latest {latest}: " + "; ".join(hits[:3]),
                       "verified": True, "relevance": t["relevance"],
                       "content_opportunity": t["opportunity"], "video_concept": t["video"]})
    trends.sort(key=lambda t: -len(t["source_urls"]))

    colors = []
    for c in COLOR_WORDS:
        urls, _, _ = _cite(evidence, [c])
        if urls:
            colors.append({"value": c, "source_urls": urls})
    colors.sort(key=lambda c: -len(c["source_urls"]))
    prints = []
    for label, keys in PRINT_WORDS.items():
        urls, _, _ = _cite(evidence, keys)
        if urls:
            prints.append({"value": label, "source_urls": urls})
    prints.sort(key=lambda p: -len(p["source_urls"]))
    collections = []
    for src in evidence["sources"]:
        for f in src["findings"]:
            if re.search(r"\b(line|collection|volume)\b|20\d\d\)", f, re.I):
                collections.append({"value": f, "source_urls": [src["url"]]})
    questions = []
    for label, keys in {"Will the product match the photos?": ["wrong parcels", "inaccurate product photos", "replica"],
                        "Is the quality consistent / original?": ["inconsistent", "replica", "fake reviews"],
                        "Can I check the parcel before paying (COD)?": ["cod", "inspect"],
                        "How do returns or exchanges work?": ["returns", "refunds"],
                        "Is the fabric light enough for summer heat?": ["fabric weight", "breathes"]}.items():
        urls, _, _ = _cite(evidence, keys)
        if urls:
            questions.append({"value": label, "source_urls": urls})

    return {
        "report_date": run_date.isoformat(),
        "trends": trends[:5],
        "colors": colors[:5],
        "prints": prints[:5],
        "collections": collections[:5],
        "outfit_combinations": ["Pastel printed shirt + plain dyed trouser + contrast dupatta",
                                "Ivory embroidered-neckline shirt + tea pink dupatta",
                                "Chunri dupatta over a solid-colour shirt for a toned-down festive look"],
        "hooks": ["'Lawn lene se pehle ye 3 cheezein check karein'", "'Screen pe kuch, ghar pe kuch aur? Dekhiye asal rang'",
                  "'Darzi ko ye design dikhayein'", "'PKR 5,000 se kam mein premium look'"],
        "video_formats": ["Natural-light fabric close-up", "Unboxing every piece of a suit", "Styling carousel / 3-ways reel",
                          "Talking-head tips with on-screen text"],
        "customer_questions": questions,
        "seasonal_interests": [evidence["seasonal_context"]["verified"]],
        "predictions": [evidence["seasonal_context"]["prediction"]],
        "unavailable_data": ["Instagram, TikTok and Facebook view/engagement counts (not accessible without platform APIs or login)",
                             "Google Trends index values (not fetched in offline mode)",
                             "Pinterest trend data (not fetched in offline mode)"],
        "_mode": "offline",
        "_evidence_file": f"data/research_evidence/trends_{evidence['collected_at']}.json",
    }


class TrendResearcher(Agent):
    name = "trend_researcher"

    def execute(self, run_date: date, evidence_file: str | None = None):
        if self.mode == "live":
            b = brand()
            prompt = (f"Today is {run_date.isoformat()} (Pakistan). Produce today's Daily Fashion Trend Report for "
                      f"{b['category']} in {b['market']}. Research Google Trends pages, Pakistani fashion news "
                      "(Dawn Images, Express Tribune, Something Haute), brand collection pages "
                      "(Khaadi, Sapphire, Gul Ahmed, Nishat Linen, Limelight, Bonanza Satrangi, Alkaram), Pinterest and "
                      "YouTube. Return 5 trends, 5 colours, 5 print styles, current/upcoming collections, outfit combinations, "
                      "hooks, video formats, common customer questions and seasonal buying interests.")
            res = self.call_llm(SYSTEM, prompt, TREND_REPORT_SCHEMA, web_search=True, max_searches=6)
            report = res.data | {"_mode": "live", "_search_results_seen": res.sources}
            # Drop any trend whose citations were not returned by the search tool in this run.
            seen = set(res.sources)
            if seen:
                report["trends"] = [t for t in report["trends"] if set(t["source_urls"]) & seen]
            usage = (res.input_tokens, res.output_tokens)
        else:
            from app.agents.common import latest_evidence
            evidence = json.loads(open(evidence_file).read()) if evidence_file else latest_evidence("trends_", run_date)
            report = offline_report(run_date, evidence)
            usage = (0, 0)
        self._save(run_date, report)
        return report, usage

    def _save(self, run_date: date, report: dict) -> None:
        existing = self.session.query(Report).filter_by(kind="trends", report_date=run_date).one_or_none()
        if existing:
            existing.payload = report
        else:
            self.session.add(Report(kind="trends", report_date=run_date, payload=report))
