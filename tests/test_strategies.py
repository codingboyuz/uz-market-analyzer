"""Strategiyalar sinovi: look-ahead yo'qligi, komissiya va tasodifiy tanlov bilan solishtirish."""

import numpy as np
import pandas as pd

from uzma.analytics import strategies as st


def _bars(rets: np.ndarray) -> pd.DataFrame:
    """rets: (sessiyalar, aksiyalar) kunlik log-daromadlar -> load_bars formatidagi uzun jadval."""
    dates = pd.bdate_range("2022-01-03", periods=rets.shape[0])
    close = 100 * np.exp(np.cumsum(rets, axis=0))
    rows = [{"isin": f"UZ{j:04d}", "date": d, "close": float(close[i, j]), "traded": True}
            for i, d in enumerate(dates) for j in range(rets.shape[1])]
    return pd.DataFrame(rows)


def test_entry_is_next_session_not_signal_day():
    rets = np.zeros((300, 12))
    b = _bars(rets)
    p = st.make_panel(b)
    i = 260
    p.price.iloc[i, 0] *= 2  # signal kuni sakrash: strategiya bu narxda kira olmaydi
    p.price.iloc[i + 1:, 0] = p.price.iloc[i, 0]
    fut = st.forward_returns(p, i, p.price.columns)
    assert fut.iloc[0] == 0  # sakrash kirishdan oldin bo'lgan -> foyda yo'q


def test_noise_is_not_called_useful():
    rng = np.random.default_rng(1)
    res = st.run_all(_bars(rng.normal(0, 0.02, (1100, 25))), commission=0.003)
    assert res["strategies"]
    assert not any(s["verdict"]["useful"] for s in res["strategies"])


def test_planted_trend_is_found_by_52w_high():
    rng = np.random.default_rng(2)
    rets = rng.normal(0, 0.01, (1100, 25))
    rets[:, :6] += 0.004  # 6 ta aksiya doimiy o'sadi
    res = st.run_all(_bars(rets), commission=0.003)
    hi = next(s for s in res["strategies"] if s["key"] == "high_52w")
    assert hi["random_percentile"] > 0.95
    assert hi["strategy"]["avg"] > hi["market"]["avg"]


def test_commission_is_charged_both_ways():
    rets = np.zeros((600, 12))
    res = st.run_all(_bars(rets), commission=0.01)
    s = res["strategies"][0]
    assert abs(s["strategy"]["avg"] - ((1 - 0.01) ** 2 - 1)) < 1e-9
