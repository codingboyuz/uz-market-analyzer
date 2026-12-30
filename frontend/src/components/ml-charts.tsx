"use client";

import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { EquityPoint, MlHorizon } from "@/lib/api";
import { pct } from "@/lib/format";
import { SERIES } from "@/lib/ml";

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
  itemStyle: { color: "var(--fg)" },
};
const LEGEND = { wrapperStyle: { fontSize: 12, color: "var(--muted)", paddingTop: 8 } };


export function EquityChart({ data }: { data: EquityPoint[] }) {
  // 1 so'm boshlang'ich kapital -> foiz o'zgarish sifatida ko'rsatamiz
  const rows = data.map((d) => ({
    date: d.date,
    model: d.model - 1,
    buyhold: d.buyhold - 1,
    momentum: d.momentum - 1,
    random: d.random - 1,
  }));
  return (
    <ResponsiveContainer width="100%" height={300} initialDimension={{ width: 800, height: 300 }}>
      <LineChart data={rows} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
        <XAxis dataKey="date" tick={AXIS} minTickGap={40} tickFormatter={(v: string) => v.slice(0, 7)} />
        <YAxis tick={AXIS} width={56} tickFormatter={(v) => pct(Number(v), 0)} />
        <ReferenceLine y={0} stroke="var(--border)" />
        <Tooltip {...TOOLTIP}
          formatter={(v, name) => [pct(Number(v), 1), SERIES[name as keyof typeof SERIES]?.name ?? name]} />
        <Legend {...LEGEND} formatter={(v) => SERIES[v as keyof typeof SERIES]?.name ?? v} />
        {(["model", "buyhold", "momentum"] as const).map((k) => (
          <Line key={k} dataKey={k} stroke={SERIES[k].color} strokeWidth={2} dot={false}
            activeDot={{ r: 4 }} isAnimationActive={false} />
        ))}
        <Line dataKey="random" stroke={SERIES.random.color} strokeWidth={1.5} strokeDasharray="5 4"
          dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function MonthlyAucChart({ data, best }: { data: MlHorizon["monthly"]; best: "logreg" | "hgb" }) {
  const rows = data.map((d) => ({ month: d.month, model: d[best], momentum: d.momentum }));
  return (
    <ResponsiveContainer width="100%" height={240} initialDimension={{ width: 800, height: 240 }}>
      <LineChart data={rows} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
        <XAxis dataKey="month" tick={AXIS} minTickGap={24} />
        <YAxis tick={AXIS} width={44} domain={[0.3, 0.7]} tickFormatter={(v) => Number(v).toFixed(2)} />
        <ReferenceLine y={0.5} stroke="var(--muted)" strokeDasharray="3 3"
          label={{ value: "0,5 = tanga tashlash", position: "insideTopLeft", fill: "var(--muted)", fontSize: 11 }} />
        <Tooltip {...TOOLTIP}
          formatter={(v, name) => [v == null ? "—" : Number(v).toFixed(3),
            name === "model" ? "Model" : "Oxirgi o'zgarish takrorlanadi"]} />
        <Legend {...LEGEND} formatter={(v) => (v === "model" ? "Model ROC-AUC" : "Baseline ROC-AUC")} />
        <Line dataKey="model" stroke="var(--series-1)" strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }}
          isAnimationActive={false} connectNulls />
        <Line dataKey="momentum" stroke="var(--series-3)" strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }}
          isAnimationActive={false} connectNulls />
      </LineChart>
    </ResponsiveContainer>
  );
}
