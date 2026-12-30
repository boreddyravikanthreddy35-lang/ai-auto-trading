"""Technical indicators computed with pandas/numpy (no ta-lib dependency)."""
import numpy as np
import pandas as pd
from typing import Any, Dict


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    up = delta.clip(lower=0)
    down = -delta.clip(upper=0)
    ma_up = up.ewm(alpha=1 / period, adjust=False).mean()
    ma_down = down.ewm(alpha=1 / period, adjust=False).mean()
    rs = ma_up / ma_down.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    ema_fast = series.ewm(span=fast, adjust=False).mean()
    ema_slow = series.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def sma(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(period).mean()


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def _round(v, n=4):
    try:
        f = float(v)
        if np.isnan(f) or np.isinf(f):
            return None
        return round(f, n)
    except Exception:
        return None


def _round_price(v):
    """Adaptive decimal precision so sub-cent coins (PEPE/SHIB/BONK) never round to 0.0."""
    try:
        f = float(v)
        if np.isnan(f) or np.isinf(f):
            return None
        af = abs(f)
        if af == 0:
            return 0.0
        if af < 0.0001:
            return round(f, 10)
        if af < 0.01:
            return round(f, 8)
        if af < 1.0:
            return round(f, 6)
        if af < 100.0:
            return round(f, 4)
        return round(f, 2)
    except Exception:
        return None


def compute_indicators(df: pd.DataFrame) -> Dict[str, Any]:
    close = df["close"]
    high = df["high"]
    low = df["low"]
    sma_20_s = sma(close, 20)
    sma_50_s = sma(close, 50)
    ema_9_s = ema(close, 9)
    ema_12_s = ema(close, 12)
    ema_21_s = ema(close, 21)
    ema_26_s = ema(close, 26)
    ema_50_s = ema(close, 50)
    ema_200_s = ema(close, 200) if len(close) >= 200 else ema(close, max(50, len(close)))
    rsi_14_s = rsi(close, 14)
    macd_line, signal_line, hist = macd(close)

    # Bollinger Bands (20, 2)
    bb_mid = sma_20_s
    bb_std = close.rolling(20).std()
    bb_upper = bb_mid + 2.0 * bb_std
    bb_lower = bb_mid - 2.0 * bb_std

    # ATR (14)
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr_14 = tr.ewm(alpha=1 / 14, adjust=False).mean()

    # ADX (14) with +DI / -DI (Wilder smoothing)
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
    tr_smooth = tr.ewm(alpha=1 / 14, adjust=False).mean().replace(0, np.nan)
    plus_di_s = 100.0 * (plus_dm.ewm(alpha=1 / 14, adjust=False).mean() / tr_smooth)
    minus_di_s = 100.0 * (minus_dm.ewm(alpha=1 / 14, adjust=False).mean() / tr_smooth)
    di_sum = (plus_di_s + minus_di_s).replace(0, np.nan)
    dx_s = 100.0 * ((plus_di_s - minus_di_s).abs() / di_sum)
    adx_14_s = dx_s.ewm(alpha=1 / 14, adjust=False).mean()

    # Volume spike ratio vs 20-bar average
    avg_vol_20 = df["volume"].rolling(20).mean()
    vol_ratio = df["volume"] / avg_vol_20.replace(0, np.nan)

    # VWAP (cumulative over fetched window)
    typical_price = (high + low + close) / 3.0
    cum_vol = df["volume"].cumsum()
    vwap_s = (typical_price * df["volume"]).cumsum() / cum_vol.replace(0, np.nan)

    last_close = float(close.iloc[-1]) if pd.notna(close.iloc[-1]) else 0.0
    last_sma20 = sma_20_s.iloc[-1]
    last_sma50 = sma_50_s.iloc[-1]
    last_ema9 = ema_9_s.iloc[-1]
    last_ema12 = ema_12_s.iloc[-1]
    last_ema21 = ema_21_s.iloc[-1]
    last_ema26 = ema_26_s.iloc[-1]
    last_ema50 = ema_50_s.iloc[-1]
    last_ema200 = ema_200_s.iloc[-1] if len(close) >= 200 else np.nan
    last_rsi = rsi_14_s.iloc[-1]
    last_macd = macd_line.iloc[-1]
    last_macd_sig = signal_line.iloc[-1]
    last_macd_hist = hist.iloc[-1]
    last_atr = atr_14.iloc[-1]
    last_adx = adx_14_s.iloc[-1]
    last_plus_di = plus_di_s.iloc[-1]
    last_minus_di = minus_di_s.iloc[-1]

    volatility = _round(close.pct_change().std() * (24**0.5), 4)
    atr_val = _round_price(last_atr)
    atr_pct = _round((float(last_atr) / last_close) * 100, 3) if last_close > 0 and pd.notna(last_atr) else None

    result = {
        "price": _round_price(last_close),
        "close": _round_price(last_close),
        "sma_20": _round_price(last_sma20),
        "sma20": _round_price(last_sma20),
        "sma_50": _round_price(last_sma50),
        "sma50": _round_price(last_sma50),
        "ema_9": _round_price(last_ema9),
        "ema9": _round_price(last_ema9),
        "ema_12": _round_price(last_ema12),
        "ema12": _round_price(last_ema12),
        "ema_21": _round_price(last_ema21),
        "ema21": _round_price(last_ema21),
        "ema_26": _round_price(last_ema26),
        "ema26": _round_price(last_ema26),
        "ema_50": _round_price(last_ema50),
        "ema50": _round_price(last_ema50),
        "ema_200": _round_price(last_ema200),
        "ema200": _round_price(last_ema200),
        "rsi_14": _round(last_rsi, 2),
        "rsi": _round(last_rsi, 2),
        "RSI": _round(last_rsi, 2),
        "macd": _round_price(last_macd),
        "macd_signal": _round_price(last_macd_sig),
        "macd_hist": _round_price(last_macd_hist),
        "adx_14": _round(last_adx, 2),
        "adx": _round(last_adx, 2),
        "plus_di": _round(last_plus_di, 2),
        "minus_di": _round(last_minus_di, 2),
        "bb_upper": _round_price(bb_upper.iloc[-1]),
        "bb_mid": _round_price(bb_mid.iloc[-1]),
        "bb_lower": _round_price(bb_lower.iloc[-1]),
        "vwap": _round_price(vwap_s.iloc[-1]),
        "atr_14": atr_val,
        "atr_pct": atr_pct,
        "volume_ratio": _round(vol_ratio.iloc[-1], 2),
        "volatility": volatility,
        "high_24h": _round_price(df["high"].tail(24).max()),
        "low_24h": _round_price(df["low"].tail(24).min()),
        "volume_24h": _round(df["volume"].tail(24).sum(), 2),
    }
    if len(df) > 25:
        prev25 = float(close.iloc[-25])
        if prev25 > 0:
            result["pct_change_24h"] = _round(((last_close - prev25) / prev25) * 100, 3)
    return result


def compute_indicator_series(df: pd.DataFrame) -> Dict[str, Any]:
    """Return vectorized time-series arrays for chart overlays (SMA, EMA, VWAP, BB, RSI, MACD)."""
    if df is None or df.empty:
        return {
            "sma_20": [], "sma_50": [], "ema_12": [], "ema_26": [],
            "vwap": [], "bb_upper": [], "bb_mid": [], "bb_lower": [],
            "rsi_14": [], "macd": [], "macd_signal": [], "macd_hist": [],
        }
    close = df["close"]
    sma_20_s = sma(close, 20)
    sma_50_s = sma(close, 50)
    ema_12_s = ema(close, 12)
    ema_26_s = ema(close, 26)
    bb_std = close.rolling(20).std()
    bb_upper_s = sma_20_s + 2.0 * bb_std
    bb_lower_s = sma_20_s - 2.0 * bb_std
    typical_price = (df["high"] + df["low"] + close) / 3.0
    cum_vol = df["volume"].cumsum()
    vwap_s = (typical_price * df["volume"]).cumsum() / cum_vol.replace(0, np.nan)
    rsi_14_s = rsi(close, 14)
    macd_line, signal_line, hist_line = macd(close)

    ts_utc = pd.to_datetime(df["open_time"], utc=True)
    epoch = pd.Timestamp("1970-01-01", tz="UTC")
    times = ((ts_utc - epoch) // pd.Timedelta("1s")).astype("int64").tolist()

    def pts(series: pd.Series):
        vals = series.to_numpy(dtype=float, na_value=np.nan)
        mask = np.isfinite(vals)
        return [
            {"time": int(t), "value": float(v)}
            for t, v, ok in zip(times, vals.tolist(), mask.tolist())
            if ok
        ]

    return {
        "sma_20": pts(sma_20_s),
        "sma_50": pts(sma_50_s),
        "ema_12": pts(ema_12_s),
        "ema_26": pts(ema_26_s),
        "vwap": pts(vwap_s),
        "bb_upper": pts(bb_upper_s),
        "bb_mid": pts(sma_20_s),
        "bb_lower": pts(bb_lower_s),
        "rsi_14": pts(rsi_14_s),
        "macd": pts(macd_line),
        "macd_signal": pts(signal_line),
        "macd_hist": pts(hist_line),
    }
