"""Agent 4: Content Strategist & Scriptwriter.

Input : trend report (Agent 1), optional competitor / customer reports (Agents 2-3), brand settings,
        product catalogue (in-stock, verified fields only).
Output: exactly two post briefs (discovery + product_sales), each with the 15 required fields.
"""
from datetime import date

from app.agents.base import Agent
from app.config import brand, schedule

_str = {"type": "string"}
POST_FIELDS = ["post_type", "title", "objective", "target_audience", "concept", "hook", "script", "voiceover",
               "voiceover_language", "scenes", "on_screen_text", "caption", "hashtags", "cta", "publish_time",
               "platforms", "expected_customer_action", "product_sku", "trend_used"]
POST_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": POST_FIELDS,
    "properties": {
        "post_type": {"type": "string", "enum": ["discovery", "product_sales"]},
        "title": _str, "objective": _str, "target_audience": _str, "concept": _str, "hook": _str,
        "script": _str, "voiceover": _str,
        "voiceover_language": {"type": "string", "enum": ["English", "Roman Urdu", "Mixed"]},
        "scenes": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                   "required": ["seconds", "visual", "on_screen_text", "transition"],
                   "properties": {"seconds": _str, "visual": _str, "on_screen_text": _str, "transition": _str}}},
        "on_screen_text": {"type": "array", "items": _str},
        "caption": _str, "hashtags": {"type": "array", "items": _str}, "cta": _str, "publish_time": _str,
        "platforms": {"type": "array", "items": _str}, "expected_customer_action": _str,
        "product_sku": {"type": ["string", "null"]}, "trend_used": _str,
    },
}
PLAN_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["posts", "organic_sales_plan"],
               "properties": {"posts": {"type": "array", "items": POST_SCHEMA},
                              "organic_sales_plan": {"type": "object", "additionalProperties": False,
                                  "required": ["target_customer", "product_to_promote", "expected_action", "website_link", "whatsapp_cta"],
                                  "properties": {k: _str for k in ["target_customer", "product_to_promote", "expected_action", "website_link", "whatsapp_cta"]}}}}

SYSTEM = """You are the content strategist and short-form scriptwriter for a Pakistani women's unstitched lawn brand.
Write exactly two original posts: Post 1 'discovery' (education/styling, no hard sell, no prices) and Post 2
'product_sales' (one product from the catalogue provided). Videos are 20-45 seconds, 9:16. Use natural Roman Urdu
mixed with simple English, the way Pakistani women talk on Instagram, never robotic. First 3 seconds must hook.
Build trust before selling. Hard rules: use ONLY product facts given in the catalogue (name, pieces, components,
colours, price); never invent fabric composition, discounts, sale offers, delivery times or stock claims; never
quote view or follower numbers; do not copy competitor content; hashtags must be plain descriptive tags relevant
to lawn/Pakistani fashion, max 12, no claims they are trending."""


def _hashtags(*extra: str) -> list[str]:
    return ["#lawn", "#unstitchedlawn", "#pakistanifashion", "#lawnsuits", "#summerlawn", *extra]


