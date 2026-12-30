"use client";

import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EVENT_KIND } from "@/components/events";
import type { Breadth, Bar as PriceBar, DailyPoint, Forecast, MomentumPeriod, StockEvent, StratPeriod } from "@/lib/api";
import { price, som } from "@/lib/format";

const AXIS = { fontSize: 11, fill: "var(--muted)" };
const TOOLTIP = {
  contentStyle: {
    background: "var(--surface)",
    border: "1px solid var(--border)",
    borderRadius: 8,
    fontSize: 12,
    color: "var(--fg)",
  },
  labelStyle: { color: "var(--muted)" },
};
const shortDate = (d: string) => `${d.slice(8, 10)}.${d.slice(5, 7)}`;
// Ma'lumot bir necha yilni qamrasa "kun.oy" chalkash — "oy.yil" (masalan 05.26)
function dateTick(dates: string[]) {
  const multiYear = dates.length > 1 && dates[0].slice(0, 4) !== dates[dates.length - 1].slice(0, 4);
  return multiYear ? (d: string) => `${d.slice(5, 7)}.${d.slice(2, 4)}` : (d: string) => `${d.slice(8, 10)}.${d.slice(5, 7)}`;
}

export function DailyValueChart({ data }: { data: DailyPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height={240} initialDimension={{ width: 800, height: 240 }}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
        <XAxis dataKey="date" tickFormatter={dateTick(data.map((d) => d.date))} tick={AXIS} minTickGap={24} />
        <YAxis tickFormatter={(v) => som(v)} tick={AXIS} width={64} />
        <Tooltip {...TOOLTIP} formatter={(v) => [`${som(Number(v))} so'm`, "Savdo hajmi"]} />
        <Bar dataKey="value" fill="var(--accent)" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

function sma(values: (number | null)[], n: number): (number | null)[] {
  return values.map((_, i) => {
    if (i + 1 < n) return null;
    const w = values.slice(i + 1 - n, i + 1);
    return w.every((x) => x != null) ? (w as number[]).reduce((a, b) => a + b, 0) / n : null;
  });
}

type EvPoint = { evt: number; evtColor: string; evtText: string };

// Hodisa savdo bo'lmagan kunga tushsa: keyingi savdo kuniga (bozor shu kuni reaksiya qiladi)
function attachEvents(dates: string[], closes: (number | null)[], events: StockEvent[]): Map<number, EvPoint> {
  const out = new Map<number, EvPoint>();
  const groups = new Map<number, StockEvent[]>();
  let j = 0;
  for (const e of [...events].sort((a, b) => a.date.localeCompare(b.date))) {
    while (j < dates.length && dates[j] < e.date) j++;
    if (j >= dates.length) break;
    groups.set(j, [...(groups.get(j) ?? []), e]);
  }
  for (const [i, evs] of groups) {
    const top = evs.reduce((a, b) => (b.importance > a.importance ? b : a));
    const text = evs.map((e) => `${EVENT_KIND[e.kind].label}${e.date !== dates[i] ? ` (${e.date})` : ""}: ${e.title}`).join("\n");
    if (closes[i] != null) out.set(i, { evt: closes[i] as number, evtColor: EVENT_KIND[top.kind].color, evtText: text });
  }
  return out;
}

function EventDot(props: { cx?: number; cy?: number; payload?: { evtColor?: string } }) {
  const { cx, cy, payload } = props;
  if (cx == null || cy == null || !payload?.evtColor) return null;
  return <circle cx={cx} cy={cy} r={5} fill={payload.evtColor} stroke="var(--surface)" strokeWidth={1.5} />;
}

export function PriceChart({ bars, events = [] }: { bars: PriceBar[]; events?: StockEvent[] }) {
  // Narx chizig'i faqat savdo bo'lgan kunlar bo'yicha (bo'sh kunlar to'ldirilmaydi)
  const traded = bars.filter((b) => b.traded && b.close != null);
  const closes = traded.map((b) => b.close);
  const s20 = sma(closes, 20);
  const s50 = sma(closes, 50);
  const ev = attachEvents(traded.map((b) => b.date), closes, events);
  const data = traded.map((b, i) => ({
    date: b.date, close: b.close, sma20: s20[i], sma50: s50[i], value: b.value, ...(ev.get(i) ?? {}),
  }));
  return (
    <div>
      <ResponsiveContainer width="100%" height={300} initialDimension={{ width: 800, height: 300 }}>
        <ComposedChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }} syncId="stock">
          <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
          <XAxis dataKey="date" tickFormatter={dateTick(data.map((d) => d.date))} tick={AXIS} minTickGap={32} />
          <YAxis domain={["auto", "auto"]} tickFormatter={(v) => price(v)} tick={AXIS} width={64} />
          <Tooltip {...TOOLTIP} wrapperStyle={{ maxWidth: 360, whiteSpace: "pre-line" }}
            formatter={(v, name, item) => {
              if (name === "evt") return [(item?.payload as { evtText?: string })?.evtText ?? "", "Hodisa"];
              return [price(Number(v)), name === "close" ? "Narx" : String(name).toUpperCase()];
            }} />
          <Line dataKey="close" stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="sma20" stroke="var(--up)" strokeWidth={1} strokeDasharray="4 3" dot={false} isAnimationActive={false} />
          <Line dataKey="sma50" stroke="var(--warn-fg)" strokeWidth={1} strokeDasharray="4 3" dot={false} isAnimationActive={false} />
          {ev.size > 0 && <Scatter dataKey="evt" shape={<EventDot />} isAnimationActive={false} />}
        </ComposedChart>
      </ResponsiveContainer>
      <ResponsiveContainer width="100%" height={110} initialDimension={{ width: 800, height: 110 }}>
        <BarChart data={data} margin={{ top: 4, right: 8, left: 0, bottom: 0 }} syncId="stock">
          <XAxis dataKey="date" hide />
          <YAxis tickFormatter={(v) => som(v)} tick={AXIS} width={64} />
          <Tooltip {...TOOLTIP} formatter={(v) => [`${som(Number(v))} so'm`, "Savdo hajmi"]} />
          <Bar dataKey="value" fill="var(--muted)" opacity={0.5} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function ForecastChart({ bars, forecast }: { bars: PriceBar[]; forecast: Forecast }) {
  const hist = bars.filter((b) => b.traded && b.close != null).slice(-60);
  const data = [
    ...hist.map((b, i) => ({ x: i - hist.length + 1, label: b.date, close: b.close })),
    ...forecast.path.slice(1).map((p) => ({
      x: p.step,
      label: `+${p.step} kun`,
      median: p.median,
      band: [p.low, p.high],
    })),
  ];
  // bog'lovchi nuqta: bugungi narx
  const last = data[hist.length - 1] as Record<string, unknown>;
  if (last) {
    last.median = forecast.last_close;
    last.band = [forecast.last_close, forecast.last_close];
  }
  return (
    <ResponsiveContainer width="100%" height={280} initialDimension={{ width: 800, height: 280 }}>
      <ComposedChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
        <XAxis dataKey="label" tick={AXIS} minTickGap={32}
          tickFormatter={(v: string) => (v.startsWith("+") ? v : shortDate(v))} />
        <YAxis domain={["auto", "auto"]} tickFormatter={(v) => price(v)} tick={AXIS} width={64} />
        <Tooltip {...TOOLTIP}
          formatter={(v, name) => {
            if (Array.isArray(v)) return [`${price(v[0])} – ${price(v[1])}`, "80% oraliq"];
            return [price(Number(v)), name === "close" ? "Haqiqiy narx" : "Median (model)"];
          }} />
        <Area dataKey="band" stroke="none" fill="var(--band)" isAnimationActive={false} />
        <Line dataKey="close" stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line dataKey="median" stroke="var(--accent)" strokeWidth={1.5} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export function ScoreBar({ value }: { value: number | null }) {
  if (value == null) return <span className="text-muted">—</span>;
  return (
    <div className="flex items-center gap-2 min-w-[90px]">
      <div className="h-1.5 flex-1 rounded bg-border overflow-hidden">
        <div className="h-full bg-accent" style={{ width: `${Math.max(2, Math.min(100, value))}%` }} />
      </div>
      <span className="tabular text-xs w-6 text-right">{Math.round(value)}</span>
    </div>
  );
}

const pctTick = (v: number) => `${Math.round(v * 100)}%`;

/** Har oy: o'tgan oy g'oliblari (top-20%) keyingi oyda vs barcha likvid aksiyalar o'rtachasi. */
export function MomentumChart({ periods }: { periods: MomentumPeriod[] }) {
  const data = periods.map((p) => ({ date: p.date, top: p.top_return, market: p.market_return, names: p.top.join(", ") }));
  return (
    <ResponsiveContainer width="100%" height={260} initialDimension={{ width: 800, height: 260 }}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
        <XAxis dataKey="date" tickFormatter={dateTick(data.map((d) => d.date))} tick={AXIS} minTickGap={24} />
        <YAxis tickFormatter={pctTick} tick={AXIS} width={48} />
        <ReferenceLine y={0} stroke="var(--muted)" />
        <Tooltip {...TOOLTIP} wrapperStyle={{ maxWidth: 360 }}
          labelFormatter={(l, items) => {
            const names = (items?.[0]?.payload as { names?: string })?.names;
            return `${l} dan keyingi oy${names ? ` · tanlanganlar: ${names}` : ""}`;
          }}
          formatter={(v, name) => [pctTick(Number(v)), name === "top" ? "O'tgan oy g'oliblari" : "Barcha likvid aksiyalar"]} />
        <Legend formatter={(v) => (v === "top" ? "O'tgan oy g'oliblari (komissiya bilan)" : "Barcha likvid aksiyalar")}
          wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="top" fill="var(--accent)" radius={[2, 2, 0, 0]} />
        <Bar dataKey="market" fill="var(--muted)" opacity={0.6} radius={[2, 2, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Bozor kengligi: likvid aksiyalarning necha foizi o'z 50 kunlik o'rtacha narxidan yuqorida. */
export function BreadthChart({ data }: { data: Breadth["series"] }) {
  return (
    <ResponsiveContainer width="100%" height={220} initialDimension={{ width: 800, height: 220 }}>
      <ComposedChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
        <XAxis dataKey="date" tickFormatter={dateTick(data.map((d) => d.date))} tick={AXIS} minTickGap={32} />
        <YAxis domain={[0, 1]} tickFormatter={pctTick} tick={AXIS} width={48} />
        <ReferenceLine y={0.5} stroke="var(--muted)" strokeDasharray="3 3" />
        <Tooltip {...TOOLTIP} formatter={(v, name) => [pctTick(Number(v)), name === "ma8" ? "8 kunlik o'rtacha" : "Kunlik"]} />
        <Line dataKey="share" stroke="var(--muted)" strokeWidth={1} dot={false} isAnimationActive={false} />
        <Line dataKey="ma8" stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

/** Strategiya va bozor: 1 mln so'm qanday o'sgan bo'lardi (oylik natijalar ko'paytmasi). */
export function StrategyGrowthChart({ periods }: { periods: StratPeriod[] }) {
  const data = periods.reduce<{ date: string; strategy: number; market: number }[]>((acc, p) => {
    const prev = acc[acc.length - 1] ?? { strategy: 1e6, market: 1e6 };
    acc.push({ date: p.date, strategy: prev.strategy * (1 + p.ret), market: prev.market * (1 + p.market) });
    return acc;
  }, []);
  return (
    <ResponsiveContainer width="100%" height={220} initialDimension={{ width: 800, height: 220 }}>
      <ComposedChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
        <XAxis dataKey="date" tickFormatter={dateTick(data.map((d) => d.date))} tick={AXIS} minTickGap={24} />
        <YAxis tickFormatter={(v) => som(v)} tick={AXIS} width={64} scale="log" domain={["auto", "auto"]} />
        <Tooltip {...TOOLTIP} formatter={(v, name) => [`${som(Number(v))} so'm`, name === "strategy" ? "Strategiya" : "Bozor (barcha likvidlar)"]} />
        <Legend formatter={(v) => (v === "strategy" ? "Strategiya (komissiya bilan)" : "Bozor (barcha likvid aksiyalar)")} wrapperStyle={{ fontSize: 12 }} />
        <Line dataKey="strategy" stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line dataKey="market" stroke="var(--muted)" strokeWidth={1.5} dot={false} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}
