# -*- coding: utf-8 -*-
import numpy as np
import pandas as pd

REASON_MAP = {
    "VALID_SR_REJECTION": "تم رصد ارتداد واضح (Rejection) عند منطقة دعم أو مقاومة سابقة.",
    "INSUFFICIENT_DATA": "عدد الشموع غير كافٍ لتحليل مناطق الدعم والمقاومة.",
    "NO_PATTERN": "لا توجد إشارة ارتداد واضحة من منطقة دعم أو مقاومة حالياً.",
}


def _find_pivots(highs: np.ndarray, lows: np.ndarray, window: int = 3):
    n = len(highs)
    swing_highs = []
    swing_lows = []
    for i in range(window, n - window):
        h_slice = highs[i - window : i + window + 1]
        l_slice = lows[i - window : i + window + 1]
        if highs[i] == np.max(h_slice) and np.sum(h_slice == highs[i]) == 1:
            swing_highs.append((i, float(highs[i])))
        if lows[i] == np.min(l_slice) and np.sum(l_slice == lows[i]) == 1:
            swing_lows.append((i, float(lows[i])))
    return swing_highs, swing_lows


def _has_bullish_rejection(open_p: float, high_p: float, low_p: float, close_p: float, zone_low: float, zone_high: float) -> bool:
    """Rejection cad oo kor u kac (BUY) ah agagaarka Support zone."""
    touches_zone = low_p <= zone_high and high_p >= zone_low
    closes_above = close_p > zone_high and close_p >= open_p * 0.999
    lower_wick = min(open_p, close_p) - low_p
    body = max(abs(close_p - open_p), 1e-9)
    strong_wick = lower_wick >= body * 1.2
    return bool(touches_zone and closes_above and strong_wick)


def _has_bearish_rejection(open_p: float, high_p: float, low_p: float, close_p: float, zone_low: float, zone_high: float) -> bool:
    """Rejection cad oo hoos u dhac (SELL) ah agagaarka Resistance zone."""
    touches_zone = high_p >= zone_low and low_p <= zone_high
    closes_below = close_p < zone_low and close_p <= open_p * 1.001
    upper_wick = high_p - max(open_p, close_p)
    body = max(abs(close_p - open_p), 1e-9)
    strong_wick = upper_wick >= body * 1.2
    return bool(touches_zone and closes_below and strong_wick)


