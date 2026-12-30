"""SQLAlchemy jadvallari (1-bosqich). Vaqtlar bazada UTC (tz'siz), sanalar Toshkent bo'yicha."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

PRICE = Numeric(24, 6)
QTY = Numeric(24, 4)
MONEY = Numeric(28, 4)


class Base(DeclarativeBase):
    pass


class Security(Base):
    __tablename__ = "securities"

    isin: Mapped[str] = mapped_column(String(12), primary_key=True)
    ticker: Mapped[str | None] = mapped_column(String(16), index=True)
    short_name: Mapped[str | None] = mapped_column(String(255))
    full_name: Mapped[str | None] = mapped_column(String(512))
    stock_type: Mapped[str | None] = mapped_column(String(8))  # 01 oddiy, 02 imtiyozli
    market_id: Mapped[str | None] = mapped_column(String(8))
    tin: Mapped[str | None] = mapped_column(String(16))  # STIR
    listing_status: Mapped[str | None] = mapped_column(String(32))
    first_trade_date: Mapped[date | None] = mapped_column(Date)
    last_trade_date: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    organization_id: Mapped[int | None] = mapped_column(Integer, index=True)
    # aksiyalar soni: openinfo market-screener'dagi market_cap / narx dan tiklangan (taxminiy)
    shares_outstanding: Mapped[Decimal | None] = mapped_column(Numeric(24, 0))
    shares_source: Mapped[str | None] = mapped_column(String(64))


class Trade(Base):
    __tablename__ = "trades"
    __table_args__ = (
        # bir kunda bir xil vaqt/narx/miqdorli bir nechta haqiqiy savdo bo'lishi mumkin,
        # shuning uchun dup_idx (bir xil yozuvlar ichidagi tartib raqami) qo'shilgan
        UniqueConstraint(
            "isin", "trade_datetime", "price", "quantity", "board_id", "dup_idx",
            name="uq_trades_natural",
        ),
        Index("ix_trades_market_date", "market_id", "trade_date"),
        Index("ix_trades_isin_date", "isin", "trade_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    isin: Mapped[str] = mapped_column(String(12))
    market_id: Mapped[str] = mapped_column(String(8))
    board_id: Mapped[str] = mapped_column(String(8), default="")
    trade_date: Mapped[date] = mapped_column(Date)  # Toshkent sanasi
    trade_datetime: Mapped[datetime] = mapped_column(DateTime)  # UTC
    seq: Mapped[int] = mapped_column(Integer)  # kun ichidagi xronologik tartib
    dup_idx: Mapped[int] = mapped_column(Integer, default=0)
    price: Mapped[Decimal] = mapped_column(PRICE)
    quantity: Mapped[Decimal] = mapped_column(QTY)
    value: Mapped[Decimal] = mapped_column(MONEY)


class DailyBar(Base):
    __tablename__ = "daily_bars"

    isin: Mapped[str] = mapped_column(String(12), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    open: Mapped[Decimal | None] = mapped_column(PRICE)
    high: Mapped[Decimal | None] = mapped_column(PRICE)
    low: Mapped[Decimal | None] = mapped_column(PRICE)
    close: Mapped[Decimal | None] = mapped_column(PRICE)
    volume: Mapped[Decimal] = mapped_column(QTY, default=0)
    value: Mapped[Decimal] = mapped_column(MONEY, default=0)
    trades_count: Mapped[int] = mapped_column(Integer, default=0)
    # False = bozor ochiq edi, lekin bu qog'oz savdo qilinmadi (narx to'ldirilmaydi!)
    traded: Mapped[bool] = mapped_column(Boolean, default=True)


class FxRate(Base):
    __tablename__ = "fx_rates"

    date: Mapped[date] = mapped_column(Date, primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    nominal: Mapped[int] = mapped_column(Integer, default=1)


class IngestRun(Base):
    __tablename__ = "ingest_runs"
    __table_args__ = (Index("ix_ingest_kind_date", "endpoint", "market_id", "target_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16))  # backfill | update
    endpoint: Mapped[str] = mapped_column(String(64))
    market_id: Mapped[str | None] = mapped_column(String(8))
    target_date: Mapped[date | None] = mapped_column(Date)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16), default="running")  # ok | error
    records: Mapped[int] = mapped_column(Integer, default=0)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)  # openinfo id
    inn: Mapped[str | None] = mapped_column(String(16))  # STIR
    short_name: Mapped[str | None] = mapped_column(String(255))
    full_name: Mapped[str | None] = mapped_column(String(512))
    kind: Mapped[str | None] = mapped_column(String(16))  # jsc | bank | insurance | other
    tickers: Mapped[str | None] = mapped_column(String(64))
    sector_code: Mapped[str | None] = mapped_column(String(16))  # okonx (soha kodi)
    is_listing: Mapped[bool | None] = mapped_column(Boolean)
    web_site: Mapped[str | None] = mapped_column(String(255))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class Financial(Base):
    """Yillik moliyaviy hisobot (NSBU). Barcha summalar SO'MDA (API ming so'mda beradi)."""

    __tablename__ = "financials"
    __table_args__ = (UniqueConstraint("organization_id", "period_end", "period_type",
                                       name="uq_financials_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(Integer, index=True)
    period_end: Mapped[date] = mapped_column(Date)
    period_type: Mapped[str] = mapped_column(String(16), default="annual")
    form: Mapped[str] = mapped_column(String(16))  # jsc | bank
    report_id: Mapped[int] = mapped_column(Integer)  # openinfo detail object_id
    pub_date: Mapped[datetime | None] = mapped_column(DateTime)
    revenue: Mapped[Decimal | None] = mapped_column(MONEY)
    net_profit: Mapped[Decimal | None] = mapped_column(MONEY)
    prev_net_profit: Mapped[Decimal | None] = mapped_column(MONEY)  # shu hisobotdagi o'tgan yil
    total_assets: Mapped[Decimal | None] = mapped_column(MONEY)
    equity: Mapped[Decimal | None] = mapped_column(MONEY)
    liabilities: Mapped[Decimal | None] = mapped_column(MONEY)
    charter_capital: Mapped[Decimal | None] = mapped_column(MONEY)


class Dividend(Base):
    """`disclosure/dividend-calendar/` yozuvi. Summalar 1 aksiyaga, so'mda."""

    __tablename__ = "dividends"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)  # openinfo id
    organization_id: Mapped[int] = mapped_column(Integer, index=True)
    pub_date: Mapped[datetime | None] = mapped_column(DateTime)
    decision_date: Mapped[date | None] = mapped_column(Date)
    common_amount: Mapped[Decimal | None] = mapped_column(PRICE)
    common_percent: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    common_start: Mapped[date | None] = mapped_column(Date)
    common_end: Mapped[date | None] = mapped_column(Date)
    pref_amount: Mapped[Decimal | None] = mapped_column(PRICE)
    pref_percent: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    pref_start: Mapped[date | None] = mapped_column(Date)
    pref_end: Mapped[date | None] = mapped_column(Date)
    link: Mapped[str | None] = mapped_column(String(255))


