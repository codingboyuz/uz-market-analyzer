import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/skeleton";
import { StocksTable } from "@/components/stocks-table";
import { ErrorView, PageTitle } from "@/components/ui";
import { api, type StocksResponse } from "@/lib/api";

export const metadata: Metadata = { title: "Aksiyalar" };

async function StocksPageContent() {
  let data: StocksResponse;
  try {
    data = await api<StocksResponse>("/api/stocks");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  return (
    <>
      <PageTitle title="Aksiyalar" meta={data.meta}>
        Birjadagi barcha aksiyalar. &quot;Oddiy&quot; ko&apos;rinishda har biri uchun xavf va sotish osonligi so&apos;z bilan
        ko&apos;rsatilgan. Aksiya nomini bosing — batafsil va tushunarli xulosa ochiladi. Ustun nomini bosib
        tartiblash mumkin.
      </PageTitle>
      <StocksTable stocks={data.stocks} />
    </>
  );
}

export default function StocksPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <StocksPageContent />
    </Suspense>
  );
}
