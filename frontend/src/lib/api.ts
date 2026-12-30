import { connection } from "next/server";

// Brauzer openinfo.uz ga murojaat qilmaydi: ma'lumot faqat bizning FastAPI'dan (server tomonda).
const API_URL = process.env.UZMA_API_URL ?? "http://127.0.0.1:8000";

export type Meta = {
  as_of: string | null;
  last_update_utc: string | null;
  source: string;
  disclaimer: string;
  macro?: { policy_rate: number | null; policy_rate_date: string; inflation: number | null; deposit_rate: number | null };
};

export type Stock = {
  isin: string;
  ticker: string | null;
  short_name: string | null;
  full_name: string | null;
  stock_type: string | null;
  last_close: number;
  last_trade_date: string;
  days_since_trade: number;
  chg_1d: number | null;
  chg_1w: number | null;
  chg_1m: number | null;
  chg_1y: number | null;
  avg_daily_value_30: number;
  traded_share_30: number;
  trades_count_30: number;
  volatility_1y: number | null;
  vol_observations: number;
  vol_reliable: boolean;
  max_drawdown_1y: number | null;
  sma20: number | null;
  sma50: number | null;
  sma200: number | null;
  rsi14: number | null;
  eligible: boolean;
  score: number | null;
  score_liquidity: number | null;
  score_trend: number | null;
  score_stability: number | null;
  score_drawdown: number | null;
  fc_prob_up: number | null;
  fc_low: number | null;
  fc_median: number | null;
  fc_high: number | null;
  fc_reliable: boolean | null;
  fc_hit_rate: number | null;
  // fundamental (2-bosqich); kompaniya darajasida — oddiy va imtiyozli aksiyada bir xil
  organization_id: number | null;
  org_kind: string | null;
  market_cap: number | null;
  market_cap_source: string | null;
  earnings: number | null;
  earnings_basis: string | null;
  pe: number | null;
  pb: number | null;
  equity: number | null;
  roe: number | null;
  debt_to_equity: number | null;
  revenue: number | null;
  net_profit: number | null;
  earnings_growth_yoy: number | null;
  report_period: string | null;
  div_ttm: number | null;
  dividend_yield: number | null;
  last_div_amount: number | null;
  last_div_date: string | null;
  div_vs_policy: number | null;
  div_real: number | null;
  fund_flags: string | null;
};

export type Financial = {
  period_end: string;
  form: string;
  revenue: number | null;
  net_profit: number | null;
  prev_net_profit: number | null;
  total_assets: number | null;
  equity: number | null;
  liabilities: number | null;
  pub_date: string | null;
};

export type Dividend = {
  id: number;
  pub_date: string | null;
  decision_date: string | null;
  common_amount: number | null;
  common_percent: number | null;
  common_start: string | null;
  common_end: string | null;
  pref_amount: number | null;
  pref_percent: number | null;
  pref_start: string | null;
  pref_end: string | null;
  link: string | null;
};

export type Fact = { id: number; fact_number: number; title: string | null; short_title: string | null; pub_date: string | null; link: string | null };

export type Fundamentals = {
  organization: { id: number; short_name: string | null; full_name: string | null; kind: string | null; tickers: string | null; web_site: string | null; inn: string | null } | null;
  financials: Financial[];
  dividends: Dividend[];
  facts: Fact[];
};

export type DailyPoint = { date: string; value: number; trades: number; stocks: number };

export type Overview = {
  meta: Meta;
  stats: {
    stocks: number;
    liquid_stocks: number;
    last_session_value: number | null;
    last_session_trades: number | null;
    sessions_in_db: number;
  };
  daily: DailyPoint[];
  top: Stock[];
  gainers: Stock[];
  losers: Stock[];
};

export type Criterion = { key: string; weight: number; name: string; note: string };

export type StocksResponse = {
  meta: Meta;
  forecast_horizon: number;
  criteria: Criterion[];
  stocks: Stock[];
};

export type Bar = {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number;
  value: number;
  trades_count: number;
  traded: boolean;
};

export type ForecastPoint = { step: number; median: number; low: number; high: number };

