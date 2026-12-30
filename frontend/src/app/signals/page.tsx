import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/skeleton";
import { Card, Change, ErrorView, Notice, PageTitle } from "@/components/ui";
import { api, type Stock, type StocksResponse } from "@/lib/api";
import { pct, price, stockName } from "@/lib/format";
import { easeOfSale, riskLevel } from "@/lib/plain";
import { evaluate, MIN_CHECKS, type Verdict } from "@/lib/signals";

export const metadata: Metadata = { title: "Qachon olish va sotish" };

type Row = { s: Stock; v: Verdict };

function StockHead({ s }: { s: Stock }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0">
        <Link href={`/stocks/${s.ticker ?? s.isin}`} className="font-semibold text-accent text-lg">{s.ticker}</Link>
        <div className="text-xs text-muted truncate">{stockName(s)}</div>
      </div>
      <div className="text-right text-sm">
        <div className="tabular font-semibold">{price(s.last_close)} so&apos;m</div>
        <div className="text-xs">1 yil: <Change v={s.chg_1y} digits={0} /></div>
      </div>
    </div>
  );
}

function BuyCard({ s, v }: Row) {
  return (
    <section className="card p-4">
      <StockHead s={s} />
      <p className="text-xs text-muted mt-2">
        {v.passed} / {v.checks.length} shart bajarilgan · Xavf: {riskLevel(s).label.toLowerCase()} · Sotish: {easeOfSale(s).label.toLowerCase()}
      </p>
      <ul className="mt-2 space-y-1 text-sm">
        {v.checks.map((c) => (
          <li key={c.key} className="flex gap-2">
            <span className={c.ok ? "text-up" : "text-down"} aria-label={c.ok ? "bajarilgan" : "bajarilmagan"}>{c.ok ? "✓" : "✗"}</span>
            <span>{c.label} <span className="text-muted">— {c.detail}</span></span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ReasonList({ rows, tone }: { rows: Row[]; tone: "warn" | "down" }) {
  return (
    <ul className="divide-y divide-border">
      {rows.map(({ s, v }) => (
        <li key={s.isin} className="py-3">
          <StockHead s={s} />
          <ul className="mt-1.5 text-sm space-y-0.5">
            {v.reasons.map((r) => (
              <li key={r} className="flex gap-2">
                <span className={tone === "down" ? "text-down" : "text-warn-fg"}>•</span><span>{r}</span>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}

function Rules({ items }: { items: string[] }) {
  return (
    <ol className="list-decimal pl-5 space-y-1.5 text-sm leading-relaxed">
      {items.map((r) => <li key={r}>{r}</li>)}
    </ol>
  );
}

async function SignalsContent() {
  let data: StocksResponse;
  try {
    data = await api<StocksResponse>("/api/stocks");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  const policy = data.meta.macro?.policy_rate ?? null;
  const inflation = data.meta.macro?.inflation ?? null;
  const rows = data.stocks.map((s) => ({ s, v: evaluate(s, policy) }));
  const by = (g: Verdict["group"]) => rows.filter((r) => r.v.group === g);
  const buy = by("buy").sort((a, b) => b.v.passed - a.v.passed || b.s.avg_daily_value_30 - a.s.avg_daily_value_30);
  const wait = by("wait");
  const sell = by("sell").sort((a, b) => b.v.reasons.length - a.v.reasons.length);
  const liquid = rows.filter((r) => r.v.group !== "skip").length;

  return (
    <>
      <PageTitle title="Qachon sotib olish va qachon sotish" meta={data.meta}>
        Pulni qayerga qo&apos;yish, aksiyani qachon sotib olish va qachon sotish haqida oddiy qoidalar — va
        hozir qaysi aksiyalar bu qoidalarga mos kelishi.
      </PageTitle>

      <div className="mb-5">
        <Notice>
          <strong>Muhim:</strong> bu ro&apos;yxatlar oddiy qoidalar asosida avtomatik tuziladi. Bu &quot;sotib oling&quot;
          yoki &quot;soting&quot; degan buyruq emas va qoidalar o&apos;tmishda sinalmagan. Narxni oldindan hech kim aniq
          bilmaydi. Har bir aksiyaning sahifasini o&apos;qing va qaror qabul qilishdan oldin litsenziyali broker yoki
          maslahatchi bilan gaplashing.
        </Notice>
      </div>

      <Card title="1. Pulni qayerga qo'yish mumkin" className="mb-5"
        note="Umumiy tartib — har kimning vaziyati har xil. Yuqoridagisini bajarmasdan pastdagisiga o'tmang.">
        <ol className="space-y-3 text-sm leading-relaxed">
          <li>
            <strong>Avval — zaxira pul.</strong> 3–6 oylik xarajatingizni bank omonatida yoki kartada saqlang. Bu
            pul aksiyaga qo&apos;yilmaydi: kutilmagan holatda aksiyani zarariga sotishga majbur bo&apos;lmaysiz.
          </li>
          <li>
            <strong>Qimmat qarzlarni yoping.</strong> Kredit foizi aksiya beradigan o&apos;rtacha daromaddan yuqori
            bo&apos;lsa, qarzni yopish — kafolatlangan &quot;daromad&quot;.
          </li>
          <li>
            <strong>Bank omonati — xavfsiz variant.</strong> Markaziy bank stavkasi hozir {pct(policy, 0, false)}
            {inflation != null && <>, inflyatsiya {pct(inflation, 0, false)}</>}. Omonat foizi shunga yaqin va
            oldindan ma&apos;lum. Aksiya bundan ko&apos;p berishi ham, zarar keltirishi ham mumkin.
          </li>
          <li>
            <strong>Aksiyalar — faqat ortiqcha pul bilan.</strong> 2–3 yil kerak bo&apos;lmaydigan va
            yo&apos;qotsangiz ham hayotingizga ta&apos;sir qilmaydigan pulni qo&apos;ying. Hammasini bitta aksiyaga
            emas, kamida 4–5 ta turli kompaniyaga bo&apos;ling. Oson sotiladigan va foyda qilayotgan kompaniyalarni
            tanlang.
          </li>
        </ol>
      </Card>

      <h2 className="text-lg font-semibold mb-3">2. Qachon sotib olish mumkin</h2>
      <Card title="Sotib olishdan oldin tekshiring" className="mb-4">
        <Rules items={[
          "Kompaniya foyda qilyaptimi va foydasi tushmayaptimi? Zarar ko'rayotgan kompaniyadan uzoqroq turing.",
          "Kerak bo'lsa tez sota olasizmi? Har kuni savdo bo'ladigan aksiyani tanlang.",
          "Narx yaqinda juda tez o'sib ketmaganmi? Hamma sotib olayotganda qimmatga olib qolish oson.",
          "Narx tushish yo'lida emasmi? Tushayotgan aksiyani \"arzonlashdi\" deb olish xavfli — tushish to'xtashini kuting.",
          "Pulni birdaniga emas, bir necha oy davomida bo'lib-bo'lib kiriting — shunda noto'g'ri paytda hammasini qimmatga olib qolmaysiz.",
        ]} />
      </Card>
      <p className="text-sm text-muted mb-3">
        Hozir {liquid} ta oson sotiladigan aksiyadan <strong className="text-fg">{buy.length} tasi</strong> quyidagi
        6 ta shartdan kamida {MIN_CHECKS} tasiga mos keladi va kompaniya foyda qilyapti. Bu &quot;eng yaxshilar&quot;
        emas — shunchaki ko&apos;rib chiqish uchun boshlang&apos;ich ro&apos;yxat.
      </p>
      {buy.length ? (
        <div className="grid md:grid-cols-2 gap-4 mb-5">
          {buy.map((r) => <BuyCard key={r.s.isin} {...r} />)}
        </div>
      ) : <p className="text-sm text-muted mb-5">Hozir barcha shartlarga mos aksiya yo&apos;q.</p>}

      {wait.length > 0 && (
        <Card title="Yaxshi kompaniya, lekin hozir shoshilmang" className="mb-6"
          note="Kompaniya foyda qilyapti, lekin narx hozir noqulay holatda.">
          <ReasonList rows={wait} tone="warn" />
        </Card>
      )}

      <div className="mb-6">
        <Notice tone="info">
          Qaysi tanlash qoidalari O&apos;zbekiston bozorida o&apos;tmishda haqiqatan ishlaganini{" "}
          <Link href="/strategies" className="text-accent hover:underline">Strategiyalar sinovi</Link> sahifasida
          ko&apos;ring: u yerda har bir qoida bozor va tasodifiy tanlov bilan solishtirilgan.
        </Notice>
      </div>

      <h2 className="text-lg font-semibold mb-3">3. Qachon sotish kerak</h2>
      <Card title="Sotishni o'ylab ko'rish kerak bo'lgan holatlar" className="mb-4">
        <Rules items={[
          "Siz sotib olgan sabab yo'qoldi: kompaniya zarar ko'ra boshladi, foydasi keskin tushdi yoki dividendni to'xtatdi.",
          "Narx uzoq vaqt davomida tushmoqda va to'xtamayapti. Oldindan chegara qo'ying: masalan, sotib olgan narxdan 20–25% tushsa — qayta o'ylab ko'raman.",
          "Narx juda tez o'sib ketdi va bu aksiya portfelingizning katta qismiga aylandi — bir qismini sotib, pulni boshqa joyga bo'lish mumkin.",
          "Pul sizga yaqin orada kerak bo'ladi — narx tushib qolishini kutmasdan oldinroq soting.",
          "Bir kunlik tushish sababli vahima bilan sotmang: bu bozorda narx kunlik ko'p sakraydi.",
        ]} />
      </Card>
      {sell.length > 0 ? (
        <Card title="Hozir ogohlantiruvchi belgisi bor aksiyalar" className="mb-5"
          note="Agar shu aksiyalardan sizda bo'lsa, sababini o'qib, o'ylab ko'ring. Sotib olmoqchi bo'lsangiz — ehtiyot bo'ling.">
          <ReasonList rows={sell} tone="down" />
        </Card>
      ) : <p className="text-sm text-muted mb-5">Hozir ogohlantiruvchi belgisi bor aksiya yo&apos;q.</p>}

      <Card title="Bu ro'yxatlar qanday tuziladi">
        <ul className="text-sm space-y-1.5 list-disc pl-5 text-muted leading-relaxed">
          <li>Faqat oxirgi 30 kunning kamida yarmida savdo bo&apos;lgan aksiyalar ko&apos;riladi.</li>
          <li>Foyda, ROE va dividend — kompaniyalarning oxirgi yillik hisobotidan (openinfo.uz). Hisobot eski yoki shubhali bo&apos;lsa, aksiya &quot;sotib olish&quot; ro&apos;yxatiga kirmaydi.</li>
          <li>P/E va P/B (aksiya arzon yoki qimmatligi) ishlatilmaydi: kompaniyalarning bozor qiymati hali tekshirilmagan.</li>
          <li>Yangiliklar, kompaniya rahbariyati va iqtisodiy voqealar hisobga olinmaydi.</li>
          <li>
            Narx yo&apos;nalishini taxmin qilish usullari o&apos;tmishda qanchalik ishlaganini{" "}
            <Link href="/recommendations" className="text-accent hover:underline">&quot;Nimaga e&apos;tibor berish&quot;</Link>{" "}
            sahifasida ko&apos;ring.
          </li>
        </ul>
      </Card>
    </>
  );
}

export default function SignalsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <SignalsContent />
    </Suspense>
  );
}
