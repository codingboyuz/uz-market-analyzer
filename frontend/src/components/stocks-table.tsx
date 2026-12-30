"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import type { Stock } from "@/lib/api";
import { downloadCsv, toCsv } from "@/lib/csv";
import { changeClass, pct, price, ratio, som, stockName, stockType } from "@/lib/format";
import { easeOfSale, riskLevel, type Tone } from "@/lib/plain";

type Col = {
  key: keyof Stock;
  label: string;
  title: string;
  fmt: (s: Stock) => string;
  cls?: (s: Stock) => string;
};

const toneText: Record<Tone, string> = { good: "text-up", mid: "text-warn-fg", bad: "text-down", none: "text-muted" };

const SIMPLE_COLS: Col[] = [
  { key: "last_close", label: "Narx, so'm", title: "Bitta aksiyaning oxirgi narxi", fmt: (s) => price(s.last_close) },
  { key: "chg_1y", label: "1 yilda", title: "Narx bir yilda qanchaga o'zgargan", fmt: (s) => pct(s.chg_1y, 0), cls: (s) => changeClass(s.chg_1y) },
  { key: "volatility_1y", label: "Xavf", title: "Narx qanchalik keskin tebranadi: Past / O'rtacha / Yuqori", fmt: (s) => riskLevel(s).label, cls: (s) => toneText[riskLevel(s).tone] },
  { key: "traded_share_30", label: "Sotish", title: "Kerak bo'lsa tez sotish mumkinmi: Oson / O'rtacha / Qiyin", fmt: (s) => easeOfSale(s).label, cls: (s) => toneText[easeOfSale(s).tone] },
  { key: "dividend_yield", label: "Dividend", title: "Kompaniya yiliga narxning necha foizini aksiyadorlarga to'laydi", fmt: (s) => (s.dividend_yield ? pct(s.dividend_yield, 1, false) : "Yo'q") },
];

const MARKET_COLS: Col[] = [
  { key: "last_close", label: "Narx", title: "Oxirgi savdo narxi, so'm", fmt: (s) => price(s.last_close) },
  { key: "chg_1d", label: "1 kun", title: "Oldingi savdo kuniga nisbatan", fmt: (s) => pct(s.chg_1d), cls: (s) => changeClass(s.chg_1d) },
  { key: "chg_1m", label: "1 oy", title: "30 kun oldingi narxga nisbatan", fmt: (s) => pct(s.chg_1m), cls: (s) => changeClass(s.chg_1m) },
  { key: "chg_1y", label: "1 yil", title: "365 kun oldingi narxga nisbatan", fmt: (s) => pct(s.chg_1y), cls: (s) => changeClass(s.chg_1y) },
  { key: "avg_daily_value_30", label: "Kunlik savdo", title: "30 kunlik o'rtacha kunlik savdo hajmi, so'm", fmt: (s) => som(s.avg_daily_value_30) },
  { key: "traded_share_30", label: "Savdo kunlari", title: "Oxirgi 30 sessiyaning necha foizida savdo bo'lgan", fmt: (s) => pct(s.traded_share_30, 0, false) },
  { key: "volatility_1y", label: "Volatillik", title: "Yillik tebranish (yuqori = xavfliroq)", fmt: (s) => pct(s.volatility_1y, 0, false) },
  { key: "max_drawdown_1y", label: "Maks. tushish", title: "1 yilda cho'qqidan eng katta tushish", fmt: (s) => pct(s.max_drawdown_1y, 0) },
];

const FUND_COLS: Col[] = [
  { key: "last_close", label: "Narx", title: "Oxirgi savdo narxi, so'm", fmt: (s) => price(s.last_close) },
  { key: "market_cap", label: "Kapitalizatsiya", title: "Kompaniyaning bozor qiymati: jami aksiyalar × oddiy aksiya narxi", fmt: (s) => som(s.market_cap) },
  { key: "pe", label: "P/E", title: "Narx / foyda: bozor qiymati yillik sof foydadan necha barobar katta. Zarar bo'lsa hisoblanmaydi", fmt: (s) => ratio(s.pe) },
  { key: "pb", label: "P/B", title: "Narx / kapital: 1 dan past — bozor kompaniyani balansidagidan arzon baholayapti", fmt: (s) => ratio(s.pb, 2) },
  { key: "roe", label: "ROE", title: "Sof foyda / o'z kapitali: aksiyadorlar pulining rentabelligi", fmt: (s) => pct(s.roe, 1, false) },
  { key: "dividend_yield", label: "Dividend", title: "Oxirgi 12 oyda to'lovi boshlangan dividendlar / joriy narx", fmt: (s) => pct(s.dividend_yield, 1, false) },
  { key: "div_vs_policy", label: "Div. − MB", title: "Dividend daromadliligi minus Markaziy bank asosiy stavkasi", fmt: (s) => pct(s.div_vs_policy, 1), cls: (s) => changeClass(s.div_vs_policy) },
  { key: "earnings_growth_yoy", label: "Foyda o'sishi", title: "Oxirgi yillik sof foyda o'tgan yilgiga nisbatan", fmt: (s) => pct(s.earnings_growth_yoy, 0), cls: (s) => changeClass(s.earnings_growth_yoy) },
  { key: "avg_daily_value_30", label: "Kunlik savdo", title: "30 kunlik o'rtacha kunlik savdo hajmi, so'm", fmt: (s) => som(s.avg_daily_value_30) },
];

