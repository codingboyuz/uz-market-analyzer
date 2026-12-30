import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { BreadthChart, ForecastChart, MomentumChart } from "@/components/charts";
import { PageSkeleton } from "@/components/skeleton";
import { Badge, Card, Change, ErrorView, Notice, PageTitle, Stat } from "@/components/ui";
import { api, type RecCard, type RecommendationsResponse } from "@/lib/api";
import { num, pct, price, som, stockName } from "@/lib/format";
import { easeOfSale, riskLevel } from "@/lib/plain";

export const metadata: Metadata = { title: "Nimaga e'tibor berish" };

function verdictTone(acc: number | null | undefined, base: number | null | undefined) {
  if (acc == null || base == null) return "text-muted";
  return acc > base + 0.02 ? "text-up" : acc < base - 0.02 ? "text-down" : "text-fg";
}

function StockCard({ c, horizon }: { c: RecCard; horizon: number }) {
  const s = c.stock;
  const fc = c.forecast;
  const worst = fc ? fc.low / fc.last_close - 1 : null;
  const best = fc ? fc.high / fc.last_close - 1 : null;
  const acc = c.check?.direction_accuracy ?? null;
  return (
    <section className="card p-4 flex flex-col">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <Link href={`/stocks/${s.ticker ?? s.isin}`} className="font-semibold text-accent text-lg">{s.ticker}</Link>
          <div className="text-xs text-muted truncate">{stockName(s)}</div>
        </div>
        <div className="text-right">
          <div className="tabular font-semibold">{price(s.last_close)} so&apos;m</div>
          <div className="text-xs text-muted">{s.last_trade_date}</div>
        </div>
      </div>

      <dl className="grid grid-cols-3 gap-2 mt-3 text-sm">
        <div title="Oxirgi 30 kundagi narxga chiziqli moslik bo'yicha o'zgarish (shovqinsiz)">
          <dt className="text-xs text-muted">Oylik trend</dt>
          <dd className="font-medium"><Change v={s.trend_1m} /></dd>
        </div>
        <div title="R²: narx qanchalik bir tekis o'sgan. 1 = to'g'ri chiziq, 0 = tartibsiz">
          <dt className="text-xs text-muted">Barqarorlik</dt>
          <dd className="font-medium tabular">{s.trend_r2 != null ? `${Math.round(s.trend_r2 * 100)}%` : "—"}</dd>
        </div>
        <div title="1/3/6 oylik o'sish bo'yicha boshqa likvid aksiyalarga nisbatan o'rni (100 = eng kuchli)">
          <dt className="text-xs text-muted">Nisbiy kuch</dt>
          <dd className="font-medium tabular">{s.rs_rank != null ? `${Math.round(s.rs_rank)}/100` : "—"}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">3 oy</dt>
          <dd><Change v={s.ret_3m} /></dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Kunlik savdo</dt>
          <dd className="tabular">{som(s.avg_daily_value_30)}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Dividend</dt>
          <dd className="tabular">{pct(s.dividend_yield, 1, false)}</dd>
        </div>
      </dl>

      <p className="text-sm mt-3 leading-relaxed">
        Xavf: <strong>{riskLevel(s).label.toLowerCase()}</strong> · Sotish: <strong>{easeOfSale(s).label.toLowerCase()}</strong>
        {fc && <>. Agar bugun 1 mln so&apos;m qo&apos;ysangiz, {horizon} savdo kunidan keyin model bo&apos;yicha odatda
          {" "}<strong>{som(1e6 * fc.low / fc.last_close)}</strong> dan <strong>{som(1e6 * fc.high / fc.last_close)}</strong> so&apos;mgacha
          bo&apos;lishi mumkin (10 holatdan 8 tasida).</>}
      </p>

      {fc ? (
        <>
          <div className="mt-3 -mx-1">
            <ForecastChart bars={c.bars} forecast={fc} />
          </div>
          <dl className="grid grid-cols-2 gap-2 text-sm mt-1">
            <div>
              <dt className="text-xs text-muted">{horizon} kunda 80% oraliq</dt>
              <dd className="tabular">{price(fc.low)} – {price(fc.high)}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Yomon / yaxshi holat</dt>
              <dd className="tabular"><Change v={worst} digits={0} /> / <Change v={best} digits={0} /></dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Model: o&apos;sish ehtimoli</dt>
              <dd className="tabular">{pct(fc.prob_up, 0, false)}</dd>
            </div>
            <div title="Shu model shu aksiya bo'yicha o'tmishda 20 kunlik yo'nalishni necha foiz to'g'ri topgan. 50% = tanga tashlash">
              <dt className="text-xs text-muted">O&apos;tmishdagi aniqligi</dt>
              <dd className={`tabular font-medium ${acc == null ? "text-muted" : acc >= 0.55 ? "text-up" : acc < 0.5 ? "text-down" : ""}`}>
                {acc != null ? `${pct(acc, 0, false)} (${c.check?.samples} sinov)` : "—"}
              </dd>
            </div>
          </dl>
          <div className="flex flex-wrap gap-1.5 mt-3">
            {fc.reliable ? <Badge tone="ok">Tarix yetarli</Badge> : <Badge tone="warn">Tarix kam: ishonchsiz</Badge>}
            {acc != null && acc < 0.5 && <Badge tone="warn">Bu aksiyada model tangadan yomon</Badge>}
            {s.traded_share_30 < 0.8 && <Badge tone="warn">Har kuni savdo bo&apos;lmaydi</Badge>}
          </div>
        </>
      ) : (
        <p className="text-sm text-muted mt-3">Bashorat uchun tarix yetarli emas.</p>
      )}
    </section>
  );
}

