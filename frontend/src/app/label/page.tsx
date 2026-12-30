import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/skeleton";
import { CATEGORY_UZ, NewsCard } from "@/components/news";
import { Card, ErrorView, Notice, PageTitle } from "@/components/ui";
import { api, type LabelQueue } from "@/lib/api";
import { saveLabel } from "./actions";

export const metadata: Metadata = { title: "Yangiliklarni belgilash" };

async function LabelContent() {
  let data: LabelQueue;
  try {
    data = await api<LabelQueue>("/api/news/label-queue?limit=15");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  const sel = "rounded-md border border-border bg-surface px-2 py-1 text-sm";
  const left = Math.max(0, data.min_labels - data.labeled);
  return (
    <>
      <PageTitle title="Belgilash (ML'ni o'rgatish)">
        Tizim eng ishonchsiz bo&apos;lgan yangiliklarni birinchi ko&apos;rsatadi. Har bir belgi
        klassifikatorni yaxshilaydi.
      </PageTitle>
      <Notice tone="info">
        Belgilangan: <strong>{data.labeled}</strong>.{" "}
        {left > 0 ? <>Birinchi ML model uchun yana <strong>{left}</strong> ta kerak.</> :
          <>ML model har 100 ta yangi belgidan keyin kechasi qayta o&apos;qitiladi (yangisi yomon bo&apos;lsa almashtirilmaydi).</>}
      </Notice>
      <div className="space-y-4 mt-4">
        {data.items.length === 0 && <p className="text-sm text-muted">Belgilanmagan yangilik qolmadi.</p>}
        {data.items.map((n) => (
          <Card key={n.id}>
            <NewsCard n={n} />
            <form action={saveLabel} className="flex flex-wrap items-center gap-2 mt-2 text-sm">
              <input type="hidden" name="id" value={n.id} />
              <button name="verdict" value="correct" className="rounded-md border border-border px-3 py-1 hover:bg-accent-soft">
                ✓ Tahlil to&apos;g&apos;ri
              </button>
              <span className="text-muted">yoki tuzating:</span>
              <select name="relevant" defaultValue={n.analysis.relevant ? "1" : "0"} className={sel}>
                <option value="1">Bozorga oid</option><option value="0">Aloqasiz</option>
              </select>
              <select name="category" defaultValue={n.analysis.category} className={sel}>
                {Object.entries(CATEGORY_UZ).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <select name="impact" defaultValue={n.analysis.impact} className={sel}>
                <option value="ijobiy">ijobiy</option><option value="salbiy">salbiy</option>
                <option value="neytral">neytral</option>
              </select>
              <select name="importance" defaultValue={String(n.analysis.importance)} className={sel}>
                {[1, 2, 3, 4, 5].map((i) => <option key={i} value={i}>muhimlik {i}</option>)}
              </select>
              <button name="verdict" value="save" className="rounded-md bg-accent px-3 py-1 text-white">Saqlash</button>
            </form>
          </Card>
        ))}
      </div>
    </>
  );
}

export default function LabelPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <LabelContent />
    </Suspense>
  );
}