export type Forecast = {
  horizon: number;
  last_close: number;
  median: number;
  low: number;
  high: number;
  prob_up: number;
  observations: number;
  reliable: boolean;
  backtest_hit_rate: number | null;
  backtest_samples: number;
  path: ForecastPoint[];
  band_coverage?: number | null;
};

export type StockEvent = {
  date: string;
  kind: "fact" | "dividend" | "news";
  importance: number;
  impact?: "ijobiy" | "salbiy" | "neytral";
  title: string;
  link: string | null;
};

export type StockDetail = {
  meta: Meta; stock: Stock; bars: Bar[]; forecast: Forecast | null; fundamentals: Fundamentals | null;
  events: StockEvent[]; watched: boolean;
};

export type WatchlistResponse = { meta: Meta; telegram_linked: boolean; max: number; stocks: Stock[] };

export type StatusResponse = {
  runs: { endpoint: string; status: string; count: number; last: string | null; date_from: string | null; date_to: string | null }[];
  errors: { endpoint: string; date: string | null; error: string; at: string }[];
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string): Promise<T> {
  await connection(); // har so'rovda yangi ma'lumot (build paytida emas)
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { cache: "no-store" });
  } catch {
    throw new ApiError(0, `Backend (${API_URL}) ishlamayapti. Terminalda \`uzma api\` ni ishga tushiring.`);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {}
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

// --- yangiliklar (4.5-bosqich) ---
export type NewsCompany = { isin: string; ticker: string; confidence: number; method: string };
export type NewsAnalysis = {
  relevant: boolean;
  category: string;
  impact: "ijobiy" | "salbiy" | "neytral";
  importance: number;
  confidence: number;
  summary_uz: string;
  reason_uz: string | null;
  key_numbers: { label: string; value: string; unit: string }[];
  sources: Record<string, string>;
  layers: string[];
  model: string | null;
  processing_ms: number | null;
};
export type NewsItem = {
  id: number;
  title: string;
  snippet: string | null;
  url: string | null;
  lang: string | null;
  published_at: string;
  source: { key: string; name: string; kind: string };
  fact_number: number | null;
  companies: NewsCompany[];
  analysis: NewsAnalysis;
  label: { relevant: boolean | null; category: string | null; impact: string | null; importance: number | null; analysis_correct: boolean | null } | null;
};
export type NewsSourceStatus = {
  key: string; name: string; kind: string; active: boolean; allow_llm: boolean; items: number;
  last_success_at: string | null; errors: number; last_error: string | null; disabled_reason: string | null;
};
export type NewsResponse = { total: number; items: NewsItem[]; note: string; sources: NewsSourceStatus[] };
export type LabelQueue = { labeled: number; min_labels: number; items: NewsItem[] };

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {}
    throw new ApiError(res.status, typeof detail === "string" ? detail : res.statusText);
  }
  return res.json() as Promise<T>;
}

// --- ML tajriba (5-bosqich) ---
export type ClsMetric = { accuracy: number | null; auc: number | null; brier: number | null };
export type StratStats = {
  total_return: number | null; cagr: number | null; max_drawdown: number | null; periods: number;
  hit_rate: number | null; avg_holdings: number | null; commission_paid: number | null;
  beaten_share?: number | null; p10_total?: number | null; p90_total?: number | null;
};
export type EquityPoint = { date: string; model: number; momentum: number; buyhold: number; random: number };
export type MlHorizon = {
  status: string;
  test_from: string; test_to: string; test_months: number;
  classification: { rows: number; base_rate: number } & Record<"logreg" | "hgb" | "random" | "momentum" | "always_up", ClsMetric>;
  monthly: { month: string; rows: number; base_rate: number | null; logreg: number | null; hgb: number | null; momentum: number | null }[];
  strategy: { stats: Record<"model" | "momentum" | "buyhold" | "random", StratStats>; equity: EquityPoint[]; rebalance_every: number; top_share: number };
  verdict: { useful: boolean; best_model: "logreg" | "hgb"; auc_edge: number | null; months_better_than_momentum: number | null;
    beats_buyhold: boolean; beats_momentum: boolean; beats_random_median: boolean; reasons: string[]; text: string };
  coefficients: { feature: string; name: string; coef: number }[];
  volatility?: { rows: number; mae_model: number; mae_baseline: number; corr_model: number | null; corr_baseline: number | null; model_better: boolean } | null;
  predictions?: { isin: string; ticker: string; prob_up: number }[];
  predictions_as_of?: string;
};
export type MlReport = {
  generated_at: string; status: "ok" | "insufficient"; message?: string; runtime_seconds: number;
  data: { sessions: number; first_session?: string; last_session?: string; fact_coverage_from: string | null;
    dividend_coverage_from: string | null; fx_coverage_from: string | null; news_coverage_from?: string | null;
    eligible_rows: number; eligible_stocks: number };
  settings: { horizons: number[]; entry_lag: number; commission_pct: number; min_traded_share: number;
    min_train_sessions: number; top_share: number; random_sims: number };
  features: { key: string; name: string }[];
  models: Record<string, string>;
  horizons: Record<string, MlHorizon>;
};
export type MlResponse = {
  report: MlReport | null; note: string; disclaimer: string;
  history: { target_start: string; first: string | null; last: string | null; sessions: number; progress: number | null };
};