async function RecommendationsContent() {
  let d: RecommendationsResponse;
  try {
    d = await api<RecommendationsResponse>("/api/recommendations");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  const mc = d.method_check;
  const mo = d.momentum;
  const br = d.breadth;
  return (
    <>
      <PageTitle title="Nimaga e'tibor berish (tajriba)" meta={d.meta}>
        Qaysi aksiyalar oxirgi oy davomida bir tekis o&apos;sib bormoqda, ularning narx bashorati grafikda va —
        eng muhimi — bu usullar o&apos;tmishda qanchalik to&apos;g&apos;ri chiqqani.
      </PageTitle>

      <Card title="Qisqacha, oddiy tilda" className="mb-5">
        <ul className="text-sm space-y-2 leading-relaxed list-disc pl-5">
          <li>
            Bu sahifa <strong>oxirgi oyda bir tekis qimmatlashayotgan</strong> aksiyalarni ko&apos;rsatadi. Bu
            &quot;sotib oling&quot; degani emas.
          </li>
          <li>
            Biz bu usulni o&apos;tmishda sinab ko&apos;rdik:{" "}
            {mo.verdict ? <strong>{mo.verdict.useful
              ? "o'sayotganlarni tanlash o'rtacha bozordan biroz yaxshi natija bergan"
              : "o'sayotganlarni tanlash o'rtacha bozordan yaxshi natija bermagan"}</strong>
              : "natija hali yetarli emas"}
            {mo.n ? ` (${mo.n} oy sinovi).` : "."}
          </li>
          <li>
            Narx yo&apos;nalishini taxmin qilish{" "}
            <strong>{mc.direction_accuracy != null && mc.always_up_accuracy != null && mc.direction_accuracy > mc.always_up_accuracy + 0.02
              ? "oddiy taxmindan biroz yaxshi"
              : "oddiy taxmindan yaxshi emas"}</strong>{" "}
            chiqqan — ya&apos;ni kelajakni hech kim aniq bilmaydi.
          </li>
          <li>
            <strong>Bozor kayfiyati:</strong> hozir oson sotiladigan aksiyalarning {pct(br.current, 0, false)} qismi
            o&apos;sish yo&apos;lida{br.current != null ? (br.current > 0.6 ? " — ko'pchilik qimmatlashmoqda." : br.current < 0.4 ? " — ko'pchilik arzonlashmoqda." : " — bozor aralash.") : "."}
          </li>
        </ul>
        <p className="text-xs text-muted mt-3">Pastdagi bo&apos;limlar batafsil raqamlar — tajribali foydalanuvchilar uchun.</p>
      </Card>

      <div className="mb-5">
        <Notice>
          <strong>Avval o&apos;qing.</strong> {d.note} Pul tikishdan oldin pastdagi &quot;Usullar o&apos;tmishda qanday
          ishlagan&quot; bo&apos;limiga qarang: agar usul tasodifiy tanlovdan yaxshi bo&apos;lmasa, ro&apos;yxatdagi
          aksiyalar ham &quot;yaxshi tanlov&quot; degani emas.
        </Notice>
      </div>

      <h2 className="text-lg font-semibold mb-3">1. Usullar o&apos;tmishda qanday ishlagan</h2>
      <div className="grid sm:grid-cols-3 gap-3 mb-4">
        <Stat label={`Bashorat yo'nalishi (${mc.horizon} kun)`}
          value={<span className={verdictTone(mc.direction_accuracy, mc.always_up_accuracy)}>{pct(mc.direction_accuracy, 0, false)}</span>}
          hint={`To'g'ri topilgan. Solishtiring: "doim oshadi" deyish ${pct(mc.always_up_accuracy, 0, false)}. ${num(mc.samples)} ta sinov, ${mc.stocks} ta aksiya.`} />
        <Stat label="80% oraliq haqiqatda"
          value={pct(mc.band_coverage, 0, false)}
          hint="Narx necha foiz holatda oraliq ichida qolgan. 80% atrofida bo'lsa oraliq to'g'ri; ancha yuqori — juda keng (ehtiyotkor), past — xavfni kam ko'rsatadi." />
        <Stat label="O'tgan oy g'oliblari keyingi oyda"
          value={<span className={mo.avg_top != null && mo.avg_market != null ? (mo.avg_top > mo.avg_market ? "text-up" : "text-down") : ""}>{pct(mo.avg_top)}</span>}
          hint={mo.n ? `O'rtacha oyiga (komissiya bilan). Barcha likvid aksiyalar: ${pct(mo.avg_market)}. ${mo.n} oydan ${pct(mo.beat_share, 0, false)} ida bozordan yaxshi.` : "Ma'lumot yetarli emas"} />
      </div>
      {mo.verdict && (
        <div className="mb-4">
          <Notice tone={mo.verdict.useful ? "info" : "warn"}><strong>Xulosa:</strong> {mo.verdict.text}</Notice>
        </div>
      )}
      {mo.periods.length > 0 && (
        <Card title="Har oy: o'tgan oy eng ko'p o'sgan 20% aksiya keyingi oyda"
          note="Signal oy oxirida, kirish keyingi sessiya narxida, komissiya 2 tomonga. Ko'k ustun kulrangdan baland bo'lsa, o'sayotganlarni tanlash o'sha oyda o'zini oqlagan."
          className="mb-4">
          <MomentumChart periods={mo.periods} />
          {mo.by_year && mo.by_year.length > 0 && (
            <table className="text-sm mt-3">
              <thead className="text-xs text-muted text-left">
                <tr><th className="pr-6 py-1">Yil</th><th className="pr-6">Oylar</th><th className="pr-6">G&apos;oliblar</th><th>Bozor</th></tr>
              </thead>
              <tbody className="tabular">
                {mo.by_year.map((y) => (
                  <tr key={y.year}>
                    <td className="pr-6 py-0.5">{y.year}</td><td className="pr-6">{y.periods}</td>
                    <td className="pr-6"><Change v={y.top} /></td><td><Change v={y.market} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}

      <h2 className="text-lg font-semibold mt-6 mb-3">2. Bozor holati</h2>
      {br.series.length > 0 ? (
        <Card title={`Bozor kengligi: hozir ${pct(br.current, 0, false)}`}
          note={`Likvid aksiyalarning (${br.stocks} ta) necha foizi o'z 50 kunlik o'rtacha narxidan yuqorida. 50% dan yuqori — ko'pchilik o'smoqda. Hozirgi qiymat tarixning ${pct(br.percentile, 0, false)} qismidan yuqori.`}
          className="mb-5">
          <BreadthChart data={br.series} />
          {br.percentile != null && br.percentile > 0.9 && (
            <p className="text-xs text-muted mt-2">Kenglik tarixiy cho&apos;qqiga yaqin: bunday davrlardan keyin bozor ko&apos;pincha sekinlashgan yoki tuzatish bo&apos;lgan.</p>
          )}
        </Card>
      ) : <p className="text-sm text-muted mb-5">Ma&apos;lumot yetarli emas.</p>}

      <h2 className="text-lg font-semibold mt-6 mb-1">3. Oy davomida bir tekis o&apos;sayotganlar</h2>
      <p className="text-sm text-muted mb-3">
        {d.universe} ta likvid aksiyadan {d.steady_count} tasi oxirgi 30 kunda o&apos;sgan va o&apos;sish barqaror
        (R² ≥ 50%). Tartib: o&apos;sish × barqarorlik. Ko&apos;pi bilan {d.growing.length} tasi ko&apos;rsatilgan.
      </p>
      {d.growing.length === 0 ? (
        <p className="text-sm text-muted mb-5">Hozir bir tekis o&apos;sayotgan likvid aksiya yo&apos;q.</p>
      ) : (
        <div className="grid md:grid-cols-2 gap-4 mb-6">
          {d.growing.map((c) => <StockCard key={c.stock.isin} c={c} horizon={d.horizon} />)}
        </div>
      )}

      {d.falling.length > 0 && (
        <Card title="Bir tekis tushayotganlar (ehtiyot bo'ling)" note="Oxirgi 30 kunda barqaror pasaygan likvid aksiyalar." className="mb-5">
          <ul className="text-sm divide-y divide-border">
            {d.falling.map((f) => (
              <li key={f.isin} className="py-1.5 flex justify-between gap-3">
                <span><Link href={`/stocks/${f.ticker ?? f.isin}`} className="text-accent font-medium">{f.ticker}</Link>{" "}
                  <span className="text-muted">{f.short_name}</span></span>
                <span className="tabular"><Change v={f.trend_1m} /> · barqarorlik {f.trend_r2 != null ? `${Math.round(f.trend_r2 * 100)}%` : "—"}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title="Qanday hisoblanadi">
        <ul className="text-sm space-y-1.5 list-disc pl-5 text-muted">
          <li><strong className="text-fg">Oylik trend va barqarorlik:</strong> oxirgi 30 kundagi savdo kunlari log-narxiga to&apos;g&apos;ri chiziq. Trend — chiziq bo&apos;yicha o&apos;zgarish, barqarorlik (R²) — narx chiziqqa qanchalik yaqin.</li>
          <li><strong className="text-fg">Nisbiy kuch:</strong> 1, 3 va 6 oylik o&apos;sish (vazn 40/30/30) bo&apos;yicha boshqa likvid aksiyalarga nisbatan o&apos;rin.</li>
          <li><strong className="text-fg">Bashorat:</strong> oxirgi yil tebranishi asosida lognormal oraliq; o&apos;tgan o&apos;sish 0 ga qarab qisqartiriladi. &quot;O&apos;tmishdagi aniqlik&quot; — aynan shu model o&apos;tmishda, faqat o&apos;sha kungacha ma&apos;lumot bilan sinalgan natija.</li>
          <li><strong className="text-fg">Hisobga olinmaydi:</strong> yangiliklar, hisobotlar, makroiqtisodiyot, sotish qiyinligi (kam savdo bo&apos;lsa narx sizga qarshi siljiydi).</li>
        </ul>
      </Card>
    </>
  );
}

export default function RecommendationsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <RecommendationsContent />
    </Suspense>
  );
}
