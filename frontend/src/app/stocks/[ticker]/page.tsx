import type { Metadata } from "next";
import { Suspense } from "react";
import { changeWatch } from "@/app/watchlist/actions";
import { PageSkeleton } from "@/components/skeleton";
import { ForecastChart, PriceChart } from "@/components/charts";
import { EventList } from "@/components/events";
import { FundamentalsSection } from "@/components/fundamentals";
import { Badge, Card, Change, ErrorView, Notice, PageTitle, Stat } from "@/components/ui";
import { AutoNote, NewsCard } from "@/components/news";
import { PlainSummary } from "@/components/plain-summary";
import { api, ApiError, type NewsResponse, type StockDetail } from "@/lib/api";
import { num, pct, price, som, stockName, stockType } from "@/lib/format";
import { notFound } from "next/navigation";

async function StockNews({ isin }: { isin: string }) {
  let data: NewsResponse;
  try {
    data = await api<NewsResponse>(`/api/news?isin=${encodeURIComponent(isin)}&days=90&limit=15`);
  } catch {
    return null;
  }
  return (
    <Card title="Yangiliklar" className="mb-5"
      note="Kompaniyaga avtomatik bog'langan yangiliklar va rasmiy faktlar (oxirgi 90 kun)">
      {data.items.length === 0 ? <p className="text-sm text-muted">Bu kompaniya haqida yangilik topilmadi.</p> :
        data.items.map((n) => <NewsCard key={n.id} n={n} compact />)}
      <div className="mt-2"><AutoNote /></div>
    </Card>
  );
}

type Props = { params: Promise<{ ticker: string }>; searchParams: Promise<{ err?: string }> };

