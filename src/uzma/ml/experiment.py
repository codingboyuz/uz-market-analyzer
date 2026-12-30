"""Walk-forward tajriba: modellar vs baseline'lar, aniqlik/ROC-AUC/foyda-zarar/max drawdown.

Qoidalar (halollik):
* har oy model faqat o'tmish bilan qayta o'qitiladi; o'qitish qatorining maqsadi test oyi
  boshlanishidan OLDIN to'liq ma'lum bo'lishi shart (embargo = lag + h sessiya);
* strategiya: har h sessiyada qayta tanlash, ustma-ust tushmaydigan davrlar, komissiya
  aylanma (turnover) bo'yicha har ikki tomonga;
* baseline'lar: "hammasini ushlab tur" (teng vaznli), tasodifiy (50 simulyatsiya),
  "oxirgi o'zgarish takrorlanadi" (momentum);
* model baseline'dan yaxshi bo'lmasa — hisobotda ochiq yoziladi va bashoratlar ko'rsatilmaydi.
"""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from uzma.ml.dataset import FEATURE_UZ, FEATURES, RawData, build_panel, load_raw

log = logging.getLogger(__name__)

MODELS = ("logreg", "hgb")
MODEL_UZ = {"logreg": "Logistik regressiya", "hgb": "Gradient boosting",
            "momentum": "Oxirgi o'zgarish takrorlanadi", "random": "Tasodifiy",
            "buyhold": "Hammasini ushlab turish", "always_up": "Doim \"oshadi\""}
TOP_SHARE = 0.2  # har qayta tanlashda eng yuqori 20%
RANDOM_SIMS = 50
MIN_TEST_MONTHS = 6
AUC_EDGE = 0.02
SESSIONS_PER_YEAR = 250


def _logreg():
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler(),
                         LogisticRegression(alpha=2.0, max_iter=500))


def _hgb():
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                          min_samples_leaf=50, l2_regularization=1.0,
                                          random_state=0)


FACTORY = {"logreg": _logreg, "hgb": _hgb}


def _auc(y, s) -> float | None:
    y = np.asarray(y)
    if len(np.unique(y)) < 2:
        return None
    return float(roc_auc_score(y, s))


def _f(x):
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) or math.isinf(x) else round(x, 4)


# ---------------------------------------------------------------- walk-forward


def walk_forward(panel: pd.DataFrame, h: int, lag: int, min_train_sessions: int,
                 seed: int = 0) -> pd.DataFrame:
    """Har test oyi uchun bashoratlar (faqat o'tmishdan o'qitilgan)."""
    lab = panel[panel[f"y_{h}"].notna()].copy()
    if lab.empty:
        return pd.DataFrame()
    lab["ym"] = lab["date"].dt.to_period("M")
    lab["end_idx"] = lab["sidx"] + lag + h
    rng = np.random.default_rng(seed)
    out = []
    for m in sorted(lab["ym"].unique()):
        test = lab[lab["ym"] == m]
        start = int(test["sidx"].min())
        train = lab[lab["end_idx"] < start]
        if train["sidx"].nunique() < min_train_sessions or train[f"y_{h}"].nunique() < 2:
            continue
        X, y = train[FEATURES].to_numpy(float), train[f"y_{h}"].to_numpy(int)
        res = test[["date", "isin", "sidx", "ym", f"fwd_{h}", f"y_{h}", "r5", "r20",
                    "vol20", "fut_vol20"]].copy()
        for name in MODELS:
            mdl = FACTORY[name]().fit(X, y)
            res[f"p_{name}"] = mdl.predict_proba(test[FEATURES].to_numpy(float))[:, 1]
        res["p_random"] = rng.random(len(res))
        res["train_rows"] = len(train)
        if h == 20:  # volatillik bashorati (regressiya) — baseline: o'tgan 20 kunlik vol
            vt = train[train["fut_vol20"].notna() & (train["sidx"] + 20 < start)]
            if len(vt) > 200:
                reg = HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=200,
                                                    min_samples_leaf=50, random_state=0)
                reg.fit(vt[FEATURES].to_numpy(float), vt["fut_vol20"].to_numpy(float))
                res["vol_pred"] = reg.predict(test[FEATURES].to_numpy(float))
        out.append(res)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


# ---------------------------------------------------------------- metrikalar


