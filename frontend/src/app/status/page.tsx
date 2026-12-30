import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/skeleton";
import { Card, ErrorView, PageTitle } from "@/components/ui";
import { api, type StatusResponse } from "@/lib/api";

export const metadata: Metadata = { title: "Ma'lumot holati" };

async function StatusPageContent() {
  let data: StatusResponse;
  try {
    data = await api<StatusResponse>("/api/status");
  } catch (e) {
    return <ErrorView error={e} />;
  }
  return (
    <>
      <PageTitle title="Ma'lumot holati">Oxirgi yuklashlar (vaqtlar UTC) va xatolar.</PageTitle>
      <Card title="Yuklashlar" className="mb-5">
        <div className="overflow-x-auto -mx-4">
          <table className="w-full text-sm">
            <thead className="text-xs text-muted text-left">
              <tr className="border-b border-border">
                <th className="px-4 py-2">Manba</th><th className="px-2 py-2">Holat</th>
                <th className="px-2 py-2 text-right">Soni</th><th className="px-2 py-2">Oxirgi</th>
                <th className="px-4 py-2">Sanalar</th>
              </tr>
            </thead>
            <tbody>
              {data.runs.map((r) => (
                <tr key={r.endpoint + r.status} className="border-b border-border last:border-0">
                  <td className="px-4 py-2 font-mono text-xs">{r.endpoint}</td>
                  <td className={`px-2 py-2 ${r.status === "ok" ? "text-up" : "text-down"}`}>{r.status}</td>
                  <td className="px-2 py-2 text-right tabular">{r.count}</td>
                  <td className="px-2 py-2 tabular text-xs">{r.last?.replace("T", " ").slice(0, 16)}</td>
                  <td className="px-4 py-2 tabular text-xs">{r.date_from ? `${r.date_from} … ${r.date_to}` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="Oxirgi xatolar">
        {data.errors.length === 0 ? <p className="text-sm text-muted">Xato yo&apos;q</p> : (
          <ul className="text-xs space-y-2">
            {data.errors.map((e, i) => (
              <li key={i}><span className="text-muted">{e.at} · {e.endpoint} · {e.date}</span><br />{e.error}</li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}

export default function StatusPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <StatusPageContent />
    </Suspense>
  );
}
