"""Data API (kalit bilan, https://reports-api-v2.openinfo.uz/v1/).

1-bosqichda ishlatilmaydi: kalit olingandan keyin endpointlar real javob asosida
qo'shiladi (taxmin qilmaslik uchun). Kalit bo'lmasa Openinfo API ishlatiladi.
"""

from __future__ import annotations

from uzma.config import Settings, get_settings


def is_enabled(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.data_api_key.strip())
