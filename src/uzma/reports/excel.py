"""Excel hisobot: reports/market_YYYY-MM-DD.xlsx."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from uzma.config import TASHKENT

DISCLAIMER = (
    "Bu platforma faqat ma'lumot va o'rganish uchun. Investitsiya maslahati emas. Yangiliklar "
    "tahlili avtomatik (qoidalar va sun'iy intellekt) tayyorlanadi va xato bo'lishi mumkin — har "
    "doim asl manbani o'qing. Aksiyalar narxi tushishi mumkin va siz pulingizning bir qismini yoki "
    "hammasini yo'qotishingiz mumkin. Ma'lumotlar manbasi: openinfo.uz. Qaror qabul qilishdan oldin "
    "litsenziyalangan broker yoki maslahatchi bilan maslahatlashing."
)

# ustun -> (sarlavha, format, izoh)
COLUMNS: dict[str, tuple[str, str | None, str]] = {
    "rank": ("№", None, "Tartib raqami."),
    "ticker": ("Ticker", None, "Birjadagi qisqa belgi."),
    "short_name": ("Kompaniya", None, "Emitentning qisqa nomi."),
    "stock_type_uz": ("Turi", None, "Oddiy yoki imtiyozli aksiya."),
    "last_close": ("Oxirgi narx (so'm)", "#,##0.00", "Oxirgi savdo kunidagi yopilish narxi."),
    "last_trade_date": ("Oxirgi savdo", "yyyy-mm-dd",
                        "Bu qog'oz oxirgi marta savdo qilingan sana. Eski bo'lsa — narx eskirgan."),
    "chg_1d": ("O'zg. 1 kun", "0.00%", "Oldingi SAVDO kuniga nisbatan narx o'zgarishi."),
    "chg_1w": ("O'zg. 1 hafta", "0.00%", "7 kun oldingi oxirgi narxga nisbatan."),
    "chg_1m": ("O'zg. 1 oy", "0.00%", "30 kun oldingi oxirgi narxga nisbatan."),
    "chg_1y": ("O'zg. 1 yil", "0.00%", "365 kun oldingi oxirgi narxga nisbatan."),
    "avg_daily_value_30": ("O'rt. kunlik savdo (so'm)", "#,##0",
                           "Oxirgi 30 savdo sessiyasida kuniga o'rtacha qancha so'mlik savdo "
                           "bo'lgani. Qancha katta bo'lsa, aksiyani sotish/sotib olish shuncha oson "
                           "(likvidlik)."),
    "traded_share_30": ("Savdo kunlari ulushi", "0%",
                        "Oxirgi 30 sessiyaning necha foizida bu qog'oz savdo qilingan. Past bo'lsa "
                        "— aksiyani kerakli paytda sotish qiyin bo'lishi mumkin."),
    "trades_count_30": ("Savdolar soni (30)", "#,##0", "Oxirgi 30 sessiyadagi bitimlar soni."),
    "volatility_1y": ("Volatillik (yillik)", "0.0%",
                      "Narx qanchalik keskin tebranishi. Faqat savdo bo'lgan kunlar bo'yicha "
                      "hisoblangan. Yuqori = xavf yuqori."),
    "vol_note": ("Volatillik ishonchi", None,
                 "Kunlik daromadlar soni 60 dan kam bo'lsa — 'ishonchsiz'."),
    "max_drawdown_1y": ("Maks. tushish (1 yil)", "0.0%",
                        "Oxirgi bir yilda eng yuqori nuqtadan eng ko'p tushish. Masalan -40% — "
                        "bir paytda narx cho'qqidan 40% pastga tushgan."),
    "sma20": ("SMA 20", "#,##0.00", "Oxirgi 20 savdo kunidagi o'rtacha narx (ma'lumot uchun)."),
    "sma50": ("SMA 50", "#,##0.00", "Oxirgi 50 savdo kunidagi o'rtacha narx (ma'lumot uchun)."),
    "sma200": ("SMA 200", "#,##0.00", "Oxirgi 200 savdo kunidagi o'rtacha narx (ma'lumot uchun)."),
    "rsi14": ("RSI 14", "0", "0–100 oralig'idagi impuls ko'rsatkichi; 70 dan yuqori — tez "
                            "o'sgan, 30 dan past — tez tushgan. Faqat ma'lumot uchun, signal emas."),
    # --- fundamental (2-bosqich) ---
    "market_cap": ("Kapitalizatsiya (so'm)", "#,##0",
                   "Kompaniyaning bozor qiymati = jami aksiyalar soni x oddiy aksiyaning oxirgi narxi. "
                   "Oddiy va imtiyozli aksiyada bir xil (kompaniya bo'yicha)."),
    "pe": ("P/E", "0.0", "Narx / foyda: kapitalizatsiya kompaniyaning yillik sof foydasidan necha "
                         "barobar katta. Masalan 8 — foyda o'zgarmasa, 8 yilda 'o'zini qoplaydi'. "
                         "Zarar ko'rgan kompaniyada hisoblanmaydi."),
    "pb": ("P/B", "0.00", "Narx / kapital: bozor qiymati buxgalteriya kapitalidan necha barobar "
                          "katta. 1 dan past — bozor kompaniyani balansidagidan arzon baholayapti."),
    "roe": ("ROE", "0.0%", "Kapital rentabelligi: sof foyda / o'z kapitali. Kompaniya aksiyadorlar "
                           "pulining har 100 so'midan yiliga necha so'm foyda qiladi."),
    "debt_to_equity": ("Qarz / kapital", "0.00",
                       "Majburiyatlar / o'z kapitali. Yuqori — qarzga bog'liqlik yuqori. Banklarda "
                       "tabiiy ravishda yuqori (omonatlar majburiyat hisoblanadi)."),
    "earnings_growth_yoy": ("Foyda o'sishi (yillik)", "0.0%",
                            "Oxirgi yillik sof foyda o'tgan yilgiga nisbatan."),
    "earnings_basis": ("Foyda asosi", None,
                       "P/E qaysi foyda bo'yicha: TTM — oxirgi 4 chorak, yoki oxirgi yillik hisobot."),
    "dividend_yield": ("Dividend daromadliligi", "0.0%",
                       "Oxirgi 12 oyda to'lovi boshlangan dividendlar / joriy narx. O'tgan "
                       "dividendlar kelajakda ham bo'lishiga kafolat yo'q."),
    "div_vs_policy": ("Div. − MB stavkasi", "0.0%",
                      "Dividend daromadliligi minus Markaziy bank asosiy stavkasi. Manfiy — "
                      "dividend bank stavkasidan past (lekin aksiya narxi o'zgarishi ham bor)."),
    "report_period": ("Oxirgi hisobot", "yyyy-mm-dd", "Oxirgi yillik moliyaviy hisobot davri."),
    "fund_flags": ("Ma'lumot sifati", None,
                   "Eski hisobot, tekshirib bo'lmaydigan kapitalizatsiya yoki g'ayrioddiy qiymatlar "
                   "haqida ogohlantirish. Bunday qatorlarga ehtiyot bo'ling."),
    "isin": ("ISIN", None, "Qimmatli qog'ozning xalqaro identifikatori."),
}

STOCK_TYPES = {"01": "Oddiy", "02": "Imtiyozli"}
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")


def prepare(metrics: pd.DataFrame, securities: pd.DataFrame) -> pd.DataFrame:
    df = metrics.merge(securities, on="isin", how="left")
    df["stock_type_uz"] = df["stock_type"].map(STOCK_TYPES).fillna(df["stock_type"])
    df["vol_note"] = df["vol_reliable"].map({True: "ishonchli", False: "ishonchsiz"})
    return df


def _sheet(writer: pd.ExcelWriter, name: str, df: pd.DataFrame, subtitle: str) -> None:
    df = df.copy()
    df.insert(0, "rank", range(1, len(df) + 1))
    cols = [c for c in COLUMNS if c in df.columns]
    out = df[cols].rename(columns={c: COLUMNS[c][0] for c in cols})
    out.to_excel(writer, sheet_name=name, index=False, startrow=2)
    ws = writer.sheets[name]
    ws["A1"] = subtitle
    ws["A1"].font = Font(bold=True, size=12)
    for j, c in enumerate(cols, start=1):
        cell = ws.cell(row=3, column=j)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        fmt = COLUMNS[c][1]
        width = max(10, min(40, len(COLUMNS[c][0]) + 2))
        if c == "short_name":
            width = 32
        ws.column_dimensions[get_column_letter(j)].width = width
        if fmt:
            for row in ws.iter_rows(min_row=4, min_col=j, max_col=j):
                row[0].number_format = fmt
    ws.row_dimensions[3].height = 32
    ws.freeze_panes = "D4"
    last = len(out) + 5
    ws.cell(row=last, column=1, value="Manba: openinfo.uz").font = Font(italic=True)
    ws.cell(row=last + 1, column=1, value=DISCLAIMER).font = Font(italic=True, size=8)


def _notes_sheet(writer: pd.ExcelWriter, data_date: date, generated: datetime,
                 macro: str = "") -> None:
    rows = [{"Ko'rsatkich": v[0], "Bu nima degani": v[2]} for k, v in COLUMNS.items()
            if k != "rank"]
    pd.DataFrame(rows).to_excel(writer, sheet_name="Izohlar", index=False, startrow=6)
    ws = writer.sheets["Izohlar"]
    ws["A1"] = "UZ Market Analyzer — izohlar"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Ma'lumot sanasi (oxirgi savdo sessiyasi): {data_date.isoformat()}"
    ws["A3"] = f"Hisobot tayyorlangan: {generated:%Y-%m-%d %H:%M} (Toshkent vaqti)"
    ws["A4"] = "Manba: openinfo.uz (Toshkent Respublika fond birjasi savdolari)"
    ws["A5"] = DISCLAIMER + (" " + macro if macro else "")
    ws["A5"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A5:B5")
    ws.row_dimensions[5].height = 75
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 100
    for row in ws.iter_rows(min_row=8, min_col=2, max_col=2):
        row[0].alignment = Alignment(wrap_text=True, vertical="top")
    ws.cell(row=7, column=1).font = Font(bold=True)
    ws.cell(row=7, column=2).font = Font(bold=True)


def write_report(
    metrics: pd.DataFrame, securities: pd.DataFrame, top: pd.DataFrame, data_date: date,
    out_dir: Path, macro: str = "",
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"market_{data_date.isoformat()}.xlsx"
    full = prepare(metrics, securities).sort_values("avg_daily_value_30", ascending=False)
    top_df = prepare(top, securities)
    generated = datetime.now(TASHKENT)
    sub = f"Ma'lumot sanasi: {data_date.isoformat()} · Manba: openinfo.uz"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        _sheet(writer, "TOP-20 likvid", top_df, "Eng likvid 20 ta aksiya — " + sub)
        _sheet(writer, "Barcha aksiyalar", full, "Barcha aksiyalar — " + sub)
        _notes_sheet(writer, data_date, generated, macro)
    return path