def classification_metrics(pred: pd.DataFrame, h: int) -> dict:
    y = pred[f"y_{h}"].to_numpy(int)
    mom = pred[f"r{h}"].fillna(0).to_numpy(float)
    out = {"rows": int(len(pred)), "base_rate": _f(y.mean())}
    for name in (*MODELS, "random"):
        p = pred[f"p_{name}"].to_numpy(float)
        out[name] = {"accuracy": _f(((p > 0.5) == y).mean()), "auc": _f(_auc(y, p)),
                     "brier": _f(brier_score_loss(y, np.clip(p, 0, 1)))}
    out["momentum"] = {"accuracy": _f(((mom > 0) == y).mean()), "auc": _f(_auc(y, mom)),
                       "brier": None}
    out["always_up"] = {"accuracy": _f(y.mean()), "auc": 0.5, "brier": None}
    return out


def monthly_auc(pred: pd.DataFrame, h: int) -> list[dict]:
    rows = []
    for m, g in pred.groupby("ym"):
        y = g[f"y_{h}"].to_numpy(int)
        row = {"month": str(m), "rows": int(len(g)), "base_rate": _f(y.mean())}
        for name in MODELS:
            row[name] = _f(_auc(y, g[f"p_{name}"]))
        row["momentum"] = _f(_auc(y, g[f"r{h}"].fillna(0)))
        rows.append(row)
    return rows


def volatility_metrics(pred: pd.DataFrame) -> dict | None:
    v = pred.dropna(subset=["fut_vol20", "vol20"])
    if "vol_pred" not in v or v["vol_pred"].notna().sum() < 100:
        return None
    v = v[v["vol_pred"].notna()]
    mae_m = float((v["vol_pred"] - v["fut_vol20"]).abs().mean())
    mae_b = float((v["vol20"] - v["fut_vol20"]).abs().mean())
    return {"rows": int(len(v)), "mae_model": _f(mae_m), "mae_baseline": _f(mae_b),
            "corr_model": _f(v["vol_pred"].corr(v["fut_vol20"], method="spearman")),
            "corr_baseline": _f(v["vol20"].corr(v["fut_vol20"], method="spearman")),
            "model_better": bool(mae_m < mae_b * 0.98)}


# ---------------------------------------------------------------- strategiya


@dataclass
class Curve:
    dates: list
    equity: list
    rets: list
    holdings: list
    cost: float


def _run_strategy(periods: list[pd.DataFrame], h: int, pick, commission: float) -> Curve:
    eq, w_old = 1.0, {}
    dates, equity, rets, holds, cost_total = [], [], [], [], 0.0
    for g in periods:
        chosen = pick(g)
        w_new = {i: 1 / len(chosen) for i in chosen} if len(chosen) else {}
        turnover = sum(abs(w_new.get(k, 0) - w_old.get(k, 0)) for k in set(w_new) | set(w_old))
        cost = commission * turnover
        gross = float(np.mean(np.expm1(g.loc[g["isin"].isin(chosen), f"fwd_{h}"]))) if chosen else 0.0
        r = (1 - cost) * (1 + gross) - 1
        eq *= 1 + r
        cost_total += cost
        dates.append(g["date"].iloc[0].date().isoformat())
        equity.append(eq)
        rets.append(r)
        holds.append(len(chosen))
        w_old = w_new
    if w_old and equity:  # oxirida pozitsiyani yopish
        exit_cost = commission * sum(w_old.values())
        equity[-1] *= 1 - exit_cost
        cost_total += exit_cost
    return Curve(dates, equity, rets, holds, cost_total)


def _stats(c: Curve, h: int) -> dict:
    if not c.equity:
        return {}
    eq = np.array([1.0, *c.equity])
    dd = float((eq / np.maximum.accumulate(eq) - 1).min())
    years = len(c.rets) * h / SESSIONS_PER_YEAR
    total = float(eq[-1] - 1)
    return {"total_return": _f(total),
            "cagr": _f((eq[-1]) ** (1 / years) - 1) if years > 0 and eq[-1] > 0 else None,
            "max_drawdown": _f(dd), "periods": len(c.rets),
            "hit_rate": _f(np.mean(np.array(c.rets) > 0)),
            "avg_holdings": _f(np.mean(c.holdings)), "commission_paid": _f(c.cost)}