// CSV'da xom qiymat chiqadi, shuning uchun "Xavf" emas, "Volatillik" kabi aniq nom kerak (foizlar ulushda: 0,1 = 10%)
const CSV_LABEL: Partial<Record<keyof Stock, string>> = Object.fromEntries(
  [...SIMPLE_COLS, ...FUND_COLS, ...MARKET_COLS].map((c) => [c.key, c.label]));

type Filters = { minDiv: string; maxPe: string; minRoe: string; minLiq: string; hideFlagged: boolean };
const EMPTY: Filters = { minDiv: "", maxPe: "", minRoe: "", minLiq: "", hideFlagged: false };

function passes(s: Stock, f: Filters): boolean {
  const n = (v: string) => (v.trim() === "" ? null : Number(v.replace(",", ".")));
  const minDiv = n(f.minDiv), maxPe = n(f.maxPe), minRoe = n(f.minRoe), minLiq = n(f.minLiq);
  // ma'lumot yo'q bo'lsa — shart bajarilmagan deb hisoblanadi
  if (minDiv != null && !(s.dividend_yield != null && s.dividend_yield * 100 >= minDiv)) return false;
  if (maxPe != null && !(s.pe != null && s.pe <= maxPe)) return false;
  if (minRoe != null && !(s.roe != null && s.roe * 100 >= minRoe)) return false;
  if (minLiq != null && !(s.avg_daily_value_30 >= minLiq * 1e6)) return false;
  if (f.hideFlagged && s.fund_flags) return false;
  return true;
}

function NumInput({ label, value, onChange, hint }: { label: string; value: string; onChange: (v: string) => void; hint: string }) {
  return (
    <label className="flex items-center gap-1.5 text-xs text-muted" title={hint}>
      {label}
      <input value={value} onChange={(e) => onChange(e.target.value)} inputMode="decimal"
        className="w-16 rounded-md border border-border bg-bg px-2 py-1 text-sm text-fg outline-none focus:border-accent" />
    </label>
  );
}

type View = "simple" | "market" | "fund";
const VIEW_LABEL: Record<View, string> = { simple: "Oddiy", market: "Narx va xavf (batafsil)", fund: "Kompaniya moliyasi" };

