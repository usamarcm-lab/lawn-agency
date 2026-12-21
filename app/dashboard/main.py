"""Content approval dashboard. Run: uvicorn app.dashboard.main:app --reload"""
import os
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from app.agents.guardrails import check_post
from app.agents.social_publisher import PublishBlocked, approve
from app.config import APPROVAL_PHRASE, brand
from app.models import AgentRun, AuditLog, Inquiry, Post, Product, Report, SessionLocal, init_db
from app.security.audit import audit

app = FastAPI(title="Lawn Agency – Approvals")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
init_db()


def _check_token(token: str) -> None:
    expected = os.getenv("DASHBOARD_ADMIN_TOKEN", "change-me")
    if token != expected:
        raise HTTPException(403, "Wrong dashboard token")


@app.get("/", response_class=HTMLResponse)
def home(request: Request, d: str | None = None):
    with SessionLocal() as s:
        dates = [r[0] for r in s.query(Post.post_date).distinct().order_by(Post.post_date.desc()).all()]
        day = date.fromisoformat(d) if d else (dates[0] if dates else date.today())
        posts = s.query(Post).filter_by(post_date=day).order_by(Post.slot).all()
        runs = s.query(AgentRun).filter_by(run_date=day).order_by(AgentRun.started_at).all()
        rep = {k: s.query(Report).filter_by(kind=k, report_date=day).one_or_none() for k in ("trends", "competitors", "customers")}
        rep = {k: (v.payload if v else None) for k, v in rep.items()}
        return templates.TemplateResponse(request, "home.html", dict(
            brand=brand(), day=day, dates=dates, posts=posts, runs=runs, trends=rep["trends"],
            competitors=rep["competitors"], customers=rep["customers"]))


@app.get("/posts/{post_id}", response_class=HTMLResponse)
def post_detail(request: Request, post_id: int, msg: str | None = None):
    with SessionLocal() as s:
        p = s.get(Post, post_id) or (_ for _ in ()).throw(HTTPException(404))
        return templates.TemplateResponse(request, "post.html", dict(brand=brand(), p=p, msg=msg, phrase=APPROVAL_PHRASE))


@app.get("/posts/{post_id}/thumbnail.png")
def thumb(post_id: int):
    with SessionLocal() as s:
        p = s.get(Post, post_id)
        f = Path(p.asset_dir or "") / "thumbnail.png" if p else None
        if not f or not f.exists():
            raise HTTPException(404)
        return FileResponse(f)


@app.get("/posts/{post_id}/video.mp4")
def video(post_id: int):
    with SessionLocal() as s:
        p = s.get(Post, post_id)
        f = Path(p.asset_dir or "") / "video.mp4" if p else None
        if not f or not f.exists():
            raise HTTPException(404)
        return FileResponse(f, media_type="video/mp4")


@app.get("/inquiries", response_class=HTMLResponse)
def inquiries(request: Request):
    with SessionLocal() as s:
        rows = s.query(Inquiry).order_by(Inquiry.high_intent.desc(), Inquiry.received_at.desc()).limit(300).all()
        return templates.TemplateResponse(request, "inquiries.html", dict(brand=brand(), rows=rows))


@app.post("/inquiries/{inq_id}")
def inquiry_update(inq_id: int, draft_reply: str = Form(...), action: str = Form(...), token: str = Form(...)):
    _check_token(token)
    with SessionLocal() as s:
        q = s.get(Inquiry, inq_id)
        if q.reply_status != "sent":
            q.draft_reply = draft_reply
            q.reply_status = "approved" if action == "approve" else "draft"
            audit(s, "owner", f"reply_{q.reply_status}", f"inquiry:{inq_id}")
            s.commit()
    return RedirectResponse("/inquiries", 303)


@app.get("/reports/weekly", response_class=HTMLResponse)
def weekly(request: Request):
    with SessionLocal() as s:
        r = s.query(Report).filter_by(kind="weekly").order_by(Report.report_date.desc()).first()
        return templates.TemplateResponse(request, "weekly.html", dict(brand=brand(), r=r.payload if r else None,
                                                                       d=r.report_date if r else None))


@app.post("/posts/{post_id}/edit")
def edit(post_id: int, caption: str = Form(...), hashtags: str = Form(""), scheduled_time: str = Form(...),
         token: str = Form(...)):
    _check_token(token)
    with SessionLocal() as s:
        p = s.get(Post, post_id)
        if p.status in ("approved", "published"):
            return RedirectResponse(f"/posts/{post_id}?msg=Approved posts are locked", 303)
        p.caption, p.hashtags, p.scheduled_time = caption, hashtags.split(), scheduled_time
        content = dict(p.content, caption=caption, hashtags=p.hashtags)
        p.content = content
        product = s.query(Product).filter_by(sku=p.product_sku).one_or_none() if p.product_sku else None
        p.blockers = check_post(content, {k: getattr(product, k) for k in (
            "sku", "price_pkr", "stock", "is_sample", "photos", "product_url")} if product else None)
        p.revision += 1
        p.status = "pending_approval"
        audit(s, "owner", "edited", f"post:{post_id}", revision=p.revision)
        s.commit()
    return RedirectResponse(f"/posts/{post_id}?msg=Saved revision", 303)


@app.post("/posts/{post_id}/approve")
def approve_post(post_id: int, phrase: str = Form(...), token: str = Form(...)):
    _check_token(token)
    with SessionLocal() as s:
        p = s.get(Post, post_id)
        try:
            approve(s, p, phrase)
            s.commit()
            msg = "Approved. It will not publish until platform publishing is connected and enabled."
        except PublishBlocked as e:
            msg = str(e)
    return RedirectResponse(f"/posts/{post_id}?msg={msg}", 303)


@app.post("/posts/{post_id}/request-changes")
def request_changes(post_id: int, note: str = Form(...), token: str = Form(...)):
    _check_token(token)
    with SessionLocal() as s:
        p = s.get(Post, post_id)
        if p.status in ("approved", "published"):
            return RedirectResponse(f"/posts/{post_id}?msg=Approved posts are locked", 303)
        p.status = "changes_requested"
        p.content = dict(p.content, change_requests=[*p.content.get("change_requests", []), note])
        audit(s, "owner", "changes_requested", f"post:{post_id}", note=note)
        s.commit()
    return RedirectResponse(f"/posts/{post_id}?msg=Change request saved", 303)


@app.get("/products", response_class=HTMLResponse)
def products(request: Request):
    with SessionLocal() as s:
        return templates.TemplateResponse(request, "products.html", dict(brand=brand(), products=s.query(Product).all()))


@app.get("/audit", response_class=HTMLResponse)
def audit_log(request: Request):
    with SessionLocal() as s:
        rows = s.query(AuditLog).order_by(AuditLog.at.desc()).limit(200).all()
        return templates.TemplateResponse(request, "audit.html", dict(brand=brand(), rows=rows))
