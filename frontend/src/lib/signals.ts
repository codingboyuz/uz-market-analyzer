// "Qachon sotib olish / sotish" sahifasi uchun ochiq, oddiy qoidalar.
// Bu qoidalar maslahat emas va o'tmishda sinalmagan: har bir aksiya uchun qaysi shart bajarilgani
// ko'rsatiladi, foydalanuvchi o'zi tekshiradi. P/E va P/B ishlatilmaydi: kapitalizatsiya
// tekshirilmagan (fundamental.py ularni yashiradi).
import type { Stock } from "@/lib/api";
import { pct } from "@/lib/format";

export type Check = { key: string; ok: boolean; label: string; detail: string };
export type Group = "buy" | "wait" | "sell" | "neutral" | "skip";
export type Verdict = { group: Group; checks: Check[]; reasons: string[]; passed: number };

export const MIN_CHECKS = 5; // 6 shartdan kamida 5 tasi
const BAD_FLAGS = ["g'ayrioddiy", "hisobot yo'q", "hisobot eski"];

export const isLiquid = (s: Stock) => s.traded_share_30 >= 0.5;

export function buyChecks(s: Stock, policy: number | null | undefined): Check[] {
  const divMin = (policy ?? 0.14) / 2;
  const g = s.earnings_growth_yoy;
  return [
    { key: "growth", ok: g != null && g >= -0.1, label: "Foyda tushmayapti",
      detail: g == null ? "ma'lumot yo'q" : `o'tgan yilga nisbatan ${pct(g, 0)}` },
    { key: "roe", ok: (s.roe ?? 0) >= 0.15, label: "Kapitaldan yaxshi foyda (ROE ≥ 15%)",
      detail: s.roe == null ? "ma'lumot yo'q" : `ROE ${pct(s.roe, 0, false)}` },
    { key: "div", ok: (s.dividend_yield ?? 0) >= divMin, label: `Dividend ≥ ${pct(divMin, 0, false)} (bank stavkasining yarmi)`,
      detail: s.dividend_yield ? `yiliga ${pct(s.dividend_yield, 1, false)}` : "dividend yo'q" },
    { key: "trend", ok: s.sma200 != null && s.last_close >= s.sma200, label: "Narx uzoq muddatli o'rtachadan yuqori",
      detail: s.sma200 == null ? "tarix kam" : `200 kunlik o'rtachadan ${pct(s.last_close / s.sma200 - 1, 0)}` },
    { key: "cool", ok: (s.rsi14 ?? 50) < 70 && (s.chg_1m ?? 0) < 0.25, label: "Narx yaqinda keskin sakramagan",
      detail: `1 oyda ${pct(s.chg_1m, 0)}` },
    { key: "risk", ok: s.volatility_1y != null && s.volatility_1y < 1.3, label: "Xavf juda yuqori emas",
      detail: s.volatility_1y == null ? "ma'lumot yo'q" : `yillik tebranish ±${pct(s.volatility_1y, 0, false)}` },
  ];
}

export function sellReasons(s: Stock): string[] {
  const r: string[] = [];
  if (s.net_profit != null && s.net_profit < 0) r.push("Kompaniya oxirgi yillik hisobotda zarar ko'rgan");
  const loss = s.net_profit != null && s.net_profit < 0;
  if (!loss && s.earnings_growth_yoy != null && s.earnings_growth_yoy <= -0.3)
    r.push(`Foyda bir yilda ${pct(-s.earnings_growth_yoy, 0, false)} ga kamaygan`);
  if (s.sma200 != null && s.last_close < s.sma200 * 0.85 && (s.chg_1m ?? 0) < 0)
    r.push(`Narx uzoq muddatli o'rtachadan ${pct(1 - s.last_close / s.sma200, 0, false)} past va tushishda davom etmoqda`);
  if ((s.chg_1y ?? 0) > 1 && (s.rsi14 ?? 0) >= 70)
    r.push(`Narx bir yilda ${pct(s.chg_1y, 0)} o'sgan va hozir qizib ketgan — foydaning bir qismini olishni o'ylash mumkin`);
  return r;
}

export function evaluate(s: Stock, policy: number | null | undefined): Verdict {
  const checks = buyChecks(s, policy);
  const passed = checks.filter((c) => c.ok).length;
  if (!isLiquid(s)) return { group: "skip", checks, reasons: [], passed };
  const reasons = sellReasons(s);
  if (reasons.length) return { group: "sell", checks, reasons, passed };
  const unreliable = BAD_FLAGS.some((f) => (s.fund_flags ?? "").includes(f));
  const profitable = (s.net_profit ?? 0) > 0;
  if (unreliable || !profitable) return { group: "neutral", checks, reasons, passed };
  if (passed >= MIN_CHECKS) return { group: "buy", checks, reasons, passed };
  const cool = checks.find((c) => c.key === "cool")!.ok;
  const trend = checks.find((c) => c.key === "trend")!.ok;
  if ((s.roe ?? 0) >= 0.1 && (!cool || !trend)) {
    const why = [
      !cool && "Narx yaqinda juda tez o'sgan — odatda biroz tinchlanishini kutish xavfsizroq",
      !trend && "Narx tushish yo'lida — tushish to'xtaganini ko'rmaguncha shoshilmang",
    ].filter(Boolean) as string[];
    return { group: "wait", checks, reasons: why, passed };
  }
  return { group: "neutral", checks, reasons, passed };
}