export function StocksTable({ stocks, initialView = "simple" }: { stocks: Stock[]; initialView?: View }) {
  const [q, setQ] = useState("");
  const [view, setView] = useState<View>(initialView);
  const [sort, setSort] = useState<{ key: keyof Stock; dir: 1 | -1 }>({ key: "avg_daily_value_30", dir: -1 });
  const [liquidOnly, setLiquidOnly] = useState(true);
  const [f, setF] = useState<Filters>(EMPTY);
  const cols = view === "simple" ? SIMPLE_COLS : view === "market" ? MARKET_COLS : FUND_COLS;

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return stocks
      .filter((s) => !liquidOnly || s.traded_share_30 >= 0.5)
      .filter((s) => view !== "fund" || passes(s, f))
      .filter((s) => !needle || `${s.ticker} ${s.short_name} ${s.isin}`.toLowerCase().includes(needle))
      .sort((a, b) => {
        const x = a[sort.key] as number | null, y = b[sort.key] as number | null;
        if (x == null) return 1;
        if (y == null) return -1;
        return (x - y) * sort.dir;
      });
  }, [stocks, q, sort, liquidOnly, view, f]);

  // Ekrandagi ustunlar va qatorlar, lekin yaxlitlanmagan qiymatlar bilan
  const exportCsv = () => downloadCsv(`aksiyalar_${view}.csv`, toCsv(
    ["Ticker", "Nomi", "Turi", "ISIN", ...cols.map((c) => CSV_LABEL[c.key] ?? c.label)],
    rows.map((s) => [s.ticker, stockName(s), stockType(s.stock_type), s.isin,
      ...cols.map((c) => s[c.key] as string | number | null)]),
  ));

  return (
    <div className="card">
      <div className="flex flex-wrap items-center gap-3 p-4 border-b border-border">
        <div className="flex rounded-md border border-border overflow-hidden text-sm">
          {(["simple", "market", "fund"] as const).map((v) => (
            <button key={v} onClick={() => setView(v)}
              className={`px-3 py-1.5 ${view === v ? "bg-accent text-white" : "hover:bg-accent-soft"}`}>
              {VIEW_LABEL[v]}
            </button>
          ))}
        </div>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Qidirish: ticker yoki nom" aria-label="Aksiya qidirish"
          className="flex-1 min-w-[180px] rounded-md border border-border bg-bg px-3 py-1.5 text-sm outline-none focus:border-accent" />
        <label className="flex items-center gap-2 text-sm text-muted">
          <input type="checkbox" checked={liquidOnly} onChange={(e) => setLiquidOnly(e.target.checked)} />
          Faqat oson sotiladiganlar
        </label>
        <span role="status" className="text-xs text-muted">{rows.length} ta</span>
        <button onClick={exportCsv} disabled={rows.length === 0} title="Ko'rinib turgan qatorlarni Excel uchun yuklab olish"
          className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-accent-soft disabled:opacity-50">
          CSV yuklab olish
        </button>
      </div>
      {view === "fund" && (
        <div className="flex flex-wrap items-center gap-4 px-4 py-3 border-b border-border bg-accent-soft/40">
          <span className="text-xs font-medium">Filtr:</span>
          <NumInput label="Dividend ≥ %" value={f.minDiv} onChange={(v) => setF({ ...f, minDiv: v })} hint="Masalan 10 — dividend daromadliligi kamida 10%" />
          <NumInput label="P/E ≤" value={f.maxPe} onChange={(v) => setF({ ...f, maxPe: v })} hint="Masalan 10" />
          <NumInput label="ROE ≥ %" value={f.minRoe} onChange={(v) => setF({ ...f, minRoe: v })} hint="Masalan 15" />
          <NumInput label="Kunlik savdo ≥ mln" value={f.minLiq} onChange={(v) => setF({ ...f, minLiq: v })} hint="Masalan 10 — kuniga kamida 10 mln so'mlik savdo" />
          <label className="flex items-center gap-1.5 text-xs text-muted" title="Eski hisobot yoki g'ayrioddiy qiymatli qatorlarni yashirish">
            <input type="checkbox" checked={f.hideFlagged} onChange={(e) => setF({ ...f, hideFlagged: e.target.checked })} />
            Shubhali ma&apos;lumotlarni yashirish
          </label>
          <button onClick={() => setF(EMPTY)} className="text-xs text-accent hover:underline">Tozalash</button>
          <span className="text-[11px] text-muted w-full">
            Bu saralash, tavsiya emas. Ma&apos;lumot yo&apos;q qatorlar filtrdan o&apos;tmaydi. P/E, P/B va ROE kompaniya
            bo&apos;yicha — oddiy va imtiyozli aksiyada bir xil.
          </span>
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-xs text-muted">
            <tr className="border-b border-border">
              <th className="px-4 py-2 text-left">Aksiya</th>
              {cols.map((c) => (
                <th key={c.key} title={c.title} scope="col"
                  aria-sort={sort.key === c.key ? (sort.dir === -1 ? "descending" : "ascending") : "none"}
                  className="px-2 py-2 text-right whitespace-nowrap">
                  <button className="hover:text-fg"
                    onClick={() => setSort((s) => ({ key: c.key, dir: s.key === c.key ? (-s.dir as 1 | -1) : -1 }))}>
                    {c.label}{sort.key === c.key ? (sort.dir === -1 ? " ↓" : " ↑") : ""}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan={cols.length + 1} className="px-4 py-8 text-center text-muted">
                  Hech narsa topilmadi. Qidiruv so&apos;zini yoki filtrlarni o&apos;zgartirib ko&apos;ring.
                </td>
              </tr>
            )}
            {rows.map((s) => (
              <tr key={s.isin} className="border-b border-border last:border-0 hover:bg-accent-soft">
                <td className="px-4 py-2">
                  <Link href={`/stocks/${s.ticker ?? s.isin}`} className="hover:text-accent">
                    <div className="font-medium">
                      {s.ticker}
                      {view === "fund" && s.fund_flags && (
                        <span title={s.fund_flags} className="ml-1.5 text-warn-fg cursor-help">⚠</span>
                      )}
                    </div>
                    <div className="text-xs text-muted truncate max-w-[220px]">
                      {stockName(s)} · {stockType(s.stock_type)}
                    </div>
                  </Link>
                </td>
                {cols.map((c) => (
                  <td key={c.key} className={`px-2 py-2 text-right tabular whitespace-nowrap ${c.cls?.(s) ?? ""}`}>
                    {c.fmt(s)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