class Fact(Base):
    """Muhim faktlar (`disclosure/facts/`)."""

    __tablename__ = "facts"
    __table_args__ = (Index("ix_facts_org_date", "organization_id", "pub_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)  # feed id
    object_id: Mapped[int | None] = mapped_column(Integer)
    organization_id: Mapped[int] = mapped_column(Integer)
    fact_number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(Text)
    short_title: Mapped[str | None] = mapped_column(String(255))
    pub_date: Mapped[datetime | None] = mapped_column(DateTime)
    link: Mapped[str | None] = mapped_column(String(255))


class MarketKpi(Base):
    """openinfo `organizations/market-screener/` surati (manba ko'rsatkichlari, xom holda)."""

    __tablename__ = "market_kpis"

    isin: Mapped[str] = mapped_column(String(12), primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(Integer)
    fetched_at: Mapped[datetime] = mapped_column(DateTime)
    market_cap: Mapped[Decimal | None] = mapped_column(MONEY)  # so'm
    ttm_earnings: Mapped[Decimal | None] = mapped_column(MONEY)  # so'm (API: ming so'm, x1000)
    ttm_cutoff: Mapped[str | None] = mapped_column(String(16))
    total_equity: Mapped[Decimal | None] = mapped_column(MONEY)  # so'm (API: ming so'm, x1000)
    roe: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))  # ulush (0.25 = 25%)
    roa: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    debt_to_equity: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))


