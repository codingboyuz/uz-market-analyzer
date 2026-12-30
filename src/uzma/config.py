"""Sozlamalar: `.env` fayli va muhit o'zgaruvchilaridan (UZMA_ prefiksi)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from uzma import __version__

TASHKENT = ZoneInfo("Asia/Tashkent")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="UZMA_", env_file=".env", env_file_encoding="utf-8", extra="ignore",
        env_ignore_empty=True,
    )

    database_url: str = "sqlite:///data/uzma.db"

    openinfo_base_url: str = "https://new-api.openinfo.uz/api/v2"
    contact: str = ""
    max_requests_per_minute: int = Field(default=60, ge=1, le=120)
    http_timeout: float = 60.0
    max_retries: int = 5

    data_api_base_url: str = "https://reports-api-v2.openinfo.uz/v1/"
    data_api_key: str = ""

    backfill_window_start_hour: int = 20
    backfill_window_end_hour: int = 8
    update_lookback_days: int = 3
    reports_dir: Path = Path("reports")

    # Makro (qo'lda yangilanadi; avtomatik manba yo'q). Ulush: 0.14 = 14%.
    # 2026-12-15 holatiga: asosiy stavka 14% (2025-yil martidan), noyabr inflyatsiyasi 7%.
    cbu_policy_rate: float | None = 0.14
    cbu_policy_rate_date: str = "2026-11-04"
    inflation_rate: float | None = 0.07
    bank_deposit_rate: float | None = None  # o'rtacha so'mdagi omonat foizi (ixtiyoriy)
    fundamentals_years: int = 3

    # Telegram (4-bosqich). Token @BotFather dan; faqat .env da saqlanadi.
    telegram_bot_token: str = ""
    telegram_allowed_chat_ids: str = ""  # vergul bilan: "12345,-100987"
    telegram_admin_chat_id: str = ""  # tizim xatolari haqida xabar (bo'sh = allowed'dagi birinchisi)
    telegram_api_url: str = "https://api.telegram.org"
    # Rejalashtiruvchi (Toshkent vaqti)
    trading_start_hour: int = 10
    trading_end_hour: int = 17
    intraday_interval_minutes: int = Field(15, ge=5, le=120)
    daily_summary_time: str = "17:15"
    stale_data_hours: int = 24

    # Tarix (avtomatik tungi backfill) va ML tajriba (5-bosqich)
    history_start: str = "2023-01-01"  # worker shu sanagacha bo'lgan tarixni kechalari to'ldiradi
    backfill_days_per_run: int = Field(8, ge=1, le=60)  # bitta tungi ishda ko'pi bilan N kun
    ml_dir: Path = Path("data/ml")
    ml_horizons: str = "5,20"  # savdo sessiyalari
    ml_commission_pct: float = 0.003  # bir tomonga (broker + birja), 0.003 = 0.3%
    ml_entry_lag: int = 1  # signal t kuni yopilishda -> kirish t+1 yopilish narxida
    ml_min_traded_share: float = 0.6  # oxirgi 250 sessiyada savdo bo'lgan kunlar ulushi
    ml_min_train_sessions: int = 120

    # Yangiliklar agenti (4.5-bosqich)
    news_enabled: bool = True
    news_embedder: str = "hashing"  # hashing (default, yuklab olish yo'q) | e5 (ixtiyoriy)
    news_e5_model: str = "intfloat/multilingual-e5-small"
    news_models_dir: Path = Path("data/models")
    news_min_user_labels: int = 200  # birinchi ML model uchun minimal qo'lda belgilar
    news_dedup_similarity: float = 0.9
    news_dedup_hours: int = 48
    news_min_host_interval_seconds: int = 300  # bitta saytga ≤ 1 so'rov / 5 daq
    news_alert_importance: int = 4
    # LLM (ixtiyoriy, default o'chiq): none | ollama | claude
    llm_backend: str = "none"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout: int = 90
    ollama_max_per_hour: int = 30
    anthropic_api_key: str = ""
    claude_model: str = "claude-haiku-5-5"
    # narxlar USD / 1M token (rasmiy narxlar sahifasidan qo'lda yangilang)
    claude_input_price_per_mtok: float = 0.10
    claude_output_price_per_mtok: float = 0.50
    ai_daily_budget_usd: float = 0.5
    ai_monthly_budget_usd: float = 5.0

    log_level: str = "INFO"
    log_json: bool = False

    @property
    def allowed_chat_ids(self) -> set[int]:
        out = set()
        for part in self.telegram_allowed_chat_ids.replace(";", ",").split(","):
            part = part.strip()
            if part.lstrip("-").isdigit():
                out.add(int(part))
        return out

    @property
    def admin_chat_id(self) -> int | None:
        v = self.telegram_admin_chat_id.strip()
        if v.lstrip("-").isdigit():
            return int(v)
        ids = sorted(self.allowed_chat_ids)
        return ids[0] if ids else None

    @property
    def user_agent(self) -> str:
        contact = self.contact.strip() or "no-contact"
        return f"uz-market-analyzer/{__version__} (+{contact})"


@lru_cache
def get_settings() -> Settings:
    return Settings()
