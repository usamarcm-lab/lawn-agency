"""GitHub glue: approval issues, POST IT comments, weekly report issues.

  python -m scripts.github_issue approval-issue DATE RUN_ID   # after the daily run
  python -m scripts.github_issue handle-comment               # on issue_comment events
  python -m scripts.github_issue weekly-issue DATE            # after the weekly report
  python -m scripts.github_issue comment ISSUE "text"         # post a note
Uses GITHUB_TOKEN and GITHUB_REPOSITORY (set automatically inside GitHub Actions).
"""
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import httpx

from app.config import APPROVAL_PHRASE, CONTENT_DIR

API = "https://api.github.com"


def gh(method: str, path: str, **kw) -> dict:
    r = httpx.request(method, f"{API}/repos/{os.environ['GITHUB_REPOSITORY']}{path}", timeout=60,
                      headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                               "Accept": "application/vnd.github+json"}, **kw)
    r.raise_for_status()
    return r.json() if r.content else {}


def approval_markdown(day: str, run_id: str) -> str:
    pkg = json.loads((CONTENT_DIR / day / "approval_package.json").read_text())
    server, repo = os.getenv("GITHUB_SERVER_URL", "https://github.com"), os.getenv("GITHUB_REPOSITORY", "")
    t, c, cu = pkg["trends"], pkg.get("competitors") or {}, pkg.get("customers") or {}
    out = [f"<!-- lawn-date: {day} run: {run_id} -->",
           f"Videos, covers and captions: [download from this run]({server}/{repo}/actions/runs/{run_id}) (artifact `content-{day}`).", ""]
    if t.get("_mode") == "offline":
        out.append(f"> ⚠️ Live research is off (no ANTHROPIC_API_KEY secret), so this repeats saved research from "
                   f"{t.get('_evidence_file', 'an earlier day')}. Add the secret to get fresh research every morning.")
    for w in (t.get("_warning"), c.get("_warning"), cu.get("_warning")):
        if w:
            out.append(f"> ⚠️ {w}")
    out += ["## Trends"] + [f"- **{x['name']}** — {x['content_opportunity']} ([source]({x['source_urls'][0]}))" for x in t["trends"]]
    out += ["", "## Competitor insights"] + [f"- {i['insight']}" for i in c.get("insights", [])[:3]]
    out += ["", "## Customer insights"] + [f"- {o['objection']}" for o in cu.get("objections", [])[:3]]
    for p in pkg["posts"]:
        brief = json.loads((CONTENT_DIR / day / f"Post-{p['slot'][-1]}" / "brief.json").read_text())
        out += ["", f"## {p['slot'].replace('_', ' ').title()} · {brief['publish_time']} PKT · {', '.join(brief['platforms'])}",
                f"**{brief['title']}** ({brief['post_type']})", "", f"**Hook:** {brief['hook']}", "",
                "**Caption**", "```", brief["caption"], "```", f"**Hashtags:** {' '.join(brief['hashtags'])}",
                f"**CTA:** {brief['cta']}"]
        if p["blockers"]:
            out += ["", "**Blocked, cannot be approved yet:**"] + [f"- {b}" for b in p["blockers"]]
    sp = pkg["sales_plan"]
    out += ["", "## Organic sales plan", f"- Target: {sp['target_customer']}", f"- Product: {sp['product_to_promote']}",
            f"- Expected action: {sp['expected_action']}", f"- WhatsApp opener: {sp['whatsapp_cta']}",
            "", f"ElevenLabs voiceover estimate: {pkg.get('elevenlabs_credits_needed', 0)} credits (not generated).",
            "", "---", f"Reply **{APPROVAL_PHRASE}** to approve every unblocked post, or **{APPROVAL_PHRASE} 1** / "
            f"**{APPROVAL_PHRASE} 2** for one. Approved posts go out at their time. Anything else = not approved."]
    return "\n".join(out)


def ensure_label(name: str, color: str) -> None:
    try:
        gh("POST", "/labels", json={"name": name, "color": color})
    except httpx.HTTPStatusError:
        pass  # already exists


def approval_issue(day: str, run_id: str) -> None:
    ensure_label("approval", "7A2E4D")
    issue = gh("POST", "/issues", json={"title": f"Approve today's posts: {day}", "labels": ["approval"],
                                        "body": approval_markdown(day, run_id)})
    print(issue["html_url"])


def handle_comment() -> None:
    from app.agents.social_publisher import PublishBlocked, approve
    from app.models import Post, SessionLocal
    ev = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    body, who = ev["comment"]["body"].strip(), ev["comment"]["user"]["login"]
    issue = ev["issue"]
    m = re.fullmatch(rf"{re.escape(APPROVAL_PHRASE)}(?:\s+([12]))?", body)
    if not m or who != ev["repository"]["owner"]["login"]:
        print("Not an approval from the owner; nothing to do.")
        return
    day = re.search(r"lawn-date: (\d{4}-\d{2}-\d{2})", issue["body"] or "").group(1)
    slots = [f"post_{m.group(1)}"] if m.group(1) else ["post_1", "post_2"]
    notes = []
    with SessionLocal() as s:
        for slot in slots:
            p = s.query(Post).filter_by(post_date=date.fromisoformat(day), slot=slot).one_or_none()
            if not p:
                notes.append(f"{slot}: not found")
                continue
            try:
                approve(s, p, APPROVAL_PHRASE, approver=who)
                notes.append(f"{slot}: approved, goes out at {p.scheduled_time} PKT")
            except PublishBlocked as e:
                notes.append(f"{slot}: NOT approved: {e}")
        s.commit()
    gh("POST", f"/issues/{issue['number']}/comments", json={"body": "\n".join(f"- {n}" for n in notes)})
    print("\n".join(notes))


def weekly_issue(day: str) -> None:
    ensure_label("weekly-report", "C9A46A")
    md = (CONTENT_DIR / "weekly" / f"{day}.md").read_text()
    print(gh("POST", "/issues", json={"title": f"Weekly report: {day}", "labels": ["weekly-report"], "body": md})["html_url"])


def comment(number: str, text: str) -> None:
    gh("POST", f"/issues/{number}/comments", json={"body": text})


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    {"approval-issue": approval_issue, "handle-comment": handle_comment,
     "weekly-issue": weekly_issue, "comment": comment}[cmd](*args)