def strategy_backtest(pred: pd.DataFrame, h: int, best: str, commission: float,
                      seed: int = 0) -> dict:
    sess = sorted(pred["sidx"].unique())
    if not sess:
        return {}
    rebal = sess[::h]
    periods = [g for s in rebal if not (g := pred[(pred["sidx"] == s)
                                                  & pred[f"fwd_{h}"].notna()]).empty]
    if not periods:
        return {}

    def top(col):
        def pick(g):
            k = max(1, int(round(len(g) * TOP_SHARE)))
            return list(g.nlargest(k, col)["isin"])
        return pick

    curves = {"model": _run_strategy(periods, h, top(f"p_{best}"), commission),
              "momentum": _run_strategy(periods, h, top(f"r{h}"), commission),
              "buyhold": _run_strategy(periods, h, lambda g: list(g["isin"]), commission)}
    rng = np.random.default_rng(seed)
    sims = []
    for _ in range(RANDOM_SIMS):
        def pick(g, rng=rng):
            k = max(1, int(round(len(g) * TOP_SHARE)))
            return list(rng.choice(g["isin"].to_numpy(), size=min(k, len(g)), replace=False))
        sims.append(_run_strategy(periods, h, pick, commission))
    finals = np.array([c.equity[-1] for c in sims])
    med = sims[int(np.argsort(finals)[len(finals) // 2])]
    curves["random"] = med
    stats = {k: _stats(c, h) for k, c in curves.items()}
    model_final = curves["model"].equity[-1]
    stats["random"]["beaten_share"] = _f((finals < model_final).mean())
    stats["random"]["p10_total"] = _f(np.percentile(finals, 10) - 1)
    stats["random"]["p90_total"] = _f(np.percentile(finals, 90) - 1)
    chart = [{"date": d, **{k: _f(c.equity[i]) for k, c in curves.items()}}
             for i, d in enumerate(curves["model"].dates)]
    return {"stats": stats, "equity": chart, "rebalance_every": h, "top_share": TOP_SHARE}


# ---------------------------------------------------------------- hukm


def verdict(cls: dict, monthly: list[dict], strat: dict, best: str, test_months: int) -> dict:
    auc_best = cls[best]["auc"] or 0.5
    auc_mom = cls["momentum"]["auc"] or 0.5
    edge = auc_best - max(auc_mom, 0.5)
    pairs = [(r[best], r["momentum"]) for r in monthly if r[best] is not None
             and r["momentum"] is not None]
    months_better = float(np.mean([a > b for a, b in pairs])) if pairs else 0.0
    st = strat.get("stats", {})
    mt = st.get("model", {}).get("total_return")
    beats_bh = mt is not None and mt > (st.get("buyhold", {}).get("total_return") or 0)
    beats_mom = mt is not None and mt > (st.get("momentum", {}).get("total_return") or 0)
    beats_rand = (st.get("random", {}).get("beaten_share") or 0) >= 0.5
    enough = test_months >= MIN_TEST_MONTHS
    useful = bool(enough and edge >= AUC_EDGE and months_better >= 0.6 and beats_bh and beats_rand)
    reasons = []
    if not enough:
        reasons.append(f"test davri qisqa: {test_months} oy (kamida {MIN_TEST_MONTHS} oy kerak)")
    if edge < AUC_EDGE:
        reasons.append(f"ROC-AUC ustunligi kichik: {edge:+.3f} (kamida +{AUC_EDGE} kerak)")
    if months_better < 0.6:
        reasons.append(f"oylarning atigi {months_better:.0%} ida momentumdan yaxshi (≥60% kerak)")
    if not beats_bh:
        reasons.append("strategiya komissiyadan keyin \"hammasini ushlab turish\"dan yomon")
    if not beats_rand:
        reasons.append("strategiya tasodifiy portfellarning yarmidan ham yaxshi emas")
    if useful:
        text = ("Model test davrida baseline'lardan biroz yaxshi natija ko'rsatdi. Bu kelajakda ham "
                "shunday bo'lishini kafolatlamaydi — natija tajriba sifatida ko'rsatiladi.")
    else:
        text = ("Model baseline'lardan ishonchli darajada yaxshi emas. Shuning uchun uning "
                "bashoratlari ko'rsatilmaydi. Sabablar: " + "; ".join(reasons) + ".")
    return {"useful": useful, "best_model": best, "auc_edge": _f(edge),
            "months_better_than_momentum": _f(months_better), "beats_buyhold": beats_bh,
            "beats_momentum": beats_mom, "beats_random_median": beats_rand,
            "reasons": reasons, "text": text}


# ---------------------------------------------------------------- yakuniy


def coefficients(panel: pd.DataFrame, h: int) -> list[dict]:
    lab = panel[panel[f"y_{h}"].notna()]
    if lab[f"y_{h}"].nunique() < 2:
        return []
    mdl = _logreg().fit(lab[FEATURES].to_numpy(float), lab[f"y_{h}"].to_numpy(int))
    coef = mdl[-1].coef_[0]
    order = np.argsort(-np.abs(coef))[:10]
    return [{"feature": FEATURES[i], "name": FEATURE_UZ[FEATURES[i]], "coef": _f(coef[i])}
            for i in order]


def current_predictions(panel: pd.DataFrame, h: int, best: str, lag: int,
                        names: dict[str, str]) -> list[dict]:
    last = panel["sidx"].max()
    lab = panel[panel[f"y_{h}"].notna() & (panel["sidx"] + lag + h <= last)]
    now = panel[panel["sidx"] == last]
    if lab.empty or now.empty or lab[f"y_{h}"].nunique() < 2:
        return []
    mdl = FACTORY[best]().fit(lab[FEATURES].to_numpy(float), lab[f"y_{h}"].to_numpy(int))
    p = mdl.predict_proba(now[FEATURES].to_numpy(float))[:, 1]
    rows = [{"isin": i, "ticker": names.get(i, i), "prob_up": _f(v)}
            for i, v in zip(now["isin"], p, strict=True)]
    return sorted(rows, key=lambda r: -(r["prob_up"] or 0))


def run_experiment(sf, settings, horizons: list[int] | None = None, save: bool = True) -> dict:
    from sqlalchemy import select

    from uzma.models.db import Security

    with sf() as s:
        raw = load_raw(s)
        names = {i: t or i for i, t in s.execute(select(Security.isin, Security.ticker))}
    report = evaluate(raw, names, settings, horizons)
    if save:
        save_report(report, Path(settings.ml_dir))
    return report


def evaluate(raw: RawData, names: dict[str, str], settings,
             horizons: list[int] | None = None) -> dict:
    t0 = time.perf_counter()
    horizons = horizons or [int(x) for x in settings.ml_horizons.split(",") if x.strip()]
    lag, c = settings.ml_entry_lag, settings.ml_commission_pct
    panel, meta = build_panel(raw, horizons, lag, settings.ml_min_traded_share)
    report = {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
              "status": "ok", "data": meta,
              "settings": {"horizons": horizons, "entry_lag": lag, "commission_pct": c,
                           "min_traded_share": settings.ml_min_traded_share,
                           "min_train_sessions": settings.ml_min_train_sessions,
                           "top_share": TOP_SHARE, "random_sims": RANDOM_SIMS},
              "features": [{"key": k, "name": FEATURE_UZ[k]} for k in FEATURES],
              "models": MODEL_UZ, "horizons": {}}
    # likvidlik filtri 120 sessiya tarix talab qiladi (ts250), keyin o'qitish uchun
    # min_train_sessions, keyin maqsad ufqi va kamida 1 test oyi
    need = 120 + settings.ml_min_train_sessions + max(horizons) + lag + 21
    if meta.get("sessions", 0) < need:
        report["status"] = "insufficient"
        report["message"] = (f"Tarix yetarli emas: {meta.get('sessions', 0)} savdo sessiyasi bor, "
                             f"kamida ~{need} kerak. Tungi backfill tarixni to'ldirmoqda.")
    else:
        for h in horizons:
            pred = walk_forward(panel, h, lag, settings.ml_min_train_sessions)
            if pred.empty:
                report["horizons"][str(h)] = {"status": "insufficient"}
                continue
            cls = classification_metrics(pred, h)
            best = max(MODELS, key=lambda m: cls[m]["auc"] or 0)
            monthly = monthly_auc(pred, h)
            strat = strategy_backtest(pred, h, best, c)
            months = pred["ym"].nunique()
            v = verdict(cls, monthly, strat, best, months)
            hr = {"status": "ok",
                  "test_from": pred["date"].min().date().isoformat(),
                  "test_to": pred["date"].max().date().isoformat(),
                  "test_months": int(months), "classification": cls, "monthly": monthly,
                  "strategy": strat, "verdict": v, "coefficients": coefficients(panel, h)}
            if h == 20:
                hr["volatility"] = volatility_metrics(pred)
            if v["useful"]:
                hr["predictions"] = current_predictions(panel, h, best, lag, names)
                hr["predictions_as_of"] = meta["last_session"]
            report["horizons"][str(h)] = hr
    report["runtime_seconds"] = round(time.perf_counter() - t0, 1)
    return report


def save_report(report: dict, ml_dir: Path) -> Path:
    ml_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M")
    body = json.dumps(report, ensure_ascii=False, indent=1)
    (ml_dir / f"report_{stamp}.json").write_text(body, encoding="utf-8")
    path = ml_dir / "report.json"
    path.write_text(body, encoding="utf-8")
    return path


def load_report(ml_dir: Path) -> dict | None:
    path = Path(ml_dir) / "report.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
