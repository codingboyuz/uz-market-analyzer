"""Matnni normallashtirish: HTML tozalash, kirill→lotin, til aniqlash, moslash kaliti."""

from __future__ import annotations

import hashlib
import html
import re

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")

# O'zbek kirill -> lotin (2023 imlosi yaqinlashuvi; moslash uchun yetarli)
_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "ғ": "gʻ", "д": "d", "е": "e", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "қ": "q", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ў": "oʻ", "ф": "f", "х": "x", "ҳ": "h",
    "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "ʼ", "ь": "", "ы": "i", "э": "e", "ю": "yu",
    "я": "ya",
}
_UZ_CYR_ONLY = set("ўқғҳ")
_UZ_SUFFIX = re.compile(r"\w{2,}(ning|lari|lar|dagi|dan|ga|da|ni|si|gan|ish|moqda|adi|ydi|di)$")
_UZ_LAT_WORDS = {"sof", "foydasi", "oshdi", "savdo", "hajmi", "yangi", "emas", "qaror", "aksiya",
                 "va", "uchun", "bilan", "boʻyicha", "yil", "mlrd", "soʻm", "haqida", "qilindi",
                 "boʻldi", "etildi", "kompaniya", "aksiyalar", "oʻzbekiston", "yilda"}
_UZ_CYR_WORDS = {"ва", "учун", "билан", "бўйича", "йил", "сўм", "ҳақида", "қилинди", "бўлди"}
_APOS = re.compile(r"[ʻʼ'‘’`´]")


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>|</p>", " ", text, flags=re.I)
    return _WS.sub(" ", html.unescape(_TAG.sub(" ", text))).strip()


def snippet(text: str | None, limit: int = 500) -> str:
    t = strip_html(text)
    if len(t) <= limit:
        return t
    cut = t[: limit - 1].rsplit(" ", 1)[0]
    return cut + "…"


def translit(text: str) -> str:
    out = []
    for i, ch in enumerate(text):
        low = ch.lower()
        if low in _CYR:
            rep = _CYR[low]
            # "е" so'z boshida -> "ye"
            if low == "е" and (i == 0 or not text[i - 1].isalpha()):
                rep = "ye"
            out.append(rep.capitalize() if ch.isupper() and rep else rep)
        else:
            out.append(ch)
    return "".join(out)


def detect_lang(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "uz"
    cyr = sum("Ѐ" <= c <= "ӿ" for c in letters) / len(letters)
    low = text.lower()
    words = set(re.findall(r"[\wʻʼ'‘’]+", _APOS.sub("ʻ", low)))
    if cyr > 0.3:
        if _UZ_CYR_ONLY & set(low) or words & _UZ_CYR_WORDS:
            return "uz"
        return "ru"
    if "ʻ" in _APOS.sub("ʻ", low) and (words & _UZ_LAT_WORDS or re.search(r"[og]ʻ", _APOS.sub("ʻ", low))):
        return "uz"
    if words & _UZ_LAT_WORDS:
        return "uz"
    if sum(bool(_UZ_SUFFIX.match(w)) for w in words) >= max(2, len(words) // 4):
        return "uz"
    return "en"


def match_key(text: str) -> str:
    """Moslash uchun: lotinga o'girilgan, kichik harf, apostroflarsiz, x/h birxillashtirilgan."""
    t = translit(text).lower()
    t = _APOS.sub("", t)
    t = t.replace("x", "h").replace("ё", "yo")
    t = re.sub(r"[^\w\s%.,-]", " ", t)
    return _WS.sub(" ", t).strip()


def content_hash(title: str, url: str | None) -> str:
    base = (url or "").strip().lower() or match_key(title)
    return hashlib.sha256(base.encode("utf-8")).hexdigest()
