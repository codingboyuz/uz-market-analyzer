import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/skeleton";
import Link from "next/link";
import { ScoreBar } from "@/components/charts";
import { Badge, Card, Change, ErrorView, Notice, PageTitle } from "@/components/ui";
import { api, type StocksResponse } from "@/lib/api";
import { pct, price, som, stockName } from "@/lib/format";

export const metadata: Metadata = { title: "Reyting va bashorat" };

async function RatingPageContent() {
  let data: StocksResponse;
  try {
    data = await api<StocksResponse>("/api/stocks");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  const rated = data.stocks.filter((s) => s.score != null).sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
  const h = data.forecast_horizon;

  return (
    <>
      <PageTitle title="Reyting va bashorat" meta={data.meta}>
        Qaysi aksiyalar likvid, barqaror va o&apos;sish trendida ekanini ochiq formula bilan
        solishtirish uchun. Bu <strong>&quot;sotib oling&quot; degan tavsiya emas</strong>: yuqori ball
        faqat shu mezonlar bo&apos;yicha boshqalardan yaxshiroq degani.
      </PageTitle>

      <div className="mb-5">
        <Notice>
          Bashorat ustunlari — statistik tajriba. Ular o&apos;tgan narx tebranishiga asoslanadi va kompaniya
          hisobotlari, dividendlar yoki yangiliklarni bilmaydi. &quot;O&apos;tmishdagi aniqlik&quot; 50% atrofida
          bo&apos;lsa, model yo&apos;nalishni tasodifiy taxmindan yaxshiroq topmaydi. Mustaqil qaror qilishdan
          oldin kompaniya hisobotlarini o&apos;qing va mutaxassis bilan maslahatlashing.
        </Notice>
      </div>

      <Card title="Ball qanday hisoblanadi" className="mb-5"
        note="Faqat oxirgi 30 savdo kunining kamida yarmida savdo qilingan aksiyalar baholanadi. Har bir mezon 0–100 (boshqa aksiyalarga nisbatan o'rni).">
        <ul className="grid sm:grid-cols-2 gap-3 text-sm">
          {data.criteria.map((c) => (
            <li key={c.key} className="rounded-lg border border-border p-3">
              <div className="flex justify-between font-medium">
                <span>{c.name}</span><span className="text-muted tabular">{Math.round(c.weight * 100)}%</span>
              </div>
              <p className="text-xs text-muted mt-1">{c.note}</p>
            </li>
          ))}
        </ul>
      </Card>

      <Card title={`Mezonlar bo'yicha reyting (${rated.length} ta likvid aksiya)`}
        note={`Bashorat: keyingi ${h} savdo kuni uchun model oralig'i (80%) va o'sish ehtimoli`}>
        <div className="overflow-x-auto -mx-4">
          <table className="w-full text-sm">
            <thead className="text-xs text-muted text-left">
              <tr className="border-b border-border">
                <th className="px-4 py-2">#</th>
                <th className="px-2 py-2">Aksiya</th>
                <th className="px-2 py-2">Umumiy ball</th>
                <th className="px-2 py-2 hidden lg:table-cell">Likvidlik</th>
                <th className="px-2 py-2 hidden lg:table-cell">Trend</th>
                <th className="px-2 py-2 hidden lg:table-cell">Barqarorlik</th>
                <th className="px-2 py-2 hidden lg:table-cell">Tushishga chid.</th>
                <th className="px-2 py-2 text-right whitespace-nowrap">1 oy</th>
                <th className="px-2 py-2 text-right whitespace-nowrap">Oraliq ({h} kun)</th>
                <th className="px-2 py-2 text-right whitespace-nowrap">O&apos;sish ehtim.</th>
                <th className="px-4 py-2 text-right whitespace-nowrap">O&apos;tmishdagi aniqlik</th>
              </tr>
            </thead>
            <tbody>
              {rated.map((s, i) => (
                <tr key={s.isin} className="border-b border-border last:border-0 hover:bg-accent-soft">
                  <td className="px-4 py-2 text-muted tabular">{i + 1}</td>
                  <td className="px-2 py-2">
                    <Link href={`/stocks/${s.ticker ?? s.isin}`} className="hover:text-accent">
                      <div className="font-medium">{s.ticker}</div>
                      <div className="text-xs text-muted truncate max-w-[180px]">{stockName(s)}</div>
                    </Link>
                  </td>
                  <td className="px-2 py-2"><ScoreBar value={s.score} /></td>
                  <td className="px-2 py-2 hidden lg:table-cell"><ScoreBar value={s.score_liquidity} /></td>
                  <td className="px-2 py-2 hidden lg:table-cell"><ScoreBar value={s.score_trend} /></td>
                  <td className="px-2 py-2 hidden lg:table-cell"><ScoreBar value={s.score_stability} /></td>
                  <td className="px-2 py-2 hidden lg:table-cell"><ScoreBar value={s.score_drawdown} /></td>
                  <td className="px-2 py-2 text-right"><Change v={s.chg_1m} /></td>
                  <td className="px-2 py-2 text-right tabular whitespace-nowrap text-xs">
                    {s.fc_low != null ? `${price(s.fc_low)} – ${price(s.fc_high)}` : "—"}
                  </td>
                  <td className="px-2 py-2 text-right tabular">
                    {pct(s.fc_prob_up, 0, false)}{" "}
                    {s.fc_prob_up != null && !s.fc_reliable && <Badge tone="warn">ishonchsiz</Badge>}
                  </td>
                  <td className="px-4 py-2 text-right tabular">{pct(s.fc_hit_rate, 0, false)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-muted mt-3">
          Kunlik savdo hajmi past aksiyalarni tez sotish qiyin bo&apos;lishi mumkin — masalan, eng past
          likvidlikdagi aksiyada kuniga atigi {som(Math.min(...rated.map((s) => s.avg_daily_value_30)))} so&apos;mlik savdo bo&apos;ladi.
        </p>
      </Card>
    </>
  );
}

export default function RatingPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <RatingPageContent />
    </Suspense>
  );
}
