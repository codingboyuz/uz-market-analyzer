import type { Metadata } from "next";
import { Suspense } from "react";
import Link from "next/link";
import { EquityChart, MonthlyAucChart } from "@/components/ml-charts";
import { SERIES } from "@/lib/ml";
import { PageSkeleton } from "@/components/skeleton";
import { Badge, Card, ErrorView, Notice, PageTitle, Stat } from "@/components/ui";
import { api, type MlHorizon, type MlReport, type MlResponse } from "@/lib/api";
import { changeClass, num, pct } from "@/lib/format";

export const metadata: Metadata = { title: "ML tajriba" };

const f3 = (v: number | null | undefined) => (v == null ? "—" : v.toFixed(3));

function Explain({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="font-medium text-fg">{term}</dt>
      <dd className="text-muted mt-0.5">{children}</dd>
    </div>
  );
}

function HistoryProgress({ h }: { h: MlResponse["history"] }) {
  const p = h.progress ?? 0;
  return (
    <Card title="Tarix yuklanishi" note="Tungi oynada (20:00–08:00) worker openinfo'dan savdo tarixini avtomatik to'ldiradi">
      <div className="h-2 rounded bg-border overflow-hidden">
        <div className="h-full bg-accent transition-all" style={{ width: `${Math.max(2, p * 100)}%` }} />
      </div>
      <div className="flex flex-wrap justify-between gap-2 text-xs text-muted mt-2 tabular">
        <span>{num(h.sessions)} savdo kuni bazada · {h.first ?? "—"} … {h.last ?? "—"}</span>
        <span>Maqsad: {h.target_start} dan · ~{Math.round(p * 100)}%</span>
      </div>
    </Card>
  );
}

