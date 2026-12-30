"""Yangilik manbalari: ro'yxat (seed) va umumiy `RawItem` formati."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class RawItem:
    external_id: str
    title: str
    snippet: str
    url: str | None
    published_at: datetime | None  # UTC (naive)
    lang: str | None = None
    fact_number: int | None = None
    organization_id: int | None = None


# key, nom, tur, url, til, interval (s), LLM'ga ruxsat
SEED_SOURCES: list[tuple[str, str, str, str, str | None, int, bool]] = [
    ("openinfo_facts", "openinfo.uz — muhim faktlar", "openinfo_facts", "disclosure/facts/", "uz", 60, True),
    ("openinfo_news", "UZSE yangiliklari (openinfo)", "openinfo_news", "iuzse/news/", "uz", 300, True),
    ("openinfo_analytics", "UZSE tahlil/press-relizlar (openinfo)", "openinfo_analytics", "iuzse/analytics/",
     None, 300, True),
    ("kursiv", "Kursiv Uzbekistan", "rss", "https://uz.kursiv.media/feed/", "ru", 600, True),
    ("spot", "Spot.uz", "rss", "https://www.spot.uz/ru/rss/", "ru", 600, True),
    ("gazeta_ru", "Gazeta.uz (ru)", "rss", "https://www.gazeta.uz/ru/rss/", "ru", 600, True),
    ("gazeta_oz", "Gazeta.uz (o'z)", "rss", "https://www.gazeta.uz/oz/rss/", "uz", 600, True),
    # Daryo robots.txt AI botlarini taqiqlaydi — matni LLM'ga yuborilmaydi (faqat mahalliy tahlil)
    ("daryo", "Daryo.uz", "rss", "https://daryo.uz/rss/", "uz", 600, False),
    ("uzdaily_ru", "UzDaily (ru)", "rss", "https://www.uzdaily.uz/rss/", "ru", 600, True),
    ("uzdaily_en", "UzDaily (en)", "rss", "https://www.uzdaily.uz/en/rss/", "en", 600, True),
    ("cbu", "O'zbekiston Markaziy banki — press-relizlar", "rss",
     "https://cbu.uz/uz/press_center/news/rss/", "uz", 1800, True),
]
