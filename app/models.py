"""Database schema. SQLite for local demo, PostgreSQL in production (set DATABASE_URL)."""
from datetime import UTC, date, datetime
from sqlalchemy import (JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text,
                        UniqueConstraint, create_engine)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from app.config import DATABASE_URL


class Base(DeclarativeBase):
    pass


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    pieces: Mapped[int] = mapped_column(Integer)
    components: Mapped[list] = mapped_column(JSON, default=list)
    fabric: Mapped[str] = mapped_column(String(200))
    colors: Mapped[list] = mapped_column(JSON, default=list)
    print_style: Mapped[str] = mapped_column(String(200), default="")
    price_pkr: Mapped[int | None] = mapped_column(Integer, nullable=True)   # null = not verified
    stock: Mapped[int] = mapped_column(Integer, default=0)
    product_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    photos: Mapped[list] = mapped_column(JSON, default=list)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_by_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    agent: Mapped[str] = mapped_column(String(64))
    run_date: Mapped[date] = mapped_column(Date)
    mode: Mapped[str] = mapped_column(String(16))           # live / offline
    status: Mapped[str] = mapped_column(String(16))         # running / ok / failed
    started_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)


class Report(Base):
    """Daily trend / competitor / customer reports (one row per agent per day)."""
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("kind", "report_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))           # trends / competitors / customers / weekly
    report_date: Mapped[date] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(JSON)
    agent_run_id: Mapped[int | None] = mapped_column(ForeignKey("agent_runs.id"), nullable=True)


class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (UniqueConstraint("post_date", "slot"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    post_date: Mapped[date] = mapped_column(Date)
    slot: Mapped[str] = mapped_column(String(16))           # post_1 / post_2
    post_type: Mapped[str] = mapped_column(String(32))      # discovery / product_sales
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[dict] = mapped_column(JSON)             # full 15-field brief
    caption: Mapped[str] = mapped_column(Text)
    hashtags: Mapped[list] = mapped_column(JSON, default=list)
    product_sku: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scheduled_time: Mapped[str] = mapped_column(String(8))  # HH:MM Asia/Karachi
    platforms: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(24), default="pending_approval")
    # draft -> pending_approval -> (changes_requested -> pending_approval) -> approved -> published / failed
    blockers: Mapped[list] = mapped_column(JSON, default=list)  # e.g. missing product photos
    asset_dir: Mapped[str | None] = mapped_column(String(500), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    publications: Mapped[list["Publication"]] = relationship(back_populates="post")


class Publication(Base):
    """One row per platform publish attempt. Unique key prevents duplicate publishing."""
    __tablename__ = "publications"
    __table_args__ = (UniqueConstraint("post_id", "platform"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id"))
    platform: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))         # queued / published / failed
    platform_post_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    permalink: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    post: Mapped[Post] = relationship(back_populates="publications")


class Inquiry(Base):
    """Public comments / DMs pulled from platforms, categorised, with a drafted reply."""
    __tablename__ = "inquiries"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(200), unique=True)
    post_id: Mapped[int | None] = mapped_column(ForeignKey("posts.id"), nullable=True)
    author_handle: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(32))       # price / availability / fabric / delivery / ordering / feedback
    high_intent: Mapped[bool] = mapped_column(Boolean, default=False)
    draft_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    reply_status: Mapped[str] = mapped_column(String(16), default="draft")  # draft / approved / sent
    received_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class Order(Base):
    """Manually entered or synced orders, so the weekly report can tie content to real sales."""
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[str] = mapped_column(String(32))        # website / whatsapp / instagram / facebook
    product_sku: Mapped[str] = mapped_column(String(64))
    attributed_post_id: Mapped[int | None] = mapped_column(ForeignKey("posts.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(16))         # confirmed / delivered / returned / cancelled
    customer_ref: Mapped[str] = mapped_column(String(100))  # hashed / internal ref, no raw phone numbers
    is_repeat: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class MetricSnapshot(Base):
    __tablename__ = "metric_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    publication_id: Mapped[int] = mapped_column(ForeignKey("publications.id"))
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    views: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reach: Mapped[int | None] = mapped_column(Integer, nullable=True)
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shares: Mapped[int | None] = mapped_column(Integer, nullable=True)
    saves: Mapped[int | None] = mapped_column(Integer, nullable=True)
    avg_watch_seconds: Mapped[float | None] = mapped_column(nullable=True)
    profile_visits: Mapped[int | None] = mapped_column(Integer, nullable=True)
    link_clicks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(32))         # windsor / meta / youtube


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    actor: Mapped[str] = mapped_column(String(100))         # agent name or "owner"
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str] = mapped_column(String(200))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


engine = create_engine(DATABASE_URL, future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(engine)
