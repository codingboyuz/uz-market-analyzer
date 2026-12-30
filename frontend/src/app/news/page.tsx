import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/skeleton";
import { AutoNote, CATEGORY_UZ, NewsCard } from "@/components/news";
import { Card, ErrorView, Notice, PageTitle } from "@/components/ui";
import { api, type NewsResponse } from "@/lib/api";

export const metadata: Metadata = { title: "Yangiliklar" };

type SP = Promise<{ [k: string]: string | string[] | undefined }>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

async function NewsContent({ searchParams }: { searchParams: SP }) {
  const sp = await searchParams;
  const f = {
    category: one(sp.category), impact: one(sp.impact), min_importance: one(sp.min_importance),
    source: one(sp.source), all: one(sp.all),
  };
  const q = new URLSearchParams({ limit: "100" });
  for (const [k, v] of Object.entries(f)) if (v) q.set(k, k === "all" ? "true" : v);
  let data: NewsResponse;
  try {
    data = await api<NewsResponse>(`/api/news?${q}`);
  } catch (e) {
    return <ErrorView error={e} />;
  }
  const sel = "rounded-md border border-border bg-surface px-2 py-1.5 text-sm";
  return (
    <>
      <PageTitle title="Yangiliklar">
        openinfo.uz rasmiy faktlari, birja yangiliklari va iqtisodiy nashrlar — kompaniyalarga avtomatik
        bog&apos;langan va tasniflangan. Faqat sarlavha, qisqa parcha va asl manbaga havola saqlanadi.
      </PageTitle>
      <Notice tone="info">
        <strong>Bu nima degani?</strong> <em>Ta&apos;sir</em> — yangilik aksiya egasi uchun ijobiy, salbiy yoki
        neytral bo&apos;lishi mumkinligi haqidagi avtomatik baho. <em>Muhimlik</em> (1–5) — narxga ta&apos;sir
        qilish ehtimoli. Belgilar (qoidalar / ML / LLM) bahoni qaysi usul berganini ko&apos;rsatadi. Rasmiy
        faktlar turi bo&apos;yicha aniq tasniflanadi, boshqa yangiliklarda xato bo&apos;lishi mumkin.
      </Notice>
      <form className="flex flex-wrap gap-2 items-end my-4 text-sm" method="get">
        <select name="category" defaultValue={f.category} className={sel}>
          <option value="">Barcha kategoriyalar</option>
          {Object.entries(CATEGORY_UZ).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select name="impact" defaultValue={f.impact} className={sel}>
          <option value="">Har qanday ta&apos;sir</option>
          <option value="ijobiy">Ijobiy</option><option value="salbiy">Salbiy</option>
          <option value="neytral">Neytral</option>
        </select>
        <select name="min_importance" defaultValue={f.min_importance} className={sel}>
          <option value="">Muhimlik: barchasi</option>
          {[2, 3, 4, 5].map((i) => <option key={i} value={i}>≥ {i}</option>)}
        </select>
        <select name="source" defaultValue={f.source} className={sel}>
          <option value="">Barcha manbalar</option>
          {data.sources.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
        </select>
        <label className="flex items-center gap-1.5 text-muted">
          <input type="checkbox" name="all" value="1" defaultChecked={!!f.all} /> bozorga aloqasizlar ham
        </label>
        <button className="rounded-md bg-accent px-3 py-1.5 text-white">Ko&apos;rsatish</button>
      </form>
      <Card title={`Topildi: ${data.total}`} note="Oxirgi 14 kun · vaqt Toshkent bo'yicha">
        {data.items.length === 0 ? <p className="text-sm text-muted">Yangilik yo&apos;q</p> :
          data.items.map((n) => <NewsCard key={n.id} n={n} />)}
        <div className="mt-3"><AutoNote /></div>
      </Card>
      <Card title="Manbalar holati" className="mt-5" note="3 marta ketma-ket xatodan keyin manba avtomatik o'chiriladi">
        <ul className="text-xs grid sm:grid-cols-2 gap-1">
          {data.sources.map((s) => (
            <li key={s.key}>
              <span className={s.active ? "text-up" : "text-down"}>●</span> {s.name} — {s.items} ta
              {!s.allow_llm && " · LLM'ga yuborilmaydi (sayt taqiqlagan)"}
              {s.disabled_reason && <span className="text-down"> · {s.disabled_reason}</span>}
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

export default function NewsPage({ searchParams }: { searchParams: SP }) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <NewsContent searchParams={searchParams} />
    </Suspense>
  );
}
