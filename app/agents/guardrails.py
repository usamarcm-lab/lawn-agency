"""Checks every generated post against brand rules before it reaches the approval queue."""
import re

BANNED = [
    (r"\b\d{1,2}\s?%\s?(off|discount)|\bsale\b|\bdiscount\b", "Mentions a discount or sale (needs owner approval)"),
    (r"deliver(y|ed)?\s+(in|within)\s+\d+\s*(day|hour|din)", "Promises a delivery time"),
    (r"\b(guaranteed|100%\s*original|best quality in pakistan)\b", "Unverifiable product claim"),
    (r"\b\d[\d,.]*\s*(k\s)?(views|followers|likes)\b", "Quotes engagement numbers"),
]


def check_post(post: dict, product: dict | None) -> list[str]:
    """Return a list of blockers. Empty list = post may be approved."""
    text = " ".join(str(post.get(k, "")) for k in ("caption", "script", "voiceover", "on_screen_text", "cta", "hook"))
    blockers = [msg for pat, msg in BANNED if re.search(pat, text, re.I)]
    prices = {int(p.replace(",", "")) for p in re.findall(r"(?:PKR|Rs\.?)\s?([\d,]{3,})", text, re.I)}
    if product is None:
        if prices:
            blockers.append("Quotes a price in a non-product post")
        return blockers
    if prices and prices != {product.get("price_pkr")}:
        blockers.append(f"Price in copy {sorted(prices)} does not match catalogue price {product.get('price_pkr')}")
    if product.get("stock", 0) <= 0:
        blockers.append(f"{product['sku']} is out of stock")
    if product.get("is_sample"):
        blockers.append(f"{product['sku']} is SAMPLE data. Replace with a real, owner-verified product")
    if not product.get("photos"):
        blockers.append(f"No real product photos for {product['sku']}. Product videos must use the brand's own photos")
    if not product.get("product_url"):
        blockers.append(f"No product page link for {product['sku']}")
    if not product.get("price_pkr"):
        blockers.append(f"Price for {product['sku']} is not verified")
    return blockers
