import type { Fundamentals, Meta, Stock } from "@/lib/api";
import { pct, price, ratio, som } from "@/lib/format";
import { Card, Notice, Stat } from "./ui";

const FORM = { jsc: "Aksiyadorlik jamiyati", bank: "Bank", insurance: "Sug'urta kompaniyasi", other: "Boshqa" } as const;

function d(v: string | null | undefined) {
  return v ? v.slice(0, 10) : "—";
}

export function FundamentalsSection({ s, f, meta }: { s: Stock; f: Fundamentals | null; meta: Meta }) {
  if (!f) {
    return (
      <Card title="Fundamental ko'rsatkichlar" className="mb-5">
        <p className="text-sm text-muted">
          Bu qog&apos;oz openinfo.uz dagi tashkilotga bog&apos;lanmagan. `uzma fundamentals` buyrug&apos;i
          ishga tushirilganini tekshiring.
        </p>
      </Card>
    );
  }
  const policy = meta.macro?.policy_rate ?? null;
  const isPref = s.stock_type === "02";
  const org = f.organization;

  return (
    <>
      {s.fund_flags && (
        <div className="mb-5">
          <Notice>Ma&apos;lumot sifati bo&apos;yicha ogohlantirish: {s.fund_flags}.</Notice>
        </div>
      )}

      <Card title="Fundamental ko'rsatkichlar"
        note={`Kompaniya bo'yicha (oddiy va imtiyozli aksiyada bir xil). Foyda asosi: ${s.earnings_basis ?? "—"}. Hisobot summalari openinfo.uz dagi rasmiy (NSBU) hisobotlardan.`}
        className="mb-5">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Stat label="Kapitalizatsiya" value={`${som(s.market_cap)} so'm`}
            hint="Bozor qiymati: jami aksiyalar × oddiy aksiyaning oxirgi narxi" />
          <Stat label="P/E (narx / foyda)" value={ratio(s.pe)}
            hint={s.pe != null ? `Foyda o'zgarmasa, bozor qiymati ~${ratio(s.pe, 0)} yillik foydaga teng` : "Zarar yoki ma'lumot yo'q — hisoblanmaydi"} />
          <Stat label="P/B (narx / kapital)" value={ratio(s.pb, 2)}
            hint="1 dan past — bozor kompaniyani balansidagi kapitalidan arzon baholayapti" />
          <Stat label="ROE (kapital rentabelligi)" value={pct(s.roe, 1, false)}
            hint="Aksiyadorlar pulining har 100 so'midan yiliga qancha foyda" />
          <Stat label={`Dividend daromadliligi (${isPref ? "imtiyozli" : "oddiy"})`} value={pct(s.dividend_yield, 1, false)}
            hint={s.last_div_amount != null ? `Oxirgi: ${price(s.last_div_amount)} so'm (${d(s.last_div_date)}). O'tgan dividend kelajakka kafolat emas.` : "Oxirgi 3 yilda dividend topilmadi"} />
          <Stat label="Markaziy bank stavkasi bilan farq" value={pct(s.div_vs_policy, 1)}
            valueClass={s.div_vs_policy != null && s.div_vs_policy < 0 ? "text-down" : ""}
            hint={policy != null ? `Asosiy stavka ${pct(policy, 1, false)} (${meta.macro?.policy_rate_date}). Aksiya narxi o'zgarishi bu solishtirishga kirmaydi; bank omonati esa kafolatlangan.` : "Stavka kiritilmagan"} />
          <Stat label="Qarz / kapital" value={ratio(s.debt_to_equity, 2)}
            hint={org?.kind === "bank" ? "Banklarda tabiiy ravishda yuqori: omonatlar majburiyat hisoblanadi" : "Majburiyatlar / o'z kapitali. Yuqori — qarzga bog'liqlik yuqori"} />
          <Stat label="Sof foyda o'sishi (yillik)" value={pct(s.earnings_growth_yoy, 0)}
            hint={`Oxirgi yillik hisobot: ${d(s.report_period)}`} />
        </div>
      </Card>

      {f.financials.length > 0 && (
        <Card title="Yillik moliyaviy natijalar" note="So'mda. Manba: openinfo.uz yillik hisobotlari (NSBU)." className="mb-5">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-xs text-muted">
                <tr className="border-b border-border">
                  <th className="py-2 text-left">Yil</th>
                  <th className="py-2 text-right" title={org?.kind === "bank" ? "Bankda: foizli + foizsiz daromadlar" : "Mahsulot sotishdan sof tushum"}>Tushum</th>
                  <th className="py-2 text-right">Sof foyda</th>
                  <th className="py-2 text-right" title="Sof foyda / tushum">Marja</th>
                  <th className="py-2 text-right">Aktivlar</th>
                  <th className="py-2 text-right">O&apos;z kapitali</th>
                  <th className="py-2 text-right">Majburiyatlar</th>
                </tr>
              </thead>
              <tbody>
                {f.financials.map((r) => (
                  <tr key={r.period_end} className="border-b border-border last:border-0">
                    <td className="py-2">{r.period_end.slice(0, 4)}</td>
                    <td className="py-2 text-right tabular">{som(r.revenue)}</td>
                    <td className={`py-2 text-right tabular ${r.net_profit != null && r.net_profit < 0 ? "text-down" : ""}`}>{som(r.net_profit)}</td>
                    <td className="py-2 text-right tabular">{r.revenue && r.net_profit != null ? pct(r.net_profit / r.revenue, 1, false) : "—"}</td>
                    <td className="py-2 text-right tabular">{som(r.total_assets)}</td>
                    <td className="py-2 text-right tabular">{som(r.equity)}</td>
                    <td className="py-2 text-right tabular">{som(r.liabilities)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <div className="grid lg:grid-cols-2 gap-5 mb-5">
        <Card title="Dividendlar" note="1 aksiyaga, so'mda. To'lov oralig'i — emitent e'lon qilgan to'lov davri.">
          {f.dividends.length === 0 ? (
            <p className="text-sm text-muted">Oxirgi 3 yilda dividend e&apos;lonlari topilmadi.</p>
          ) : (
            <table className="w-full text-sm">
              <thead className="text-xs text-muted">
                <tr className="border-b border-border">
                  <th className="py-2 text-left">Qaror</th>
                  <th className="py-2 text-right">Oddiy</th>
                  <th className="py-2 text-right">Imtiyozli</th>
                  <th className="py-2 text-right">To&apos;lov</th>
                </tr>
              </thead>
              <tbody>
                {f.dividends.slice(0, 10).map((x) => (
                  <tr key={x.id} className="border-b border-border last:border-0">
                    <td className="py-2">
                      {x.link ? <a href={x.link} target="_blank" rel="noreferrer" className="hover:text-accent">{d(x.decision_date ?? x.pub_date)}</a> : d(x.decision_date ?? x.pub_date)}
                    </td>
                    <td className="py-2 text-right tabular">{x.common_amount ? price(x.common_amount) : "—"}</td>
                    <td className="py-2 text-right tabular">{x.pref_amount ? price(x.pref_amount) : "—"}</td>
                    <td className="py-2 text-right text-xs text-muted">{d(x.common_start ?? x.pref_start)} – {d(x.common_end ?? x.pref_end)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>

        <Card title="Muhim faktlar (oxirgi yil)" note="Emitent e'lon qilgan muhim voqealar. Asl matnni openinfo.uz da o'qing.">
          {f.facts.length === 0 ? (
            <p className="text-sm text-muted">Oxirgi yilda muhim faktlar topilmadi.</p>
          ) : (
            <ul className="text-sm divide-y divide-border max-h-[360px] overflow-y-auto">
              {f.facts.map((x) => (
                <li key={x.id} className="py-2 flex gap-3">
                  <span className="text-xs text-muted tabular whitespace-nowrap pt-0.5">{d(x.pub_date)}</span>
                  {x.link ? (
                    <a href={x.link} target="_blank" rel="noreferrer" className="hover:text-accent leading-snug">{x.title ?? x.short_title}</a>
                  ) : <span className="leading-snug">{x.title ?? x.short_title}</span>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {org && (
        <p className="text-xs text-muted mb-5">
          {FORM[(org.kind ?? "other") as keyof typeof FORM] ?? org.kind} · {org.full_name}
          {org.tickers ? ` · Birja belgilari: ${org.tickers}` : ""}
          {org.web_site ? ` · ${org.web_site}` : ""}
        </p>
      )}
    </>
  );
}
