"""Yagona chiqish formati: qoidalar, ML va LLM qatlamlari shu modelni to'ldiradi."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["dividend", "hisobot", "rahbariyat", "bitim", "emissiya", "davlat_qarori", "makro",
                   "sud_jarima", "boshqa"]
Impact = Literal["ijobiy", "salbiy", "neytral"]
CATEGORIES: tuple[str, ...] = Category.__args__  # type: ignore[attr-defined]
IMPACTS: tuple[str, ...] = Impact.__args__  # type: ignore[attr-defined]

CATEGORY_UZ = {
    "dividend": "dividend", "hisobot": "moliyaviy hisobot", "rahbariyat": "rahbariyat va boshqaruv",
    "bitim": "bitim", "emissiya": "qimmatli qog'ozlar chiqarish", "davlat_qarori": "davlat qarori",
    "makro": "makroiqtisodiyot", "sud_jarima": "sud yoki jarima", "boshqa": "boshqa",
}


class CompanyRef(BaseModel):
    isin: str
    confidence: float = Field(ge=0, le=1)
    method: str


class KeyNumber(BaseModel):
    label: str
    value: str
    unit: str = ""


class NewsResult(BaseModel):
    relevant: bool
    companies: list[CompanyRef] = []
    category: Category = "boshqa"
    impact: Impact = "neytral"
    importance: int = Field(1, ge=1, le=5)
    confidence: float = Field(0.0, ge=0, le=1)
    summary_uz: str = ""
    reason_uz: str = ""
    key_numbers: list[KeyNumber] = []
    sources: dict[str, str] = {}


class LlmOutput(BaseModel):
    """LLM qaytaradigan qism (qolgan maydonlarni oqim o'zi boshqaradi)."""

    relevant: bool
    company_isins: list[str] = []
    category: Category
    impact: Impact
    importance: int = Field(ge=1, le=5)
    confidence: float = Field(ge=0, le=1)
    summary_uz: str
    reason_uz: str
    key_numbers: list[KeyNumber] = []
