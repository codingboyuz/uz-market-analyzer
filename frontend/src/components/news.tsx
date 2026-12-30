import Link from "next/link";
import type { NewsItem } from "@/lib/api";
import { Badge } from "@/components/ui";

export const CATEGORY_UZ: Record<string, string> = {
  dividend: "Dividend",
  hisobot: "Moliyaviy hisobot",
  rahbariyat: "Rahbariyat",
  bitim: "Bitim",
  emissiya: "Qimmatli qog'oz chiqarish",
  davlat_qarori: "Davlat qarori",
  makro: "Makroiqtisodiyot",
  sud_jarima: "Sud / jarima",
  boshqa: "Boshqa",
};

export const IMPACT_CLASS: Record<string, string> = {
  ijobiy: "text-up",
  salbiy: "text-down",
  neytral: "text-muted",
};

// qatlam nomlari: qaysi usul bilan tahlil qilingani
export function layerName(l: string): string {
  if (l === "rules") return "qoidalar";
  if (l.startsWith("ml:")) return `ML ${l.slice(3)}`;
  if (l.startsWith("llm:")) return `LLM (${l.slice(4)})`;
  return l;
}

function when(iso: string): string {
  // UTC -> Toshkent (UTC+5)
  const d = new Date(iso);
  const t = new Date(d.getTime() + 5 * 3600 * 1000);
  return t.toISOString().slice(0, 16).replace("T", " ");
}

export function AutoNote() {
  return (
    <p className="text-xs text-muted">
      Avtomatik tahlil — xato bo&apos;lishi mumkin. Investitsiya maslahati emas. Asl manbani o&apos;qing.
    </p>
  );
}

export function NewsCard({ n, compact = false }: { n: NewsItem; compact?: boolean }) {
  const a = n.analysis;
  const tickers = Array.from(new Map(n.companies.map((c) => [c.ticker, c])).values());
  return (
    <article className="border-b border-border last:border-0 py-3">
      <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted mb-1">
        <span className="tabular">{when(n.published_at)}</span>
        <span>·</span>
        <span>{n.source.name}</span>
        {n.fact_number ? <Badge tone="ok">Rasmiy fakt №{n.fact_number}</Badge> : null}
        <Badge>{CATEGORY_UZ[a.category] ?? a.category}</Badge>
        {a.layers.map((l) => (
          <Badge key={l} tone={l.startsWith("llm") ? "warn" : "muted"}>{layerName(l)}</Badge>
        ))}
      </div>
      <h3 className="font-medium leading-snug">
        {n.url ? (
          <a href={n.url} target="_blank" rel="noopener noreferrer nofollow" className="hover:underline">{n.title}</a>
        ) : n.title}
      </h3>
      {!compact && a.summary_uz && <p className="text-sm mt-1">{a.summary_uz}</p>}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs mt-1.5">
        <span>
          Ta&apos;sir: <strong className={IMPACT_CLASS[a.impact]}>{a.impact}</strong>
        </span>
        <span title="1 — ahamiyatsiz, 5 — narxga kuchli ta'sir qilishi mumkin">
          Muhimlik: <strong>{a.importance}/5</strong>
        </span>
        <span title="Tahlil o'z bahosiga qanchalik ishonadi">Ishonch: {Math.round(a.confidence * 100)}%</span>
        {tickers.map((c) => (
          <Link key={c.ticker} href={`/stocks/${encodeURIComponent(c.ticker)}`}
            className="rounded bg-accent-soft px-1.5 py-0.5 text-accent font-medium"
            title={`Bog'lash usuli: ${c.method}, ishonch ${Math.round(c.confidence * 100)}%`}>
            {c.ticker}
          </Link>
        ))}
      </div>
      {!compact && a.reason_uz && <p className="text-xs text-muted mt-1">{a.reason_uz}</p>}
    </article>
  );
}