function Verdict({ hr }: { hr: MlHorizon }) {
  const v = hr.verdict;
  if (v.useful) {
    return (
      <Notice tone="info">
        <div className="flex items-center gap-2 mb-1"><Badge tone="ok">Tajriba</Badge>
          <strong>Model test davrida baseline&apos;lardan biroz yaxshi</strong></div>
        {v.text}
      </Notice>
    );
  }
  return (
    <Notice>
      <strong>Hukm: model baseline&apos;lardan ishonchli darajada yaxshi emas.</strong> Shuning uchun uning
      bashoratlari ko&apos;rsatilmaydi.
      {v.reasons.length > 0 && (
        <ul className="list-disc ml-5 mt-2 space-y-0.5">
          {v.reasons.map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}
    </Notice>
  );
}

function MetricsTable({ hr, models }: { hr: MlHorizon; models: Record<string, string> }) {
  const c = hr.classification;
  const st = hr.strategy.stats;
  const best = hr.verdict.best_model;
  const rows: { key: string; name: string; m: (typeof c)["hgb"]; s?: (typeof st)["model"]; color?: string; dash?: boolean }[] = [
    { key: "logreg", name: models.logreg, m: c.logreg, s: best === "logreg" ? st.model : undefined, color: best === "logreg" ? SERIES.model.color : undefined },
    { key: "hgb", name: models.hgb, m: c.hgb, s: best === "hgb" ? st.model : undefined, color: best === "hgb" ? SERIES.model.color : undefined },
    { key: "momentum", name: models.momentum, m: c.momentum, s: st.momentum, color: SERIES.momentum.color },
    { key: "always_up", name: `${models.buyhold} / ${models.always_up}`, m: c.always_up, s: st.buyhold, color: SERIES.buyhold.color },
    { key: "random", name: models.random, m: c.random, s: st.random, color: SERIES.random.color, dash: true },
  ];
  return (
    <div className="overflow-x-auto -mx-4">
      <table className="w-full text-sm">
        <thead className="text-xs text-muted text-left">
          <tr className="border-b border-border">
            <th className="px-4 py-2">Model / baseline</th>
            <th className="px-3 py-2 text-right">Aniqlik</th>
            <th className="px-3 py-2 text-right">ROC-AUC</th>
            <th className="px-3 py-2 text-right">Jami natija</th>
            <th className="px-3 py-2 text-right">Yillik</th>
            <th className="px-3 py-2 text-right">Max tushish</th>
            <th className="px-4 py-2 text-right">Komissiya</th>
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map((r) => (
            <tr key={r.key} className={`border-b border-border last:border-0 ${r.key === best ? "bg-accent-soft" : ""}`}>
              <td className="px-4 py-2">
                <span className="inline-flex items-center gap-2">
                  {r.color ? (
                    <span className="inline-block w-4 h-0.5" style={{ background: r.dash ? "transparent" : r.color,
                      borderTop: r.dash ? `2px dashed ${r.color}` : undefined }} />
                  ) : <span className="inline-block w-4" />}
                  {r.name}
                  {r.key === best && <Badge tone="ok">eng yaxshi model</Badge>}
                </span>
              </td>
              <td className="px-3 py-2 text-right">{pct(r.m.accuracy, 1, false)}</td>
              <td className="px-3 py-2 text-right">{f3(r.m.auc)}</td>
              <td className={`px-3 py-2 text-right ${changeClass(r.s?.total_return)}`}>{r.s ? pct(r.s.total_return) : ""}</td>
              <td className="px-3 py-2 text-right">{r.s ? pct(r.s.cagr) : ""}</td>
              <td className="px-3 py-2 text-right text-down">{r.s ? pct(r.s.max_drawdown) : ""}</td>
              <td className="px-4 py-2 text-right text-muted">{r.s ? pct(r.s.commission_paid, 1, false) : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Coefficients({ items }: { items: MlHorizon["coefficients"] }) {
  if (!items.length) return <p className="text-sm text-muted">Ma&apos;lumot yo&apos;q</p>;
  const max = Math.max(...items.map((i) => Math.abs(i.coef)), 1e-9);
  return (
    <ul className="space-y-1.5">
      {items.map((i) => {
        const w = (Math.abs(i.coef) / max) * 50;
        const pos = i.coef >= 0;
        return (
          <li key={i.feature} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_3.5rem] items-center gap-3 text-sm">
            <span className="truncate" title={i.name}>{i.name}</span>
            <span className="relative h-3">
              <span className="absolute left-1/2 top-0 bottom-0 w-px bg-border" />
              <span className="absolute top-0.5 bottom-0.5 rounded-sm"
                style={{ background: pos ? "var(--series-1)" : "var(--series-2)",
                  left: pos ? "50%" : `${50 - w}%`, width: `${w}%` }} />
            </span>
            <span className="tabular text-xs text-right text-muted">{pos ? "+" : "−"}{Math.abs(i.coef).toFixed(2)}</span>
          </li>
        );
      })}
    </ul>
  );
}

function HorizonView({ h, hr, report }: { h: string; hr: MlHorizon; report: MlReport }) {
  const c = hr.classification;
  const st = hr.strategy.stats;
  const best = hr.verdict.best_model;
  return (
    <div className="space-y-5">
      <Verdict hr={hr} />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <Stat label="Test davri" value={`${hr.test_months} oy`} hint={`${hr.test_from} … ${hr.test_to}`} />
        <Stat label="Sinov qatorlari" value={num(c.rows)}
          hint={`Har biri: bitta aksiya, bitta kun. Shulardan ${pct(c.base_rate, 0, false)} ida narx ${h} kunda oshgan`} />
        <Stat label={`ROC-AUC: ${report.models[best]}`} value={f3(c[best].auc)}
          hint={`Baseline (oxirgi o'zgarish): ${f3(c.momentum.auc)}. 0,5 = tanga tashlash`} />
        <Stat label="Model strategiyasi (komissiyadan keyin)" value={pct(st.model.total_return)}
          valueClass={changeClass(st.model.total_return)}
          hint={`Hammasini ushlab turish: ${pct(st.buyhold.total_return)} · tasodifiy portfellarning ${pct(st.random.beaten_share, 0, false)} idan yaxshi`} />
      </div>

      <Card title="Model va baseline'lar"
        note={`Har ${hr.strategy.rebalance_every} savdo kunida qayta tanlash: model ehtimoli eng yuqori ${Math.round(hr.strategy.top_share * 100)}% aksiya, teng ulushda. Komissiya bir tomonga ${pct(report.settings.commission_pct, 1, false)}.`}>
        <MetricsTable hr={hr} models={report.models} />
      </Card>

      <Card title="Kapital o'zgarishi (test davri)"
        note="1 so'm boshlang'ich kapital qanday o'zgargan bo'lardi — o'tmishdagi simulyatsiya, kelajak kafolati emas">
        <EquityChart data={hr.strategy.equity} />
      </Card>

      <div className="grid lg:grid-cols-2 gap-5">
        <Card title="Oylar bo'yicha ROC-AUC"
          note={`Model baseline'dan oylarning ${pct(hr.verdict.months_better_than_momentum, 0, false)} ida yaxshi. Barqarorlik bitta yaxshi oydan muhimroq.`}>
          <MonthlyAucChart data={hr.monthly} best={best} />
        </Card>
        <Card title="Qaysi belgilar ko'proq ta'sir qildi"
          note="Logistik regressiya koeffitsiyentlari (standartlashtirilgan). Ko'k — oshish ehtimolini ko'taradi, to'q sariq — pasaytiradi. Bu sabab-oqibat emas.">
          <Coefficients items={hr.coefficients} />
        </Card>
      </div>

      {hr.volatility && (
        <Card title="Volatillik bashorati (20 kun)" note="Keyingi 20 kundagi tebranishni bashorat qilish; baseline — o'tgan 20 kundagi tebranish takrorlanadi">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-sm tabular">
            <div><div className="text-xs text-muted">O&apos;rtacha xato (model)</div><div className="text-lg font-semibold">{pct(hr.volatility.mae_model, 2, false)}</div></div>
            <div><div className="text-xs text-muted">O&apos;rtacha xato (baseline)</div><div className="text-lg font-semibold">{pct(hr.volatility.mae_baseline, 2, false)}</div></div>
            <div><div className="text-xs text-muted">Tartib mosligi (model / baseline)</div><div className="text-lg font-semibold">{f3(hr.volatility.corr_model)} / {f3(hr.volatility.corr_baseline)}</div></div>
            <div className="self-center">{hr.volatility.model_better
              ? <Badge tone="ok">model biroz aniqroq</Badge>
              : <Badge tone="warn">model baseline&apos;dan yaxshi emas</Badge>}</div>
          </div>
        </Card>
      )}

      {hr.predictions && hr.predictions.length > 0 && (
        <Card title={`Joriy model baholari (${hr.predictions_as_of})`}
          note={`Keyingi ${h} savdo kunida narx oshish ehtimoli — model bahosi. Tajriba; tavsiya emas.`}>
          <div className="flex flex-wrap gap-2">
            {hr.predictions.slice(0, 30).map((p) => (
              <Link key={p.isin} href={`/stocks/${p.ticker}`}
                className="rounded-md border border-border px-2.5 py-1 text-sm hover:border-accent tabular">
                <span className="font-medium">{p.ticker}</span>{" "}
                <span className="text-muted">{pct(p.prob_up, 0, false)}</span>
              </Link>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

type SP = Promise<{ h?: string }>;

async function ExperimentContent({ searchParams }: { searchParams: SP }) {
  const { h: hParam } = await searchParams;
  let data: MlResponse;
  try {
    data = await api<MlResponse>("/api/ml");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  const r = data.report;
  const keys = r ? Object.keys(r.horizons) : [];
  const h = hParam && keys.includes(hParam) ? hParam : keys[0];
  const hr = h ? r?.horizons[h] : undefined;
  return (
    <>
      <PageTitle title="ML tajriba">
        Savol: o&apos;tmish ma&apos;lumotidan keyingi kunlarda narx oshishini oddiy usullardan yaxshiroq
        bashorat qilish mumkinmi? Model o&apos;tmishda halol sinaladi va natija bo&apos;rttirmasdan ko&apos;rsatiladi.
      </PageTitle>

      <div className="mb-5"><Notice>{data.note}</Notice></div>

      <div className="mb-5"><HistoryProgress h={data.history} /></div>

      {!r && (
        <Card title="Hisobot hali yo'q">
          <p className="text-sm text-muted">Worker har shanba 08:30 da tajribani avtomatik ishga tushiradi.
            Qo&apos;lda: <code>uzma ml</code>.</p>
        </Card>
      )}

      {r && r.status !== "ok" && (
        <Card title="Ma'lumot yetarli emas">
          <p className="text-sm text-muted">{r.message}</p>
        </Card>
      )}

      {r && r.status === "ok" && (
        <>
          <div className="flex flex-wrap items-center gap-2 mb-4">
            <span className="text-sm text-muted mr-1">Bashorat ufqi:</span>
            {keys.map((k) => (
              <Link key={k} href={`/experiment?h=${k}`}
                className={`px-3 py-1.5 rounded-md text-sm border ${k === h ? "border-accent bg-accent-soft text-fg" : "border-border text-muted hover:text-fg"}`}>
                {k} savdo kuni
                {r.horizons[k].verdict?.useful
                  ? <span className="ml-1.5"><Badge tone="ok">foydali</Badge></span>
                  : <span className="ml-1.5"><Badge>baseline darajasida</Badge></span>}
              </Link>
            ))}
            <span className="text-xs text-muted ml-auto">Hisoblangan: {r.generated_at.slice(0, 16).replace("T", " ")} UTC · {r.runtime_seconds} s</span>
          </div>
          {hr && hr.status === "ok"
            ? <HorizonView h={h!} hr={hr} report={r} />
            : <Card><p className="text-sm text-muted">Bu ufq uchun ma&apos;lumot yetarli emas.</p></Card>}
        </>
      )}

      {r && (
        <div className="grid lg:grid-cols-2 gap-5 mt-5">
          <Card title="Qanday sinaldi" note="Kelajak ma'lumoti modelga sizib chiqmasligi uchun choralar">
            <ul className="text-sm space-y-1.5 list-disc ml-5">
              <li><strong>Walk-forward:</strong> har oy model faqat o&apos;tmish bilan qayta o&apos;qitiladi va keyingi oyda sinaladi.</li>
              <li><strong>Embargo:</strong> o&apos;qitish namunasining natijasi test oyi boshlanishidan oldin to&apos;liq ma&apos;lum bo&apos;lishi shart.</li>
              <li><strong>Kirish kechikishi:</strong> signal kun yopilishida, savdo {r.settings.entry_lag} kundan keyin; o&apos;sha kuni savdo bo&apos;lmasa — bitim yo&apos;q.</li>
              <li><strong>Likvidlik:</strong> oxirgi 250 sessiyaning ≥{Math.round(r.settings.min_traded_share * 100)}% ida savdo bo&apos;lgan aksiyalar — har kuni faqat o&apos;tmishdan.</li>
              <li><strong>Komissiya:</strong> bir tomonga {pct(r.settings.commission_pct, 1, false)}, aylanma bo&apos;yicha. Slippage (narx siljishi) hisobga olinmagan — real natija yomonroq bo&apos;lishi mumkin.</li>
              <li><strong>Tasodifiy baseline:</strong> {r.settings.random_sims} ta simulyatsiya, median ko&apos;rsatiladi.</li>
            </ul>
            <p className="text-xs text-muted mt-3">
              Ma&apos;lumot: {num(r.data.sessions)} savdo kuni ({r.data.first_session} … {r.data.last_session}), {r.data.eligible_stocks} ta likvid aksiya.{" "}
              {[["Faktlar", r.data.fact_coverage_from], ["dividendlar", r.data.dividend_coverage_from],
                ["dollar kursi", r.data.fx_coverage_from], ["yangiliklar", r.data.news_coverage_from ?? null]]
                .map(([k, v]) => (v ? `${k} ${v} dan` : `${k}: ma'lumot yo'q`)).join(", ")}
              ; undan oldingi davrda bu belgilar &quot;noma&apos;lum&quot; deb olinadi (0 emas).
            </p>
          </Card>
          <Card title="Bu nima degani?">
            <dl className="text-sm space-y-2.5">
              <Explain term="ROC-AUC">Model oshgan va oshmagan holatlarni qanchalik to&apos;g&apos;ri ajratadi. 0,5 — tanga tashlash, 1,0 — mukammal. Aksiya bozorida 0,55 ham kamdan-kam uchraydi.</Explain>
              <Explain term="Aniqlik">Bashoratlarning necha foizi to&apos;g&apos;ri chiqqan. Agar ko&apos;pchilik kunlar &quot;oshmagan&quot; bo&apos;lsa, doim &quot;oshmaydi&quot; deyish ham yuqori aniqlik beradi — shuning uchun ROC-AUC muhimroq.</Explain>
              <Explain term="Baseline">Oddiy solishtirish usuli. Model ulardan yaxshi bo&apos;lmasa, murakkabligining foydasi yo&apos;q.</Explain>
              <Explain term="Max tushish">Kapital eng yuqori nuqtasidan eng ko&apos;p qancha tushgani — eng yomon davrda qancha yo&apos;qotish bo&apos;lgan.</Explain>
              <Explain term="Yillik">Test davridagi natija yillik hisobga o&apos;tkazilgan. Qisqa davrda bu ko&apos;rsatkich juda o&apos;zgaruvchan.</Explain>
            </dl>
          </Card>
        </div>
      )}
    </>
  );
}

export default function ExperimentPage({ searchParams }: { searchParams: SP }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ExperimentContent searchParams={searchParams} />
    </Suspense>
  );
}
