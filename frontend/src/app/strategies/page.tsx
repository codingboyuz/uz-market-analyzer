import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { StrategyGrowthChart } from "@/components/charts";
import { PageSkeleton } from "@/components/skeleton";
import { Badge, Card, Change, ErrorView, Notice, PageTitle } from "@/components/ui";
import { api, type StrategiesResponse, type Strategy } from "@/lib/api";
import { pct, price, som } from "@/lib/format";

export const metadata: Metadata = { title: "Strategiyalar sinovi" };

function Row({ label, a, b }: { label: string; a: number | undefined; b: number | undefined }) {
  return (
    <tr className="border-b border-border last:border-0">
      <td className="py-1.5 pr-4 text-muted">{label}</td>
      <td className="py-1.5 pr-4 text-right"><Change v={a} /></td>
      <td className="py-1.5 text-right"><Change v={b} /></td>
    </tr>
  );
}

function StrategyCard({ s, commission }: { s: Strategy; commission: number }) {
  const v = s.verdict;
  return (
    <section className="card p-4 mb-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">{s.name}</h2>
        {v.useful ? <Badge tone="ok">Sinovdan o&apos;tdi</Badge> : <Badge tone="warn">Sinovdan o&apos;tmadi</Badge>}
      </div>
      <p className="text-sm text-muted mt-1">{s.about}</p>

      <div className="mt-3">
        <Notice tone={v.useful ? "info" : "warn"}><strong>Xulosa:</strong> {v.text}</Notice>
      </div>

      {s.periods.length > 0 && (
        <div className="grid lg:grid-cols-5 gap-4 mt-4">
          <div className="lg:col-span-3">
            <p className="text-xs text-muted mb-1">Agar {s.periods[0].date} da 1 mln so&apos;m qo&apos;yib, har oy shu qoida bilan almashtirganingizda:</p>
            <StrategyGrowthChart periods={s.periods} />
          </div>
          <div className="lg:col-span-2 text-sm">
            <table className="w-full tabular">
              <thead className="text-xs text-muted">
                <tr><th className="text-left font-normal pb-1"></th><th className="text-right font-normal pb-1 pr-4">Strategiya</th><th className="text-right font-normal pb-1">Bozor</th></tr>
              </thead>
              <tbody>
                <Row label="O'rtacha oyiga" a={s.strategy.avg} b={s.market.avg} />
                <Row label="Odatiy oy (mediana)" a={s.strategy.median} b={s.market.median} />
                <Row label="Jami" a={s.strategy.total} b={s.market.total} />
                <Row label="Eng katta tushish" a={s.strategy.max_drawdown} b={s.market.max_drawdown} />
                <Row label={`Oxirgi 30% (${s.holdout.from ?? "—"} dan)`} a={s.holdout.strategy.avg} b={s.holdout.market.avg} />
              </tbody>
            </table>
            <ul className="text-xs text-muted mt-3 space-y-1">
              <li>{s.strategy.n} oy sinaldi; {pct(s.beat_share, 0, false)} oyda bozordan yaxshi.</li>
              <li>Tasodifiy tanlangan portfellarning {pct(s.random_percentile, 0, false)} idan yaxshi.</li>
              <li>Komissiya {pct(commission * 2, 1, false)} bo&apos;lsa (2 barobar) o&apos;rtacha oyiga: {pct(s.avg_stress)}.</li>
            </ul>
          </div>
        </div>
      )}

      {s.current.length > 0 && (
        <details className="mt-4">
          <summary className="cursor-pointer text-sm font-medium">
            Bu qoida hozir qaysi {s.current.length} ta aksiyani tanlardi (bosib oching)
          </summary>
          <div className="overflow-x-auto mt-2">
            <table className="w-full text-sm">
              <thead className="text-xs text-muted text-left">
                <tr className="border-b border-border">
                  <th className="py-1.5 pr-2">Aksiya</th><th className="py-1.5 px-2 text-right">Narx</th>
                  <th className="py-1.5 px-2 text-right">1 oy</th><th className="py-1.5 px-2 text-right">1 yil</th>
                  <th className="py-1.5 pl-2 text-right">Kunlik savdo</th>
                </tr>
              </thead>
              <tbody>
                {s.current.map((c) => (
                  <tr key={c.isin} className="border-b border-border last:border-0">
                    <td className="py-1.5 pr-2">
                      <Link href={`/stocks/${c.ticker ?? c.isin}`} className="text-accent font-medium">{c.ticker}</Link>{" "}
                      <span className="text-muted text-xs">{c.short_name}</span>
                    </td>
                    <td className="py-1.5 px-2 text-right tabular">{price(c.last_close)}</td>
                    <td className="py-1.5 px-2 text-right"><Change v={c.chg_1m} /></td>
                    <td className="py-1.5 px-2 text-right"><Change v={c.chg_1y} digits={0} /></td>
                    <td className="py-1.5 pl-2 text-right tabular">{som(c.avg_daily_value_30)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!v.useful && <p className="text-xs text-warn-fg mt-2">Bu qoida sinovdan o&apos;tmagan — ro&apos;yxat faqat ma&apos;lumot uchun.</p>}
        </details>
      )}
    </section>
  );
}

async function StrategiesContent() {
  let d: StrategiesResponse;
  try {
    d = await api<StrategiesResponse>("/api/strategies");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  const passed = d.strategies.filter((s) => s.verdict.useful);
  return (
    <>
      <PageTitle title="Mashhur strategiyalar sinovi" meta={d.meta}>
        Dunyo bozorlarida ma&apos;lum bo&apos;lgan oddiy aksiya tanlash qoidalari O&apos;zbekiston bozorida o&apos;tmishda
        qanday ishlagan bo&apos;lardi — halol sinov bilan.
      </PageTitle>

      <Card title="Qisqacha, oddiy tilda" className="mb-5">
        <ul className="text-sm space-y-2 leading-relaxed list-disc pl-5">
          <li>{d.strategies.length} ta qoida sinaldi. Sinovdan o&apos;tgani: <strong>{passed.length ? passed.map((s) => s.name).join(", ") : "yo'q"}</strong>.</li>
          <li>&quot;Sinovdan o&apos;tdi&quot; — o&apos;tmishda bozordan va tasodifiy tanlovdan ishonchli yaxshi bo&apos;lgan degani. Kelajakda ham shunday bo&apos;lishi kafolatlanmaydi.</li>
          <li>Tarix qisqa (taxminan 3 yil) va shu davrda bozor kuchli o&apos;sgan. Boshqa davrda natija boshqacha bo&apos;lishi mumkin.</li>
        </ul>
      </Card>

      <div className="mb-5">
        <Notice>
          Bu maslahat emas. Sinovda soliq, sotish qiyinligi (kam savdo bo&apos;lsa narx sizga qarshi siljiydi) va har oy
          almashtirish vaqtingiz hisobga olinmagan.
        </Notice>
      </div>

      {d.strategies.map((s) => <StrategyCard key={s.key} s={s} commission={d.commission} />)}

      <Card title="Qanday sinaldi">
        <ul className="text-sm space-y-1.5 list-disc pl-5 text-muted leading-relaxed">
          <li>Har oy (21 savdo kuni) oxirgi 3 oyning kamida 60% ida savdo bo&apos;lgan aksiyalar orasidan qoida bo&apos;yicha eng yaxshi {pct(d.top_share, 0, false)} tanlanadi, teng ulushda.</li>
          <li>Signal oy oxirida, sotib olish <strong className="text-fg">keyingi</strong> savdo kuni narxida — kelajak ma&apos;lumotidan foydalanilmaydi.</li>
          <li>Komissiya har sotib olish va sotishda {pct(d.commission, 1, false)}. Faqat sotib olish (O&apos;zbekistonda short sotuv yo&apos;q).</li>
          <li>Oxirgi {pct(d.holdout_share, 0, false)} oylar alohida tekshiriladi (hold-out): qoida faqat butun davrda emas, oxirgi qismda ham ishlashi kerak.</li>
          <li>Har oy xuddi shuncha aksiyani {d.n_random} marta tasodifan tanlab solishtiriladi — natija omad emasligini tekshirish uchun.</li>
          <li>
            Strategiyalar g&apos;oyasi va sinov qoidalari{" "}
            <a href="https://github.com/RitOnchain/awesome-claude-trading" className="text-accent hover:underline" target="_blank" rel="noreferrer">awesome-claude-trading</a>{" "}
            (@RitOnchain, CC BY 4.0 / MIT) asosida, O&apos;zbekiston bozoriga moslab o&apos;zgartirilgan.
          </li>
        </ul>
      </Card>
    </>
  );
}

export default function StrategiesPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <StrategiesContent />
    </Suspense>
  );
}
