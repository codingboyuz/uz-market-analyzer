import type { StockEvent } from "@/lib/api";

export const EVENT_KIND: Record<StockEvent["kind"], { label: string; color: string }> = {
  dividend: { label: "Dividend", color: "var(--up)" },
  fact: { label: "Muhim fakt", color: "var(--warn-fg)" },
  news: { label: "Yangilik", color: "var(--accent)" },
};

const IMPACT_UZ: Record<string, string> = { ijobiy: "ijobiy", salbiy: "salbiy", neytral: "neytral" };

/** Grafik ostida: oxirgi hodisalar (yangidan eskiga), asl manba havolasi bilan. */
export function EventList({ events, limit = 8 }: { events: StockEvent[]; limit?: number }) {
  if (events.length === 0) {
    return <p className="text-xs text-muted mt-3">Bu davrda muhim fakt, dividend yoki muhim yangilik yo&apos;q.</p>;
  }
  const recent = [...events].reverse();
  const shown = recent.slice(0, limit);
  return (
    <div className="mt-3">
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted mb-2" aria-label="Belgilar">
        {Object.entries(EVENT_KIND).map(([k, v]) => (
          <span key={k} className="inline-flex items-center gap-1.5">
            <span className="inline-block size-2.5 rounded-full" style={{ background: v.color }} aria-hidden />
            {v.label}
          </span>
        ))}
      </div>
      <ul className="text-sm divide-y divide-border">
        {shown.map((e, i) => (
          <li key={`${e.date}-${i}`} className="py-1.5 flex gap-3">
            <span className="tabular text-xs text-muted w-20 shrink-0 pt-0.5">{e.date}</span>
            <span className="inline-block size-2.5 rounded-full mt-1.5 shrink-0" style={{ background: EVENT_KIND[e.kind].color }}
              aria-label={EVENT_KIND[e.kind].label} />
            <span className="min-w-0">
              {e.link ? <a href={e.link} target="_blank" rel="noopener noreferrer" className="hover:underline">{e.title}</a> : e.title}
              {e.kind === "news" && e.impact && (
                <span className="text-xs text-muted"> · ta&apos;sir: {IMPACT_UZ[e.impact] ?? e.impact}, muhimlik {e.importance}/5</span>
              )}
            </span>
          </li>
        ))}
      </ul>
      {recent.length > limit && (
        <p className="text-xs text-muted mt-1">Yana {recent.length - limit} ta hodisa grafikda ko&apos;rsatilgan.</p>
      )}
      <p className="text-xs text-muted mt-2">
        Hodisa va narx o&apos;zgarishi bir kunga to&apos;g&apos;ri kelishi sabab-oqibat degani emas.
      </p>
    </div>
  );
}
