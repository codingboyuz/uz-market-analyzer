import type { Meta, Stock } from "@/lib/api";
import { pct } from "@/lib/format";
import { dividendVsBank, easeOfSale, millionYearAgo, riskLevel, toneClass, trendWord, worstDip, type Plain } from "@/lib/plain";

function Tile({ title, p, question }: { title: string; p: Plain; question: string }) {
  return (
    <div className="card p-4">
      <div className="text-xs text-muted">{question}</div>
      <div className="flex items-center gap-2 mt-1">
        <span className="font-semibold">{title}:</span>
        <span className={`rounded px-2 py-0.5 text-sm font-medium ${toneClass[p.tone]}`}>{p.label}</span>
      </div>
      <p className="text-sm text-muted mt-2 leading-relaxed">{p.text}</p>
    </div>
  );
}

export function PlainSummary({ s, meta }: { s: Stock; meta: Meta }) {
  const risk = riskLevel(s);
  const ease = easeOfSale(s);
  const div = dividendVsBank(s.dividend_yield, meta.macro?.policy_rate);
  const lines = [
    `Oxirgi oyda narx ${trendWord(s.chg_1m)} (${pct(s.chg_1m)}), oxirgi yilda ${trendWord(s.chg_1y)} (${pct(s.chg_1y)}).`,
    millionYearAgo(s.chg_1y),
    worstDip(s.max_drawdown_1y),
  ].filter(Boolean) as string[];
  return (
    <section className="mb-5">
      <h2 className="text-lg font-semibold mb-1">Oddiy tilda xulosa</h2>
      <p className="text-sm text-muted mb-3">
        Bu aksiya haqida asosiy narsalar — atamalarsiz. Bu maslahat emas, o&apos;tmish raqamlari.
      </p>
      <div className="grid md:grid-cols-3 gap-3 mb-3">
        <Tile question="Narx boshqa aksiyalarga nisbatan qanchalik tebranadi?" title="Xavf" p={risk} />
        <Tile question="Kerak bo'lsa tez sota olamanmi?" title="Sotish" p={ease} />
        <Tile question="Kompaniya foydadan pul to'laydimi?" title="Dividend" p={div} />
      </div>
      <div className="card p-4 text-sm leading-relaxed space-y-1">
        {lines.map((l) => <p key={l}>{l}</p>)}
        <p className="text-muted">O&apos;tmishda o&apos;sgani kelajakda ham o&apos;sadi degani emas.</p>
      </div>
    </section>
  );
}