def offline_plan(run_date: date, trends: dict, products: list[dict]) -> dict:
    """Rule-based fallback so the pipeline runs without an API key. Uses only report + catalogue facts."""
    b, sched = brand(), {p["slot"]: p for p in schedule()["posts"]}
    links = b["sales_channels"]
    trend_names = [t["name"] for t in trends["trends"]]
    top_colors = [c["value"] for c in trends["colors"]]

    # Post 1: education built on the strongest trend that is not purely about trust.
    t1 = next((t for t in trends["trends"] if "Trust" not in t["name"]), trends["trends"][0])
    colors_line = ", ".join(top_colors[:3]) or "pastels"
    post1 = {
        "post_type": "discovery",
        "title": "Lawn lene se pehle ye 3 cheezein check karein",
        "objective": "Reach new women 18-40 with a save-worthy buying guide; grow followers.",
        "target_audience": "University students and working women buying lawn online for the season",
        "concept": f"Quick buying guide tied to the trend '{t1['name']}': fabric in daylight, all pieces, print clarity.",
        "hook": "Online lawn mangwaya aur ghar pe kuch aur nikla? Ye 3 cheezein pehle check karein.",
        "script": "",
        "voiceover": ("Online lawn mangwaya aur ghar pe kuch aur nikla? Ye 3 cheezein pehle check karein. "
                      "Number one: fabric ki photo din ki roshni mein maangein, filter wali nahi. "
                      "Number two: poochein suit mein kitne pieces hain: shirt, dupatta, trouser, sab. "
                      f"Number three: print saaf hai ya bikhra hua? Is season clean prints aur {colors_line} jaise soft colours chal rahe hain. "
                      "Is video ko save kar lein taake agli shopping pe kaam aaye, aur aisi aur tips ke liye follow karein."),
        "voiceover_language": "Roman Urdu",
        "scenes": [
            {"seconds": "0-3", "visual": "Close-up: hands opening a parcel, then a frown-to-camera reaction", "on_screen_text": "Online lawn ka dhoka? 😩", "transition": "hard cut"},
            {"seconds": "3-10", "visual": "Fabric held to a sunny window vs same fabric under warm bulb", "on_screen_text": "1. Din ki roshni mein photo", "transition": "whip pan"},
            {"seconds": "10-18", "visual": "Shirt, dupatta, trouser laid flat one by one", "on_screen_text": "2. Kitne pieces?", "transition": "stop-motion"},
            {"seconds": "18-26", "visual": f"Macro pan over a clean print in {colors_line}", "on_screen_text": "3. Print saaf hai?", "transition": "slow zoom"},
            {"seconds": "26-32", "visual": "Logo end card", "on_screen_text": "Save karein • Follow karein", "transition": "fade"},
        ],
        "on_screen_text": ["Online lawn ka dhoka? 😩", "1. Din ki roshni mein photo", "2. Kitne pieces?", "3. Print saaf hai?", "Save karein • Follow karein"],
        "caption": ("Lawn shopping online? Save this before you order 💾\n"
                    "1) Daylight fabric photo 2) Count every piece 3) Check the print clarity.\n"
                    f"This season's soft palette: {colors_line}.\n"
                    "Aap online lawn lete waqt sabse pehle kya check karti hain? Comment mein batayein 👇"),
        "hashtags": _hashtags("#lawnshopping", "#lawntips", "#pakistanistyle"),
        "cta": "Save this video and follow for weekly lawn tips",
        "publish_time": sched["post_1"]["publish_time"],
        "platforms": sched["post_1"]["platforms"],
        "expected_customer_action": "Save, comment with their own checklist, follow",
        "product_sku": None,
        "trend_used": t1["name"],
    }
    post1["script"] = post1["voiceover"]

    # Post 2: in-stock product whose colours best match trending colours.
    in_stock = [p for p in products if p.get("stock", 0) > 0]
    if not in_stock:
        raise ValueError("No in-stock products in the catalogue; cannot create the product post.")
    def score(p):
        return sum(c in top_colors for c in p["colors"]) + sum(1 for t in trend_names if any(w in t.lower() for w in p["print_style"].lower().split()))
    prod = max(in_stock, key=score)
    comps = ", ".join(prod["components"])
    price = f"PKR {prod['price_pkr']:,}" if prod.get("price_pkr") else "[price to be verified]"
    colors = " aur ".join(prod["colors"])
    post2 = {
        "post_type": "product_sales",
        "title": f"Asal roshni mein: {prod['name']}",
        "objective": "Turn viewers into WhatsApp / website inquiries by proving what arrives matches what is shown.",
        "target_audience": "Value-seeking women 22-40 who want a premium look within PKR 5,000",
        "concept": "Unfiltered unboxing in natural light: every piece shown, print close-up, honest colour note.",
        "hook": "Filter nahi, asal roshni. Dekhiye parcel mein sach mein kya aata hai.",
        "script": "",
        "voiceover": (f"Filter nahi, asal roshni. Ye hai hamara {prod['name']}. "
                      f"Is {prod['pieces']}-piece suit mein aata hai: {comps}. "
                      f"Rang hain {colors}, aur print {prod['print_style']}. "
                      "Screen pe rang thoda alag lag sakta hai, isi liye hum din ki roshni mein dikhate hain. "
                      f"Price {price}. Order ya sawal ke liye WhatsApp karein, link bio mein."),
        "voiceover_language": "Roman Urdu",
        "scenes": [
            {"seconds": "0-3", "visual": "Brand parcel opened by the window, no filter label", "on_screen_text": "No filter. Asal roshni ☀️", "transition": "hard cut"},
            {"seconds": "3-12", "visual": "Each component lifted out one by one (brand's own photos/video)", "on_screen_text": f"{prod['pieces']}-piece: {comps}", "transition": "match cut"},
            {"seconds": "12-20", "visual": "Macro on print and colours in sunlight", "on_screen_text": f"{colors} • {prod['print_style']}", "transition": "slow push-in"},
            {"seconds": "20-26", "visual": "Fabric draped on shoulder in mirror", "on_screen_text": "Screen pe rang thoda alag ho sakta hai", "transition": "crossfade"},
            {"seconds": "26-32", "visual": "Price card + WhatsApp icon + logo", "on_screen_text": f"{price} • WhatsApp karein", "transition": "fade"},
        ],
        "on_screen_text": ["No filter. Asal roshni ☀️", f"{prod['pieces']}-piece: {comps}", f"{colors} • {prod['print_style']}",
                           "Screen pe rang thoda alag ho sakta hai", f"{price} • WhatsApp karein"],
        "caption": (f"{prod['name']} — shown in natural daylight, no filter ☀️\n"
                    f"Includes: {comps}.\nColours: {' and '.join(prod['colors'])}.\nPrice: {price}.\n"
                    "Screen colours can vary slightly; message us for more daylight photos.\n"
                    f"Order on WhatsApp: {links['whatsapp']}  |  Website: {links['website']}"),
        "hashtags": _hashtags(f"#{prod['pieces']}piecesuit", "#lawncollection", "#newarrivals"),
        "cta": "WhatsApp us to order or ask for more daylight photos",
        "publish_time": sched["post_2"]["publish_time"],
        "platforms": sched["post_2"]["platforms"],
        "expected_customer_action": "Send a WhatsApp inquiry or visit the product page",
        "product_sku": prod["sku"],
        "trend_used": next((t for t in trend_names if "Trust" in t), trend_names[0]),
    }
    post2["script"] = post2["voiceover"]
    return {"posts": [post1, post2],
            "organic_sales_plan": {"target_customer": post2["target_audience"], "product_to_promote": prod["name"],
                                   "expected_action": post2["expected_customer_action"],
                                   "website_link": prod.get("product_url") or links["website"],
                                   "whatsapp_cta": f"Assalam o Alaikum! Mujhe {prod['name']} ke baare mein maloomat chahiye."}}