// --- Tavsiyalar (tajriba) ---
export type RecStock = Pick<Stock, "isin" | "ticker" | "short_name" | "full_name" | "stock_type" | "last_close" |
  "last_trade_date" | "chg_1w" | "chg_1m" | "chg_1y" | "avg_daily_value_30" | "traded_share_30" | "volatility_1y" |
  "max_drawdown_1y" | "dividend_yield" | "pe" | "pb"> & {
  trend_1m: number | null; trend_r2: number | null; up_days_1m: number | null; trend_points: number | null;
  growth_score: number | null; rs_rank: number | null; ret_3m: number | null; ret_6m: number | null;
};
export type RecCard = {
  stock: RecStock;
  forecast: Forecast | null;
  check: { samples: number; direction_accuracy: number | null; band_coverage: number } | null;
  bars: Bar[];
};
export type MomentumPeriod = {
  date: string; exit: string; top_return: number; market_return: number; top_return_stress: number;
  top: string[]; universe: number;
};
export type Momentum = {
  periods: MomentumPeriod[]; n?: number; avg_top?: number; avg_market?: number; median_top?: number;
  median_market?: number; avg_top_stress?: number; beat_share?: number; top_total?: number; market_total?: number;
  by_year?: { year: string; periods: number; top: number; market: number }[];
  commission?: number; top_share?: number;
  verdict?: { useful: boolean; reasons: string[]; text: string };
};
export type Breadth = {
  series: { date: string; share: number; ma8: number }[]; current?: number; percentile?: number; stocks?: number;
};
export type RecommendationsResponse = {
  meta: Meta; note: string; horizon: number; universe: number; steady_count: number;
  method_check: { horizon: number; samples: number; stocks: number; direction_accuracy: number | null;
    always_up_accuracy: number | null; band_coverage: number | null };
  momentum: Momentum;
  breadth: Breadth;
  growing: RecCard[];
  falling: { isin: string; ticker: string | null; short_name: string | null; chg_1m: number | null;
    trend_1m: number | null; trend_r2: number | null }[];
};

// --- strategiyalar sinovi (awesome-claude-trading asosida) ---
export type StrategyStats = { n: number; avg?: number; median?: number; total?: number; yearly?: number; sharpe?: number | null; max_drawdown?: number };
export type StratPeriod = { date: string; ret: number; ret_stress: number; market: number; picked: number; universe: number };
export type StratPick = Pick<Stock, "isin" | "ticker" | "short_name" | "last_close" | "chg_1m" | "chg_1y" | "traded_share_30" | "avg_daily_value_30" | "volatility_1y">;
export type Strategy = {
  key: string; name: string; about: string; higher_is_better: boolean;
  periods: StratPeriod[]; strategy: StrategyStats; market: StrategyStats;
  holdout: { from: string | null; strategy: StrategyStats; market: StrategyStats };
  beat_share: number; avg_stress: number; random_percentile: number;
  verdict: { useful: boolean; reasons: string[]; text: string };
  current: StratPick[];
};
export type StrategiesResponse = {
  meta: Meta; as_of: string | null; commission: number; top_share: number; holdout_share: number; n_random: number;
  strategies: Strategy[];
};
