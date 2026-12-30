type Cell = string | number | boolean | null | undefined;

// Ajratkich ";" va kasr belgisi "," — o'zbek/rus sozlamali Excel faylni to'g'ri ochadi
function cell(v: Cell): string {
  if (v == null) return "";
  if (typeof v === "number") return Number.isFinite(v) ? String(v).replace(".", ",") : "";
  let s = String(v);
  if (/^\s*[=+\-@]/.test(s)) s = `'${s}`; // Excel matnni formula deb bajarmasin
  return /[";\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function toCsv(header: string[], rows: Cell[][]): string {
  return [header, ...rows].map((r) => r.map(cell).join(";")).join("\r\n");
}

export function downloadCsv(name: string, csv: string) {
  // BOM: Excel UTF-8 ni tanishi uchun
  const url = URL.createObjectURL(new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000); // brauzer faylni o'qib ulgursin
}