# --- 4-bosqich: ogohlantirishlar ----------------------------------------------------------
class WatchItem(Base):
    """Kuzatuv ro'yxati: chat bo'yicha qog'ozlar (yangi fakt/dividend shular uchun yuboriladi)."""

    __tablename__ = "watchlist"
    __table_args__ = (UniqueConstraint("chat_id", "isin", name="uq_watchlist_chat_isin"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    isin: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime)  # UTC


class AlertRule(Base):
    """kind: price_above | price_below | day_move | volume_spike.
    isin bo'sh bo'lsa (faqat day_move/volume_spike) — chatning butun kuzatuv ro'yxatiga."""

    __tablename__ = "alerts_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    kind: Mapped[str] = mapped_column(String(24))
    isin: Mapped[str | None] = mapped_column(String(12))
    threshold: Mapped[Decimal] = mapped_column(PRICE)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class AlertLog(Base):
    """Yuborilgan xabarlar. (chat_id, dedup_key) unique — bir voqea ikki marta yuborilmaydi."""

    __tablename__ = "alerts_log"
    __table_args__ = (UniqueConstraint("chat_id", "dedup_key", name="uq_alerts_log_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    rule_id: Mapped[int | None] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(24))
    dedup_key: Mapped[str] = mapped_column(String(128))
    text: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime)


# --- 4.5-bosqich: yangiliklar agenti --------------------------------------------------------
class NewsSource(Base):
    __tablename__ = "news_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(48), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(24))  # openinfo_facts | openinfo_news | openinfo_analytics | rss
    url: Mapped[str] = mapped_column(String(512))
    lang: Mapped[str | None] = mapped_column(String(8))
    interval_seconds: Mapped[int] = mapped_column(Integer, default=600)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_llm: Mapped[bool] = mapped_column(Boolean, default=True)  # sayt AI'ni taqiqlasa False
    etag: Mapped[str | None] = mapped_column(String(255))
    last_modified: Mapped[str | None] = mapped_column(String(64))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    consecutive_errors: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    disabled_reason: Mapped[str | None] = mapped_column(String(255))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime)


class NewsItem(Base):
    """Faqat sarlavha, qisqa parcha (≤500 belgi) va havola saqlanadi — to'liq maqola emas."""

    __tablename__ = "news_items"
    __table_args__ = (Index("ix_news_items_published", "published_at"),
                      Index("ix_news_items_status", "status"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(Integer, index=True)
    external_id: Mapped[str | None] = mapped_column(String(255))
    url: Mapped[str | None] = mapped_column(String(1024))
    title: Mapped[str] = mapped_column(Text)
    snippet: Mapped[str | None] = mapped_column(Text)
    lang: Mapped[str | None] = mapped_column(String(8))
    published_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC
    collected_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    story_id: Mapped[int | None] = mapped_column(Integer, index=True)  # takroriy hikoyaning birinchisi
    fact_number: Mapped[int | None] = mapped_column(Integer)  # openinfo muhim fakt turi
    organization_id: Mapped[int | None] = mapped_column(Integer)  # openinfo faktida aniq ma'lum
    status: Mapped[str] = mapped_column(String(16), default="new")  # new|analyzed|duplicate|error


class NewsAnalysis(Base):
    """Yakuniy (birlashtirilgan) tahlil: har maydon qaysi qatlamdan kelgani `sources_json` da."""

    __tablename__ = "news_analysis"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    news_id: Mapped[int] = mapped_column(Integer, unique=True)
    relevant: Mapped[bool] = mapped_column(Boolean)
    category: Mapped[str] = mapped_column(String(24))
    impact: Mapped[str] = mapped_column(String(16))
    importance: Mapped[int] = mapped_column(Integer)
    confidence: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    summary_uz: Mapped[str] = mapped_column(Text)
    reason_uz: Mapped[str | None] = mapped_column(Text)
    key_numbers_json: Mapped[str | None] = mapped_column(Text)
    sources_json: Mapped[str] = mapped_column(Text)
    layers: Mapped[str] = mapped_column(String(64))  # masalan "rules+ml:v2" yoki "rules+llm:claude"
    model: Mapped[str | None] = mapped_column(String(64))
    prompt_version: Mapped[str | None] = mapped_column(String(16))
    raw_json: Mapped[str | None] = mapped_column(Text)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    processing_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class NewsEntity(Base):
    __tablename__ = "news_entities"
    __table_args__ = (UniqueConstraint("news_id", "isin", name="uq_news_entities"),
                      Index("ix_news_entities_isin", "isin"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    news_id: Mapped[int] = mapped_column(Integer, index=True)
    isin: Mapped[str] = mapped_column(String(12))
    organization_id: Mapped[int | None] = mapped_column(Integer)
    confidence: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    method: Mapped[str] = mapped_column(String(24))  # openinfo | ticker | dictionary | fuzzy | embedding


class NewsLabel(Base):
    """Qo'lda belgilash (o'qitish va sifat nazorati uchun)."""

    __tablename__ = "news_labels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    news_id: Mapped[int] = mapped_column(Integer, unique=True)
    relevant: Mapped[bool | None] = mapped_column(Boolean)
    category: Mapped[str | None] = mapped_column(String(24))
    impact: Mapped[str | None] = mapped_column(String(16))
    importance: Mapped[int | None] = mapped_column(Integer)
    isins: Mapped[str | None] = mapped_column(Text)  # vergul bilan
    analysis_correct: Mapped[bool | None] = mapped_column(Boolean)  # "to'g'ri / noto'g'ri" baho
    labeled_at: Mapped[datetime] = mapped_column(DateTime)


class EntityAlias(Base):
    """Qo'lda qo'shiladigan sinonimlar: "Хамкорбанк" -> HMKB ISIN."""

    __tablename__ = "entity_aliases"
    __table_args__ = (UniqueConstraint("alias", "isin", name="uq_entity_alias"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alias: Mapped[str] = mapped_column(String(128))
    isin: Mapped[str] = mapped_column(String(12))
    note: Mapped[str | None] = mapped_column(String(255))


class AiUsage(Base):
    __tablename__ = "ai_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC
    backend: Mapped[str] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(64))
    news_id: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)
