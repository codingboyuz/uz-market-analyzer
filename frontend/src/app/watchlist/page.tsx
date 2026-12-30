import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/skeleton";
import { Card, Change, ErrorView, Notice, PageTitle } from "@/components/ui";
import { api, type WatchlistResponse } from "@/lib/api";
import { pct, price, som, stockName } from "@/lib/format";
import { changeWatch } from "./actions";

export const metadata: Metadata = { title: "Kuzatuvim" };

async function WatchlistContent({ searchParams }: { searchParams: Promise<{ err?: string }> }) {
  const { err } = await searchParams;
  let data: WatchlistResponse;
  try {
    data = await api<WatchlistResponse>("/api/watchlist");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  const input = "rounded-md border border-border bg-surface px-3 py-1.5 text-sm";
  return (
    <>
      <PageTitle title="Kuzatuv ro'yxati" meta={data.meta}>
        O&apos;zingiz kuzatayotgan aksiyalar. Bu ro&apos;yxat Telegram bot bilan umumiy: shu kompaniyalarning
        yangi muhim faktlari, dividend e&apos;lonlari va muhim yangiliklari Telegram&apos;ga keladi.
      </PageTitle>

      {!data.telegram_linked && (
        <div className="mb-4">
          <Notice tone="info">
            Telegram ulanmagan: ro&apos;yxat faqat dashboardda saqlanadi. Xabar olish uchun <code>.env</code> da{" "}
            <code>UZMA_TELEGRAM_ADMIN_CHAT_ID</code> ni to&apos;ldiring (README, 4-bosqich).
          </Notice>
        </div>
      )}
      {err && <div className="mb-4"><Notice>{err}</Notice></div>}

      <Card className="mb-5">
        <form action={changeWatch} className="flex flex-wrap items-center gap-2">
          <input type="hidden" name="op" value="add" />
          <input type="hidden" name="back" value="/watchlist" />
          <label htmlFor="wl-key" className="text-sm">Qo&apos;shish:</label>
          <input id="wl-key" name="key" placeholder="HMKB yoki ISIN" maxLength={16} required
            className={`${input} w-44 uppercase`} autoComplete="off" />
          <button type="submit" className="rounded-md bg-accent text-white px-3 py-1.5 text-sm font-medium">
            Kuzatish
          </button>
          <span className="text-xs text-muted">{data.stocks.length} / {data.max}</span>
        </form>
      </Card>

      {data.stocks.length === 0 ? (
        <p className="text-sm text-muted">
          Ro&apos;yxat bo&apos;sh. Ticker yozing yoki <Link href="/stocks" className="text-accent">aksiya
          sahifasida</Link> &quot;Kuzatish&quot; tugmasini bosing.
        </p>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-xs text-muted text-left">
              <tr className="border-b border-border">
                <th className="px-3 py-2">Aksiya</th>
                <th className="px-3 py-2 text-right">Narx</th>
                <th className="px-3 py-2 text-right">1 kun</th>
                <th className="px-3 py-2 text-right">1 oy</th>
                <th className="px-3 py-2 text-right hidden sm:table-cell">Kunlik savdo</th>
                <th className="px-3 py-2 text-right hidden md:table-cell">Dividend</th>
                <th className="px-3 py-2 hidden sm:table-cell">Oxirgi savdo</th>
                <th className="px-3 py-2"><span className="sr-only">Amal</span></th>
              </tr>
            </thead>
            <tbody>
              {data.stocks.map((s) => (
                <tr key={s.isin} className="border-b border-border last:border-0">
                  <td className="px-3 py-2">
                    <Link href={`/stocks/${s.ticker ?? s.isin}`} className="font-medium text-accent">{s.ticker}</Link>
                    <div className="text-xs text-muted">{stockName(s)}</div>
                  </td>
                  <td className="px-3 py-2 text-right tabular">{price(s.last_close)}</td>
                  <td className="px-3 py-2 text-right"><Change v={s.chg_1d} /></td>
                  <td className="px-3 py-2 text-right"><Change v={s.chg_1m} /></td>
                  <td className="px-3 py-2 text-right tabular hidden sm:table-cell">{som(s.avg_daily_value_30)}</td>
                  <td className="px-3 py-2 text-right tabular hidden md:table-cell">{pct(s.dividend_yield, 1, false)}</td>
                  <td className="px-3 py-2 tabular hidden sm:table-cell">
                    {s.last_trade_date}
                    {s.days_since_trade > 7 && <span className="text-xs text-muted"> ({s.days_since_trade} kun)</span>}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <form action={changeWatch}>
                      <input type="hidden" name="op" value="remove" />
                      <input type="hidden" name="key" value={s.isin} />
                      <input type="hidden" name="back" value="/watchlist" />
                      <button type="submit" className="text-xs text-muted hover:text-fg underline"
                        aria-label={`${s.ticker} ni ro'yxatdan olib tashlash`}>
                        Olib tashlash
                      </button>
                    </form>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export default function WatchlistPage({ searchParams }: { searchParams: Promise<{ err?: string }> }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <WatchlistContent searchParams={searchParams} />
    </Suspense>
  );
}
