"""Qoidalar qatlami (har doim ishlaydi, AI'siz).

1. openinfo rasmiy fakt turlari (46 ta) -> kategoriya/ta'sir/muhimlik — aniq jadval.
2. Kalit so'zlar lug'ati (uz-lotin, uz-kirill, ru, en). Matn avval `match_key` bilan lotinga
   o'giriladi, shuning uchun kirill so'zlar ham lotin ko'rinishida yoziladi (masalan "дивиденд" ->
   "dividend", "штраф" -> "shtraf").
3. Bozorga aloqasiz mavzular (sport, ob-havo, madaniyat) -> relevant=False.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from uzma.news.schema import KeyNumber
from uzma.news.text import match_key

# fakt turi -> (kategoriya, ta'sir, muhimlik)
FACT_RULES: dict[int, tuple[str, str, int]] = {
    1: ("boshqa", "neytral", 2), 2: ("boshqa", "neytral", 1), 3: ("boshqa", "neytral", 3),
    4: ("boshqa", "salbiy", 4), 5: ("boshqa", "salbiy", 5), 6: ("rahbariyat", "neytral", 3),
    7: ("emissiya", "neytral", 3), 8: ("rahbariyat", "neytral", 2), 9: ("boshqa", "neytral", 1),
    10: ("boshqa", "neytral", 1), 11: ("bitim", "neytral", 2), 12: ("bitim", "neytral", 2),
    13: ("sud_jarima", "salbiy", 4), 14: ("sud_jarima", "salbiy", 4), 15: ("bitim", "neytral", 3),
    16: ("bitim", "neytral", 3), 17: ("bitim", "ijobiy", 3), 18: ("bitim", "salbiy", 3),
    19: ("bitim", "neytral", 3), 20: ("bitim", "neytral", 3), 21: ("bitim", "neytral", 2),
    22: ("boshqa", "ijobiy", 2), 23: ("davlat_qarori", "salbiy", 4), 24: ("davlat_qarori", "salbiy", 4),
    25: ("emissiya", "neytral", 3), 26: ("emissiya", "salbiy", 3), 27: ("emissiya", "neytral", 2),
    28: ("emissiya", "salbiy", 3), 29: ("emissiya", "salbiy", 3), 30: ("bitim", "neytral", 2),
    31: ("emissiya", "neytral", 2), 32: ("dividend", "ijobiy", 4), 33: ("sud_jarima", "salbiy", 5),
    34: ("rahbariyat", "neytral", 2), 35: ("rahbariyat", "neytral", 2), 36: ("boshqa", "neytral", 1),
    37: ("emissiya", "neytral", 3), 38: ("emissiya", "ijobiy", 3), 39: ("emissiya", "salbiy", 4),
    40: ("emissiya", "neytral", 2), 41: ("dividend", "neytral", 4), 42: ("dividend", "neytral", 2),
    43: ("bitim", "neytral", 4), 44: ("bitim", "neytral", 3), 45: ("bitim", "neytral", 4),
    46: ("davlat_qarori", "neytral", 1),
}
FACT_REASON = {
    4: "faoliyat to'xtatilishi", 5: "faoliyat tugatilishi", 13: "aktivlar xatlanishi",
    14: "katta sud da'vosi", 32: "dividend hisoblanishi", 33: "bankrotlik jarayoni",
    39: "birjadan chiqarilish", 41: "dividend bo'yicha tavsiya", 43: "yirik ulush (≥35%)",
    45: "minoritar aksiyalarni sotib olish taklifi",
}

# kalit so'zlar (match_key ko'rinishida: lotin, kichik harf, apostrofsiz, x->h)
KEYWORDS: dict[str, list[str]] = {
    "dividend": ["dividend", "dividiend", "divident"],
    "hisobot": ["moliyaviy hisobot", "sof foyda", "foyda ", "foydasi", "foydani", "foydaning", "daromad",
                "tushum", "chorak", "otchet",
                "pribil", "viruchk", "dohod", "ubitok", "msfo", "ifrs", "audit", "net profit",
                "revenue", "earnings", "financial results", "finansovye rezultaty"],
    "rahbariyat": ["rais", "direktor", "boshqaruv", "kuzatuv kengashi", "aktsionerlar yigilishi",
                   "aksiyadorlar yigilishi", "sobranie aktsionerov", "naznachen", "predsedatel",
                   "pravlenie", "nablyudateln", "ceo", "chairman", "board"],
    "bitim": ["bitim", "shartnoma", "sotib oldi", "sotib olish", "sdelk", "kontrakt", "priobret",
              "sliyani", "acquisition", "merger", "deal", "agreement", "kredit liniya"],
    "emissiya": ["emissiya", "aksiyalar chiqarish", "obligatsiya", "obligatsi", "ipo", "spo",
                 "razmeshen", "listing", "delisting", "bonds", "share issue", "auktsion",
                 "public offering", "birjada joylashtir"],
    "davlat_qarori": ["prezident qarori", "farmon", "vazirlar mahkamasi", "qonun", "postanovlen",
                      "ukaz", "zakon", "privatizats", "xususiylashtir", "hususiylashtir", "decree",
                      "privatization", "litsenzi", "davlat aktivlari", "agentlig"],
    "makro": ["asosiy stavka", "markaziy bank", "inflyatsiya", "inflyats", "valyuta kursi", "kurs valyut",
              "kurs dollar", "dollar kurs", "kurs evro",
              "valyut",
              "tsentraln", "tsb", "klyuchevaya stavka", "osnovnaya stavka", "vvp", "yaim",
              "inflation", "policy rate", "central bank", "gdp", "eksport", "import", "byudjet"],
    "sud_jarima": ["sud", "jarima", "shtraf", "oshtraf", "bankrot", "isk ", "iska", "sudebn", "lawsuit",
                   "fine", "bankruptcy", "tergov", "rassledovan", "antimonopol", "raqobat qomitasi"],
}
POSITIVE = ["osdi", "oshdi", "oshirdi", "rekord", "foyda ", "foydasi", "kopaydi", "rost", "viros", "uvelich",
            "pribil", "growth", "increase", "record", "rose", "profit", "ijobiy", "yuqoriladi",
            "dividend tolash", "vyplat"]
NEGATIVE = ["zarar", "kamaydi", "pasaydi", "tushdi", "ubitok", "snij", "padeni", "upal", "sokrash",
            "jarima", "shtraf", "oshtraf", "bankrot", "loss", "decline", "fell", "drop", "fine", "default",
            "defolt", "tohtatildi", "priostanov", "otziv litsenzii", "salbiy"]
MARKET = ["aksiya", "aktsi", "birja", "fond bozori", "fondov", "kapital bozori", "rinok kapitala",
          "investitsi", "investor", "bank", "aj", "ao", "atb", "akb",
          "obligatsi", "dividend", "share", "stock", "exchange", "uzse", "rfb", "toshkent rfb",
          "kotirovk", "kapitalizatsi", "moliya", "finans", "soliq", "nalog"]
IRRELEVANT = ["futbol", "sport", "olimpiad", "chempionat", "match", "ob-havo", "pogoda", "havo harorati",
              "kontsert", "konsert", "kino", "film", "qoshiq", "pesnya", "youtube", "serial", "teatr",
              "moda", "retsept", "boks", "tennis", "shou", "aktrisa", "aktyor", "bloger", "tiktok",
              "jinoyat", "yol-transport", "dtp", "zilzila", "formula-1", "formuli-1"]
CATEGORY_IMPORTANCE = {"dividend": 3, "emissiya": 3, "sud_jarima": 3, "davlat_qarori": 3, "hisobot": 3,
                       "bitim": 2, "rahbariyat": 2, "makro": 2, "boshqa": 1}

_NUM = re.compile(
    r"(?P<val>\d[\d\s.,]*\d|\d)\s*(?P<unit>%|foiz|protsent|mlrd|milliard|mln|million|trln|trillion|"
    r"млрд|млн|трлн|сум|so['ʻ’]?m|sum|долл|\$|usd|dollar)", re.I)


@dataclass
class RuleResult:
    relevant: bool
    category: str
    impact: str
    importance: int
    confidence: float
    reason: str
    flags: list[str] = field(default_factory=list)  # ML uchun qo'shimcha belgilar
    exact: bool = False  # rasmiy fakt turi bo'yicha (ML/LLM ustidan ustun)


_RX_CACHE: dict[str, re.Pattern] = {}


def _rx(word: str) -> re.Pattern:
    """So'z boshidan moslash (o'zak sifatida): "sport" "transport" ichida topilmaydi."""
    if word not in _RX_CACHE:
        w = word.strip()
        end = r"(?![a-z0-9])" if word.endswith(" ") or len(w) <= 3 else ""
        _RX_CACHE[word] = re.compile(r"(?<![a-z0-9])" + re.escape(w) + end)
    return _RX_CACHE[word]


def _hits(text: str, words: list[str]) -> list[str]:
    return [w.strip() for w in words if _rx(w).search(text)]


def key_numbers(text: str, limit: int = 5) -> list[KeyNumber]:
    out = []
    for m in _NUM.finditer(text):
        unit = m.group("unit").lower()
        unit = {"foiz": "%", "protsent": "%", "milliard": "mlrd", "млрд": "mlrd", "million": "mln",
                "млн": "mln", "trillion": "trln", "трлн": "trln", "сум": "so'm", "sum": "so'm",
                "долл": "$", "usd": "$", "dollar": "$"}.get(unit, unit)
        if unit.startswith("so"):
            unit = "so'm"
        out.append(KeyNumber(label="raqam", value=m.group("val").strip(), unit=unit))
        if len(out) >= limit:
            break
    return out


def apply_rules(title: str, text: str, fact_number: int | None = None,
                has_company: bool = False) -> RuleResult:
    if fact_number and fact_number in FACT_RULES:
        cat, imp, importance = FACT_RULES[fact_number]
        why = FACT_REASON.get(fact_number, f"openinfo rasmiy fakti (tur {fact_number})")
        return RuleResult(True, cat, imp, importance, 0.95, f"Rasmiy muhim fakt: {why}.",
                          [f"fact:{fact_number}"], exact=True)
    t = f" {match_key(title)} {match_key(text)} "
    scores = {cat: len(_hits(t, words)) for cat, words in KEYWORDS.items()}
    # sarlavhadagi so'zlar ikki barobar og'ir
    th = f" {match_key(title)} "
    for cat, words in KEYWORDS.items():
        scores[cat] += len(_hits(th, words))
    best = max(scores, key=lambda c: scores[c])
    market = _hits(t, MARKET)
    irrelevant = _hits(th, IRRELEVANT)
    relevant = bool(has_company or scores[best] > 0 or market) and not (irrelevant and not has_company)
    pos, neg = len(_hits(t, POSITIVE)), len(_hits(t, NEGATIVE))
    impact = "ijobiy" if pos > neg else "salbiy" if neg > pos else "neytral"
    category = best if scores[best] > 0 else "boshqa"
    importance = CATEGORY_IMPORTANCE[category] if relevant else 1
    if has_company and relevant:
        importance += 1
    elif relevant and category not in ("makro", "boshqa"):
        importance -= 1  # aniq kompaniyasiz umumiy yangilik — ehtiyotkorlik bilan past baho
    importance = max(1, min(5, importance))
    total = sum(scores.values())
    confidence = 0.3 if category == "boshqa" else min(0.85, 0.45 + 0.1 * scores[best]
                                                     - 0.05 * (total - scores[best]))
    if not relevant:
        confidence = 0.7 if irrelevant else 0.5
    flags = [f"kw:{c}" for c, n in scores.items() if n] + (["market"] if market else []) + \
            (["irrelevant"] if irrelevant else []) + (["pos"] if pos else []) + (["neg"] if neg else [])
    reason_bits = []
    if category != "boshqa":
        reason_bits.append(f"kalit so'zlar: {', '.join(_hits(t, KEYWORDS[category])[:3])}")
    if impact != "neytral":
        reason_bits.append("ijobiy so'zlar" if impact == "ijobiy" else "salbiy so'zlar")
    if irrelevant:
        reason_bits.append(f"bozorga aloqasiz mavzu ({irrelevant[0]})")
    reason = "Qoidalar: " + ("; ".join(reason_bits) if reason_bits else "aniq belgi topilmadi") + "."
    return RuleResult(relevant, category, impact, importance, round(max(0.1, confidence), 3), reason,
                      flags)