def _simulate_trade(df: pd.DataFrame, start_idx: int, entry: float, sl: float, tp: float, is_bear: bool):
    n = len(df)
    highs = df["High"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    closes = df["Close"].to_numpy(dtype=float)

    for j in range(start_idx + 1, n):
        h = highs[j]
        l = lows[j]
        if is_bear:
            if h >= sl:
                return "LOSS", j, float(sl)
            if l <= tp:
                return "WIN", j, float(tp)
        else:
            if l <= sl:
                return "LOSS", j, float(sl)
            if h >= tp:
                return "WIN", j, float(tp)

    last_idx = n - 1
    last_close = float(closes[last_idx])
    pnl = (entry - last_close) if is_bear else (last_close - entry)

    if abs(pnl) < 1e-12:
        res = "OPEN"
    else:
        res = "WIN" if pnl > 0 else "LOSS"
    return res, last_idx, last_close


def _detect_sr_setups(
    df_slice: pd.DataFrame,
    pivot_window: int = 3,
    zone_tolerance: float = 0.0025,
    rr_ratio: float = 2.0,
    live_only: bool = False,
):
    if df_slice is None or len(df_slice) < (pivot_window * 2 + 10):
        return []

    opens = df_slice["Open"].to_numpy(dtype=float)
    highs = df_slice["High"].to_numpy(dtype=float)
    lows = df_slice["Low"].to_numpy(dtype=float)
    closes = df_slice["Close"].to_numpy(dtype=float)
    idx_vals = df_slice.index
    n = len(df_slice)

    swing_highs, swing_lows = _find_pivots(highs, lows, window=pivot_window)
    setups = []
    used_indices = set()

    start_eval = (n - 1) if live_only else (pivot_window * 2 + 2)

    for i in range(start_eval, n):
        if i in used_indices:
            continue

        # 1. Support -> BUY Rejection (taariikh ka horraysa index i)
        prior_lows = [(p_idx, p_val) for (p_idx, p_val) in swing_lows if p_idx < i - 1]
        for p_idx, p_val in reversed(prior_lows):
            z_low = p_val * (1.0 - zone_tolerance)
            z_high = p_val * (1.0 + zone_tolerance)
            if _has_bullish_rejection(opens[i], highs[i], lows[i], closes[i], z_low, z_high):
                entry = float(closes[i])
                sl = float(min(lows[i], z_low) * (1.0 - zone_tolerance * 0.5))
                risk = entry - sl
                if risk <= 0:
                    continue
                tp = float(entry + risk * rr_ratio)

                used_indices.add(i)
                setups.append({
                    "breakout_pos": i,
                    "Pattern": "Support Rejection",
                    "Bias": "Bullish",
                    "signal": "BUY",
                    "Entry": round(entry, 6),
                    "SL": round(sl, 6),
                    "TP": round(tp, 6),
                    "entry": round(entry, 6),
                    "sl": round(sl, 6),
                    "tp": round(tp, 6),
                    "nodes": [
                        (idx_vals[p_idx], round(p_val, 6)),
                        (idx_vals[i], round(entry, 6)),
                    ],
                    "neckline_nodes": [
                        (idx_vals[p_idx], round(z_low, 6)),
                        (idx_vals[i], round(z_high, 6)),
                    ],
                })
                break

        if i in used_indices:
            continue

        # 2. Resistance -> SELL Rejection (taariikh ka horraysa index i)
        prior_highs = [(p_idx, p_val) for (p_idx, p_val) in swing_highs if p_idx < i - 1]
        for p_idx, p_val in reversed(prior_highs):
            z_low = p_val * (1.0 - zone_tolerance)
            z_high = p_val * (1.0 + zone_tolerance)
            if _has_bearish_rejection(opens[i], highs[i], lows[i], closes[i], z_low, z_high):
                entry = float(closes[i])
                sl = float(max(highs[i], z_high) * (1.0 + zone_tolerance * 0.5))
                risk = sl - entry
                if risk <= 0:
                    continue
                tp = float(entry - risk * rr_ratio)
                if tp <= 0:
                    continue

                used_indices.add(i)
                setups.append({
                    "breakout_pos": i,
                    "Pattern": "Resistance Rejection",
                    "Bias": "Bearish",
                    "signal": "SELL",
                    "Entry": round(entry, 6),
                    "SL": round(sl, 6),
                    "TP": round(tp, 6),
                    "entry": round(entry, 6),
                    "sl": round(sl, 6),
                    "tp": round(tp, 6),
                    "nodes": [
                        (idx_vals[p_idx], round(p_val, 6)),
                        (idx_vals[i], round(entry, 6)),
                    ],
                    "neckline_nodes": [
                        (idx_vals[p_idx], round(z_high, 6)),
                        (idx_vals[i], round(z_low, 6)),
                    ],
                })
                break

    setups.sort(key=lambda x: x["breakout_pos"])
    return setups


def backtest_strategy(
    df: pd.DataFrame,
    pivot_window: int = 3,
    zone_tolerance: float = 0.0025,
    rr_ratio: float = 2.0,
):
    if df is None or df.empty:
        return []
    req = {"Open", "High", "Low", "Close"}
    if not req.issubset(set(df.columns)):
        return []

    clean_df = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if len(clean_df) < (pivot_window * 2 + 10):
        return []

    setups = _detect_sr_setups(
        clean_df,
        pivot_window=pivot_window,
        zone_tolerance=zone_tolerance,
        rr_ratio=rr_ratio,
        live_only=False,
    )
    trades = []
    idx_vals = clean_df.index

    for s in setups:
        b_pos = s["breakout_pos"]
        is_bear = s["Bias"] == "Bearish"
        res, exit_pos, exit_price = _simulate_trade(
            clean_df,
            start_idx=b_pos,
            entry=s["Entry"],
            sl=s["SL"],
            tp=s["TP"],
            is_bear=is_bear,
        )
        trades.append({
            "Pattern": s["Pattern"],
            "Bias": s["Bias"],
            "Entry": s["Entry"],
            "SL": s["SL"],
            "TP": s["TP"],
            "entry": s["entry"],
            "sl": s["sl"],
            "tp": s["tp"],
            "Exit Index": str(idx_vals[exit_pos]),
            "Exit Price": round(float(exit_price), 6),
            "trade_result": res,
            "nodes": s["nodes"],
            "neckline_nodes": s["neckline_nodes"],
        })

    return trades


def run_full_analysis(
    df: pd.DataFrame,
    pivot_window: int = 3,
    zone_tolerance: float = 0.0025,
    rr_ratio: float = 2.0,
    live_only: bool = True,
):
    if df is None or df.empty:
        return {"signal": "NEUTRAL", "reason_code": "INSUFFICIENT_DATA", "nodes": [], "neckline_nodes": []}

    req = {"Open", "High", "Low", "Close"}
    if not req.issubset(set(df.columns)):
        return {"signal": "NEUTRAL", "reason_code": "INSUFFICIENT_DATA", "nodes": [], "neckline_nodes": []}

    clean_df = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if len(clean_df) < (pivot_window * 2 + 10):
        return {"signal": "NEUTRAL", "reason_code": "INSUFFICIENT_DATA", "nodes": [], "neckline_nodes": []}

    recent_df = clean_df.tail(220).copy()
    setups = _detect_sr_setups(
        recent_df,
        pivot_window=pivot_window,
        zone_tolerance=zone_tolerance,
        rr_ratio=rr_ratio,
        live_only=live_only,
    )

    if not setups:
        return {
            "signal": "NEUTRAL",
            "reason_code": "NO_PATTERN",
            "nodes": [],
            "neckline_nodes": [],
        }

    latest = setups[-1]
    return {
        "signal": latest["signal"],
        "pattern": latest["Pattern"],
        "bias": latest["Bias"],
        "reason_code": "VALID_SR_REJECTION",
        "entry": latest["entry"],
        "sl": latest["sl"],
        "tp": latest["tp"],
        "nodes": latest["nodes"],
        "neckline_nodes": latest["neckline_nodes"],
    }
