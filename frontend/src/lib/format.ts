const nf = (digits: number) =>
  new Intl.NumberFormat("ru-RU", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export function price(v: number | null | undefined): string {
  if (v == null) return "—";
  return nf(v < 100 ? 2 : 0).format(v);
}

export function som(v: number | null | undefined): string {
  if (v == null) return "—";
  const a = Math.abs(v);
  if (a >= 1e12) return `${nf(1).format(v / 1e12)} trln`;
  if (a >= 1e9) return `${nf(1).format(v / 1e9)} mlrd`;
  if (a >= 1e6) return `${nf(1).format(v / 1e6)} mln`;
  if (a >= 1e3) return `${nf(0).format(v / 1e3)} ming`;
  return nf(0).format(v);
}

export function pct(v: number | null | undefined, digits = 1, signed = true): string {
  if (v == null) return "—";
  const s = (v * 100).toFixed(digits);
  const zero = Number(s) === 0;
  return `${signed && v > 0 && !zero ? "+" : ""}${zero ? (0).toFixed(digits) : s}%`;
}

export function num(v: number | null | undefined, digits = 0): string {
  if (v == null) return "—";
  return nf(digits).format(v);
}

export function changeClass(v: number | null | undefined): string {
  if (v == null || Math.abs(v) < 0.0005) return "text-muted";
  return v > 0 ? "text-up" : "text-down";
}

export function stockName(s: { short_name: string | null; ticker: string | null }): string {
  return (s.short_name ?? s.ticker ?? "").replace(/[<>]/g, "").trim();
}

export function stockType(t: string | null): string {
  return t === "01" ? "Oddiy" : t === "02" ? "Imtiyozli" : (t ?? "");
}

export function ratio(v: number | null | undefined, digits = 1): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return nf(digits).format(v);
}
