import { Suspense } from "react";
import { PageSkeleton } from "@/components/skeleton";
import Link from "next/link";
import { DailyValueChart } from "@/components/charts";
import { Card, Change, ErrorView, Notice, PageTitle, Stat } from "@/components/ui";
import { api, type Overview, type Stock } from "@/lib/api";
import { num, pct, price, som, stockName } from "@/lib/format";

function StartHere() {
  const steps = [
    { n: 1, href: "/learn", t: "Asoslarni o'qing", d: "Aksiya nima, qanday daromad beradi va qanday xavflari bor — 5 daqiqada." },
    { n: 2, href: "/stocks", t: "Aksiyani tanlab ko'ring", d: "Har bir aksiya sahifasida xavf, sotish osonligi va dividend oddiy so'zlar bilan." },
    { n: 3, href: "/signals", t: "Qachon olish va sotishni bilib oling", d: "Pulni qayerga qo'yish, sotib olish va sotish qoidalari hamda hozir ularga mos aksiyalar." },
    { n: 4, href: "/watchlist", t: "Kuzatib boring", d: "Qiziqqan aksiyalaringizni kuzatuvga qo'shing va narxini kuzating." },
  ];
  return (
    <section className="card p-4 mb-5">
      <h2 className="font-semibold">Treydingni bilmasangiz — shu yerdan boshlang</h2>
      <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 mt-3">
        {steps.map((x) => (
          <Link key={x.n} href={x.href} className="rounded-lg border border-border p-3 hover:bg-accent-soft">
            <div className="flex items-center gap-2">
              <span className="grid place-items-center w-6 h-6 rounded-full bg-accent text-white text-xs">{x.n}</span>
              <span className="font-medium">{x.t}</span>
            </div>
            <p className="text-sm text-muted mt-1.5">{x.d}</p>
          </Link>
        ))}
      </div>
      <p className="text-xs text-muted mt-3">
        Eslatma: yo&apos;qotishga tayyor bo&apos;lmagan pulni aksiyaga qo&apos;ymang. Bu sayt maslahat bermaydi — faqat
        ma&apos;lumotni tushunarli qiladi.
      </p>
    </section>
  );
}

function MoverList({ items }: { items: Stock[] }) {
  if (!items.length) return <p className="text-sm text-muted">Ma&apos;lumot yo&apos;q</p>;
  return (
    <ul className="divide-y divide-border">
      {items.map((s) => (
        <li key={s.isin} className="flex items-center justify-between py-2 text-sm">
          <Link href={`/stocks/${s.ticker ?? s.isin}`} className="hover:text-accent">
            <span className="font-medium">{s.ticker}</span>{" "}
            <span className="text-muted">{stockName(s).slice(0, 28)}</span>
          </Link>
          <span className="flex gap-3 tabular">
            <span className="text-muted">{price(s.last_close)}</span>
            <Change v={s.chg_1d} />
          </span>
        </li>
      ))}
    </ul>
  );
}

async function HomeContent() {
  let data: Overview;
  try {
    data = await api<Overview>("/api/overview");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  const { stats, meta } = data;
  return (
    <>
      <PageTitle title="O'zbekiston aksiyalar bozori" meta={meta}>
        Toshkent fond birjasidagi kompaniyalar aksiyalari: narxlar qanday o&apos;zgaryapti, qaysilari ko&apos;p
        sotib olinyapti va ular qanchalik xavfli — oddiy tilda.
      </PageTitle>

      <StartHere />

      {stats.sessions_in_db < 60 && (
        <div className="mb-5">
          <Notice>
            Bazada hozircha faqat {stats.sessions_in_db} ta savdo kuni bor. Yillik ko&apos;rsatkichlar,
            volatillik va bashorat to&apos;liq tarix yuklangandan keyin (<code>uzma backfill</code>) ishonchli bo&apos;ladi.
          </Notice>
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-5">
        <Stat label="Oxirgi kunda jami savdo" value={`${som(stats.last_session_value)} so'm`}
          hint="Bir kunda barcha aksiyalar qanchaga sotib olingan" />
        <Stat label="Bitimlar (sotish-sotib olishlar) soni" value={num(stats.last_session_trades)} hint="Oxirgi savdo kunida" />
        <Stat label="Kompaniya aksiyalari" value={num(stats.stocks)} hint="Bazadagi savdo qilingan aksiyalar" />
        <Stat label="Oson sotiladiganlar" value={num(stats.liquid_stocks)}
          hint="Oxirgi 30 kunning kamida yarmida savdo bo'lgan aksiyalar. Qolganlarini sotish qiyin bo'lishi mumkin" />
      </div>

      <Card title="Har kuni bozorda qancha pul aylangan (so'm)" note="Baland ustun — o'sha kuni aksiyalar ko'p sotib olingan" className="mb-5">
        <DailyValueChart data={data.daily} />
      </Card>

      <div className="grid md:grid-cols-2 gap-5 mb-5">
        <Card title="Oxirgi kunda eng ko'p qimmatlaganlar" note="Faqat oson sotiladigan aksiyalar, oldingi savdo kuniga nisbatan. Bir kunlik o'zgarish tasodif bo'lishi mumkin">
          <MoverList items={data.gainers} />
        </Card>
        <Card title="Oxirgi kunda eng ko'p arzonlaganlar" note="Faqat oson sotiladigan aksiyalar, oldingi savdo kuniga nisbatan">
          <MoverList items={data.losers} />
        </Card>
      </div>

      <Card title="Eng ko'p savdo qilinadigan 20 ta aksiya" note="Bular eng oson sotib olinadigan va sotiladigan aksiyalar. Nomini bosing — oddiy tilda xulosa chiqadi">
        <div className="overflow-x-auto -mx-4">
          <table className="w-full text-sm">
            <thead className="text-xs text-muted text-left">
              <tr className="border-b border-border">
                <th className="px-4 py-2">#</th>
                <th className="px-2 py-2">Aksiya</th>
                <th className="px-2 py-2 text-right">Narx</th>
                <th className="px-2 py-2 text-right">1 kun</th>
                <th className="px-2 py-2 text-right">1 oy</th>
                <th className="px-2 py-2 text-right">Kunlik savdo</th>
                <th className="px-4 py-2 text-right" title="Oxirgi 30 kunning necha foizida savdo bo'lgan">Savdo bo&apos;lgan kunlar</th>
              </tr>
            </thead>
            <tbody>
              {data.top.map((s, i) => (
                <tr key={s.isin} className="border-b border-border last:border-0 hover:bg-accent-soft">
                  <td className="px-4 py-2 text-muted tabular">{i + 1}</td>
                  <td className="px-2 py-2">
                    <Link href={`/stocks/${s.ticker ?? s.isin}`} className="hover:text-accent">
                      <span className="font-medium">{s.ticker}</span>
                      <span className="text-muted ml-2 hidden sm:inline">{stockName(s).slice(0, 34)}</span>
                    </Link>
                  </td>
                  <td className="px-2 py-2 text-right tabular">{price(s.last_close)}</td>
                  <td className="px-2 py-2 text-right"><Change v={s.chg_1d} /></td>
                  <td className="px-2 py-2 text-right"><Change v={s.chg_1m} /></td>
                  <td className="px-2 py-2 text-right tabular">{som(s.avg_daily_value_30)}</td>
                  <td className="px-4 py-2 text-right tabular">{pct(s.traded_share_30, 0, false)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}

export default function Home() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <HomeContent />
    </Suspense>
  );
}