async function StockContent({ params, searchParams }: Props) {
  const { ticker } = await params;
  const { err } = await searchParams;
  let data: StockDetail;
  try {
    data = await api<StockDetail>(`/api/stocks/${encodeURIComponent(ticker)}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    return <ErrorView error={e} />;
  }
  const { stock: s, forecast: fc, bars, meta, fundamentals, events, watched } = data;
  const stale = s.days_since_trade > 7;

  return (
    <>
      <PageTitle title={`${s.ticker ?? ""} — ${stockName(s)}`} meta={meta}>
        {stockType(s.stock_type)} aksiya · ISIN {s.isin} · Oxirgi savdo: {s.last_trade_date}
      </PageTitle>

      <form action={changeWatch} className="mb-5 -mt-2 flex items-center gap-3">
        <input type="hidden" name="op" value={watched ? "remove" : "add"} />
        <input type="hidden" name="key" value={s.isin} />
        <input type="hidden" name="back" value={`/stocks/${encodeURIComponent(ticker)}`} />
        <button type="submit" aria-pressed={watched}
          className={watched ? "rounded-md border border-border px-3 py-1 text-sm hover:bg-accent-soft"
            : "rounded-md bg-accent px-3 py-1 text-sm text-white"}>
          {watched ? "★ Kuzatuvda (olib tashlash)" : "☆ Kuzatish"}
        </button>
        {err && <span className="text-sm text-warn-fg">{err}</span>}
      </form>

      {stale && (
        <div className="mb-5">
          <Notice>
            Bu aksiya {s.days_since_trade} kundan beri savdo qilinmagan, shuning uchun ko&apos;rsatilgan narx
            eskirgan bo&apos;lishi mumkin.
          </Notice>
        </div>
      )}

      <PlainSummary s={s} meta={meta} />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-5">
        <Stat label="Oxirgi narx" value={`${price(s.last_close)} so'm`} hint={`1 kun: ${pct(s.chg_1d)}`} />
        <Stat label="1 oylik o'zgarish" value={<Change v={s.chg_1m} />} hint={`1 hafta: ${pct(s.chg_1w)} · 1 yil: ${pct(s.chg_1y)}`} />
        <Stat label="Kuniga qancha savdo bo'ladi" value={`${som(s.avg_daily_value_30)} so'm`}
          hint={`30 kunning ${pct(s.traded_share_30, 0, false)} qismida savdo bo'lgan. Qancha yuqori bo'lsa, sotish/sotib olish shuncha oson.`} />
        <Stat label="Narx tebranishi (yillik)" value={pct(s.volatility_1y, 0, false)}
          hint={s.vol_reliable ? "Narx qanchalik keskin tebranadi. Yuqori = xavfliroq." : `Ishonchsiz: atigi ${s.vol_observations} ta kuzatuv`} />
      </div>

      <Card title="Narx grafigi" note="Aksiya narxi vaqt bo'yicha (faqat savdo bo'lgan kunlar). Uzuq chiziqlar — oxirgi 20 va 50 kunlik o'rtacha narx. Rangli nuqtalar — kompaniyadagi hodisalar (dividend, yangilik): ustiga olib boring." className="mb-5">
        <PriceChart bars={bars} events={events} />
        <EventList events={events} />
      </Card>

      <FundamentalsSection s={s} f={fundamentals} meta={meta} />

      <Suspense fallback={<Card title="Yangiliklar" className="mb-5"><p className="text-sm text-muted">Yuklanmoqda…</p></Card>}>
        <StockNews isin={s.isin} />
      </Suspense>

      <Card title={`Bashorat: keyingi ${fc?.horizon ?? 20} savdo kuni (tajriba)`}
        note="Statistik model: narx oldingi yildagidek tebransa, qaysi oraliqda bo'lishi mumkin. Bu kelajakni bilish emas." className="mb-5">
        {fc ? (
          <>
            <div className="flex flex-wrap gap-2 mb-3">
              {fc.reliable ? <Badge tone="ok">Yetarli tarix: {fc.observations} kuzatuv</Badge>
                : <Badge tone="warn">Ishonchsiz: atigi {fc.observations} kuzatuv</Badge>}
              <Badge>Tajriba</Badge>
            </div>
            <p className="text-sm leading-relaxed mb-3">
              <strong>Oddiy tilda:</strong> agar narx o&apos;tgan yildagidek tebransa, {fc.horizon} savdo kunidan
              (taxminan {Math.round(fc.horizon / 21)} oy) keyin bugun qo&apos;yilgan 1 mln so&apos;m odatda{" "}
              <strong>{som(1e6 * fc.low / fc.last_close)}</strong> dan <strong>{som(1e6 * fc.high / fc.last_close)}</strong>{" "}
              so&apos;mgacha bo&apos;lishi mumkin (10 holatdan 8 tasida). Grafikda ko&apos;k soha — shu oraliq, uzuq chiziq —
              o&apos;rtacha kutilgan narx. Bu taxmin, kafolat emas.
            </p>
            <ForecastChart bars={bars} forecast={fc} />
            <div className="grid sm:grid-cols-3 gap-3 mt-4">
              <Stat label="Ehtimoliy oraliq (80%)" value={`${price(fc.low)} – ${price(fc.high)}`}
                hint="Model bo'yicha narx 10 holatdan 8 tasida shu oraliqda bo'lishi kutiladi" />
              <Stat label="Model bo'yicha o'sish ehtimoli" value={pct(fc.prob_up, 0, false)}
                hint="50% ga yaqin bo'lsa — yo'nalish noaniq" />
              <Stat label="O'tmishdagi aniqlik"
                value={fc.backtest_hit_rate != null ? pct(fc.backtest_hit_rate, 0, false) : "—"}
                hint={fc.backtest_hit_rate != null
                  ? `Shu usul o'tmishda ${fc.backtest_samples} holatda yo'nalishni shuncha foiz to'g'ri topgan. Tasodifiy taxmin ≈ 50%.`
                  : "Tekshirish uchun tarix yetarli emas"} />
            </div>
            <p className="text-xs text-muted mt-3 leading-relaxed">
              Qanday hisoblanadi: oxirgi yildagi kunlik o&apos;zgarishlar o&apos;rtachasi va tebranishi olinadi.
              O&apos;tgan o&apos;sish to&apos;liq takrorlanadi deb hisoblanmaydi (o&apos;rtacha nolga qarab
              qisqartiriladi). Kompaniya yangiliklari, dividendlar va iqtisodiy voqealar hisobga olinmaydi.
            </p>
          </>
        ) : (
          <p className="text-sm text-muted">Bashorat uchun kamida 21 ta savdo kuni kerak.</p>
        )}
      </Card>

      <details className="group mb-5">
        <summary className="cursor-pointer select-none card px-4 py-3 font-medium hover:bg-accent-soft">
          Tajribali foydalanuvchilar uchun: texnik ko&apos;rsatkichlar
          <span className="text-xs text-muted font-normal ml-2">(bosib oching)</span>
        </summary>
        <div className="mt-4">
      <Card title="Boshqa ko'rsatkichlar">
        <dl className="grid sm:grid-cols-2 gap-x-8 text-sm">
          {[
            ["Maksimal tushish (1 yil)", pct(s.max_drawdown_1y, 0), "Yil davomida cho'qqidan eng katta tushish"],
            ["RSI 14", num(s.rsi14), "70 dan yuqori — tez o'sgan, 30 dan past — tez tushgan (signal emas)"],
            ["SMA 20 / 50 / 200", `${price(s.sma20)} / ${price(s.sma50)} / ${price(s.sma200)}`, "Oxirgi 20/50/200 savdo kunidagi o'rtacha narx"],
            ["Bitimlar soni (30 sessiya)", num(s.trades_count_30), "Oxirgi 30 savdo kunidagi bitimlar"],
          ].map(([k, v, h]) => (
            <div key={k} className="py-2.5 border-b border-border">
              <dt className="flex justify-between"><span>{k}</span><span className="tabular font-medium">{v}</span></dt>
              <dd className="text-xs text-muted mt-0.5">{h}</dd>
            </div>
          ))}
        </dl>
      </Card>
        </div>
      </details>
    </>
  );
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { ticker } = await params;
  return { title: decodeURIComponent(ticker).toUpperCase() };
}

export default function StockPage({ params, searchParams }: Props) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <StockContent params={params} searchParams={searchParams} />
    </Suspense>
  );
}
