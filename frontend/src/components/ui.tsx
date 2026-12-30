import type { ReactNode } from "react";
import { ApiError, type Meta } from "@/lib/api";
import { changeClass, pct } from "@/lib/format";

export function PageTitle({ title, meta, children }: { title: string; meta?: Meta; children?: ReactNode }) {
  return (
    <div className="mb-5">
      <h1 className="text-2xl font-semibold">{title}</h1>
      {children && <p className="text-sm text-muted mt-1 max-w-3xl">{children}</p>}
      {meta && (
        <p className="text-xs text-muted mt-2">
          Ma&apos;lumot sanasi: <strong className="text-fg">{meta.as_of ?? "—"}</strong> · Manba: {meta.source}
        </p>
      )}
    </div>
  );
}

export function Card({ title, note, children, className = "" }: {
  title?: string; note?: string; children: ReactNode; className?: string;
}) {
  return (
    <section className={`card p-4 ${className}`}>
      {title && <h2 className="font-semibold">{title}</h2>}
      {note && <p className="text-xs text-muted mt-0.5 mb-3">{note}</p>}
      {!note && title && <div className="mb-3" />}
      {children}
    </section>
  );
}

export function Stat({ label, value, hint, valueClass = "" }: {
  label: string; value: ReactNode; hint?: string; valueClass?: string;
}) {
  return (
    <div className="card p-4">
      <div className="text-xs text-muted">{label}</div>
      <div className={`text-xl font-semibold tabular mt-1 ${valueClass}`}>{value}</div>
      {hint && <div className="text-xs text-muted mt-1 leading-snug">{hint}</div>}
    </div>
  );
}

export function Change({ v, digits = 1 }: { v: number | null | undefined; digits?: number }) {
  return <span className={`tabular ${changeClass(v)}`}>{pct(v, digits)}</span>;
}

export function Notice({ children, tone = "warn" }: { children: ReactNode; tone?: "warn" | "info" }) {
  const cls = tone === "warn" ? "bg-warn-bg text-warn-fg" : "bg-accent-soft text-fg";
  return <div className={`rounded-lg px-4 py-3 text-sm leading-relaxed ${cls}`}>{children}</div>;
}

export function Badge({ children, tone = "muted" }: { children: ReactNode; tone?: "muted" | "warn" | "ok" }) {
  const cls = {
    muted: "bg-border text-muted",
    warn: "bg-warn-bg text-warn-fg",
    ok: "bg-accent-soft text-accent",
  }[tone];
  return <span className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium ${cls}`}>{children}</span>;
}

export function ErrorView({ error }: { error: unknown }) {
  const msg = error instanceof ApiError ? error.message : "Kutilmagan xato";
  return (
    <div className="card p-6">
      <h1 className="text-lg font-semibold">Ma&apos;lumot olinmadi</h1>
      <p className="text-sm text-muted mt-2">{msg}</p>
    </div>
  );
}