class ContentStrategist(Agent):
    name = "content_strategist"

    def execute(self, run_date: date, trends: dict, products: list[dict],
                competitors: dict | None = None, customers: dict | None = None):
        if self.mode == "live":
            import json
            b = brand()
            safe_products = [{k: p[k] for k in ("sku", "name", "pieces", "components", "colors", "print_style", "price_pkr", "stock")}
                             for p in products if p.get("stock", 0) > 0]
            prompt = (f"Date: {run_date}. Brand: {json.dumps(b)}\nSchedule: {json.dumps(schedule()['posts'])}\n"
                      f"Trend report: {json.dumps(trends)}\nCompetitor report: {json.dumps(competitors or {})}\n"
                      f"Customer insights: {json.dumps(customers or {})}\nIn-stock catalogue: {json.dumps(safe_products)}\n"
                      "Pick the two strongest opportunities and write both posts.")
            res = self.call_llm(SYSTEM, prompt, PLAN_SCHEMA, effort="medium")
            plan, usage = res.data, (res.input_tokens, res.output_tokens)
        else:
            plan, usage = offline_plan(run_date, trends, products), (0, 0)
        types = sorted(p["post_type"] for p in plan["posts"])
        if types != ["discovery", "product_sales"]:
            raise ValueError(f"Expected one discovery and one product_sales post, got {types}")
        return plan, usage
