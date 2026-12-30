// Raqamlarni treydingni bilmaydigan odam uchun oddiy so'zlarga aylantirish.
import type { Stock } from "@/lib/api";
import { pct, som } from "@/lib/format";

export type Tone = "good" | "mid" | "bad" | "none";
export type Plain = { label: string; tone: Tone; text: string };

const NONE: Plain = { label: "Noma'lum", tone: "none", text: "Hisoblash uchun ma'lumot yetarli emas." };

/** Xavf: yillik volatillik (narx tebranishi) bo'yicha. */
export function riskLevel(s: Pick<Stock, "volatility_1y"> & { vol_reliable?: boolean }): Plain {
  const v = s.volatility_1y;
  if (v == null) return NONE;
  const unsure = s.vol_reliable !== false ? "" : " (tarix kam, taxminiy)";
  const band = `bir yilda ±${pct(v, 0, false)} atrofida o'zgarishi odatiy${unsure}`;
  // O'zbekiston bozorida tebranish umuman yuqori (likvid aksiyalar medianasi ~90%), shuning uchun
  // chegaralar shu bozorga nisbatan; matnda haqiqiy ±% doim ko'rsatiladi.
  if (v < 0.5) return { label: "Past", tone: "good", text: `Bu bozordagi eng tinch aksiyalardan: narx ${band}.` };
  if (v < 0.9) return { label: "O'rtacha", tone: "mid", text: `Narx sezilarli tebranadi: ${band}.` };
  if (v < 1.3) return { label: "Yuqori", tone: "bad", text: `Narx keskin o'zgaradi: ${band}. Qisqa vaqtda katta yo'qotish bo'lishi mumkin.` };
  return { label: "Juda yuqori", tone: "bad", text: `Narx juda keskin sakraydi: ${band}. Yo'qotish ehtimoli katta.` };
}

/** Sotish osonligi: qancha kun savdo bo'ladi va kuniga qancha pul aylanadi. */
export function easeOfSale(s: Pick<Stock, "traded_share_30" | "avg_daily_value_30">): Plain {
  const share = s.traded_share_30, val = s.avg_daily_value_30;
  if (share >= 0.8 && val >= 20e6)
    return { label: "Oson", tone: "good", text: `Deyarli har kuni savdo bo'ladi, kuniga o'rtacha ${som(val)} so'mlik. Kerak bo'lsa tez sotish mumkin.` };
  if (share >= 0.5)
    return { label: "O'rtacha", tone: "mid", text: `Oxirgi 30 kunning ${pct(share, 0, false)} qismida savdo bo'lgan, kuniga o'rtacha ${som(val)} so'm. Katta summani sotish bir necha kun olishi mumkin.` };
  return { label: "Qiyin", tone: "bad", text: `Oxirgi 30 kunning faqat ${pct(share, 0, false)} qismida savdo bo'lgan. Sotmoqchi bo'lganingizda xaridor topilmasligi yoki arzonroq sotishga to'g'ri kelishi mumkin.` };
}

/** 1 yil oldin 1 mln so'm qo'yilgan bo'lsa (dividendsiz). */
export function millionYearAgo(chg_1y: number | null): string | null {
  if (chg_1y == null) return null;
  const now = 1e6 * (1 + chg_1y);
  const verb = chg_1y >= 0 ? "bo'lardi" : "qolardi";
  return `1 yil oldin 1 mln so'm qo'yganingizda, hozir taxminan ${som(now)} so'm ${verb} (dividendsiz).`;
}

/** Yil davomida eng yomon paytda 1 mln so'm qanchaga tushgani. */
export function worstDip(mdd: number | null): string | null {
  if (mdd == null) return null;
  const v = 1e6 * (1 + mdd);
  return `Oxirgi yilda eng qimmat paytda 1 mln so'mga sotib olgan odamning puli keyin ${som(v)} so'mgacha tushib ketgan.`;
}

/** Dividend daromadini bank omonati (Markaziy bank stavkasi) bilan solishtirish. */
export function dividendVsBank(dy: number | null, policy: number | null | undefined): Plain {
  if (dy == null || dy <= 0)
    return { label: "Yo'q", tone: "none", text: "Oxirgi 12 oyda dividend to'lanmagan yoki ma'lumot yo'q. Daromad faqat narx o'sishidan bo'lishi mumkin." };
  const base = `Har 1 mln so'mga yiliga taxminan ${som(1e6 * dy)} so'm dividend (${pct(dy, 1, false)}).`;
  if (policy == null) return { label: pct(dy, 1, false), tone: "mid", text: base };
  const bank = `Bank omonati taxminan ${pct(policy, 0, false)} beradi`;
  if (dy >= policy)
    return { label: pct(dy, 1, false), tone: "good", text: `${base} ${bank} — dividend undan yuqori, lekin aksiya narxi tushishi mumkin, omonat esa kafolatlangan.` };
  return { label: pct(dy, 1, false), tone: "mid", text: `${base} ${bank} — dividend undan past.` };
}

/** Narx yo'nalishi so'z bilan. */
export function trendWord(v: number | null): string {
  if (v == null) return "noma'lum";
  if (v > 0.1) return "kuchli o'sgan";
  if (v > 0.02) return "o'sgan";
  if (v >= -0.02) return "deyarli o'zgarmagan";
  if (v >= -0.1) return "tushgan";
  return "kuchli tushgan";
}

export const toneClass: Record<Tone, string> = {
  good: "bg-accent-soft text-up",
  mid: "bg-warn-bg text-warn-fg",
  bad: "bg-warn-bg text-down",
  none: "bg-border text-muted",
};
