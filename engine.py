# -*- coding: utf-8 -*-
import numpy as np
import pandas as pd

REASON_MAP = {
    "VALID_HS": "تم اكتشاف نموذج رأس وكتفين مكتمل مع كسر خط العنق.",
    "INSUFFICIENT_DATA": "عدد الشموع غير كافٍ لتحليل النموذج.",
    "NO_PATTERN": "لم يكتمل نموذج رأس وكتفين واضح ضمن النطاق الحالي.",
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


def _between_low(lows: np.ndarray, start_idx: int, end_idx: int):
    if end_idx <= start_idx + 1:
        idx = min(max(start_idx + 1, 0), len(lows) - 1)
        return idx, float(lows[idx])
    sub = lows[start_idx + 1 : end_idx]
    rel_idx = int(np.argmin(sub))
    abs_idx = start_idx + 1 + rel_idx
    return abs_idx, float(lows[abs_idx])


def _between_high(highs: np.ndarray, start_idx: int, end_idx: int):
    if end_idx <= start_idx + 1:
        idx = min(max(start_idx + 1, 0), len(highs) - 1)
        return idx, float(highs[idx])
    sub = highs[start_idx + 1 : end_idx]
    rel_idx = int(np.argmax(sub))
    abs_idx = start_idx + 1 + rel_idx
    return abs_idx, float(highs[abs_idx])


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
    if is_bear:
        pnl = entry - last_close
    else:
        pnl = last_close - entry

    if abs(pnl) < 1e-12:
        res = "OPEN"
    else:
        res = "WIN" if pnl > 0 else "LOSS"
    return res, last_idx, last_close


def _detect_patterns_in_slice(df_slice: pd.DataFrame, pivot_window: int = 3):
    if df_slice is None or len(df_slice) < (pivot_window * 2 + 12):
        return []

    highs = df_slice["High"].to_numpy(dtype=float)
    lows = df_slice["Low"].to_numpy(dtype=float)
    closes = df_slice["Close"].to_numpy(dtype=float)
    idx_vals = df_slice.index

    swing_highs, swing_lows = _find_pivots(highs, lows, window=pivot_window)
    found = []
    used_breakout_indices = set()

    # 1. Head & Shoulders (Bearish -> STRONG SELL / Bearish H&S)
    if len(swing_highs) >= 3:
        for k in range(len(swing_highs) - 2):
            ls_i, ls_p = swing_highs[k]
            hd_i, hd_p = swing_highs[k + 1]
            rs_i, rs_p = swing_highs[k + 2]

            if not (hd_p > ls_p and hd_p > rs_p):
                continue

            shoulder_diff = abs(ls_p - rs_p) / max(hd_p, 1e-9)
            if shoulder_diff > 0.08:
                continue

            n1_i, n1_p = _between_low(lows, ls_i, hd_i)
            n2_i, n2_p = _between_low(lows, hd_i, rs_i)

            if n2_i <= n1_i:
                continue

            # Neckline line projected across pattern
            slope = (n2_p - n1_p) / max(n2_i - n1_i, 1)

            for b_i in range(rs_i + 1, len(df_slice)):
                if b_i in used_breakout_indices:
                    continue
                neck_at_b = n1_p + slope * (b_i - n1_i)
                if closes[b_i] < neck_at_b:
                    entry = float(closes[b_i])
                    sl = float(max(rs_p, neck_at_b))
                    risk = sl - entry
                    if risk <= 0:
                        continue
                    pattern_height = max(hd_p - min(n1_p, n2_p), risk)
                    tp = float(entry - pattern_height)
                    if tp <= 0:
                        continue

                    used_breakout_indices.add(b_i)
                    nodes = [
                        (idx_vals[ls_i], ls_p),
                        (idx_vals[n1_i], n1_p),
                        (idx_vals[hd_i], hd_p),
                        (idx_vals[n2_i], n2_p),
                        (idx_vals[rs_i], rs_p),
                    ]
                    neckline_nodes = [
                        (idx_vals[n1_i], n1_p),
                        (idx_vals[b_i], float(neck_at_b)),
                    ]
                    found.append({
                        "breakout_pos": b_i,
                        "Pattern": "Head & Shoulders",
                        "Bias": "Bearish",
                        "signal": "STRONG SELL",
                        "Entry": round(entry, 6),
                        "SL": round(sl, 6),
                        "TP": round(tp, 6),
                        "entry": round(entry, 6),
                        "sl": round(sl, 6),
                        "tp": round(tp, 6),
                        "nodes": nodes,
                        "neckline_nodes": neckline_nodes,
                    })
                    break

    # 2. Inverse Head & Shoulders (Bullish -> STRONG BUY / Bullish IH&S)
    if len(swing_lows) >= 3:
        for k in range(len(swing_lows) - 2):
            ls_i, ls_p = swing_lows[k]
            hd_i, hd_p = swing_lows[k + 1]
            rs_i, rs_p = swing_lows[k + 2]

            if not (hd_p < ls_p and hd_p < rs_p):
                continue

            shoulder_diff = abs(ls_p - rs_p) / max(max(ls_p, rs_p), 1e-9)
            if shoulder_diff > 0.08:
                continue

            n1_i, n1_p = _between_high(highs, ls_i, hd_i)
            n2_i, n2_p = _between_high(highs, hd_i, rs_i)

            if n2_i <= n1_i:
                continue

            slope = (n2_p - n1_p) / max(n2_i - n1_i, 1)

            for b_i in range(rs_i + 1, len(df_slice)):
                if b_i in used_breakout_indices:
                    continue
                neck_at_b = n1_p + slope * (b_i - n1_i)
                if closes[b_i] > neck_at_b:
                    entry = float(closes[b_i])
                    sl = float(min(rs_p, neck_at_b))
                    risk = entry - sl
                    if risk <= 0:
                        continue
                    pattern_height = max(max(n1_p, n2_p) - hd_p, risk)
                    tp = float(entry + pattern_height)

                    used_breakout_indices.add(b_i)
                    nodes = [
                        (idx_vals[ls_i], ls_p),
                        (idx_vals[n1_i], n1_p),
                        (idx_vals[hd_i], hd_p),
                        (idx_vals[n2_i], n2_p),
                        (idx_vals[rs_i], rs_p),
                    ]
                    neckline_nodes = [
                        (idx_vals[n1_i], n1_p),
                        (idx_vals[b_i], float(neck_at_b)),
                    ]
                    found.append({
                        "breakout_pos": b_i,
                        "Pattern": "Inverse H&S",
                        "Bias": "Bullish",
                        "signal": "STRONG BUY",
                        "Entry": round(entry, 6),
                        "SL": round(sl, 6),
                        "TP": round(tp, 6),
                        "entry": round(entry, 6),
                        "sl": round(sl, 6),
                        "tp": round(tp, 6),
                        "nodes": nodes,
                        "neckline_nodes": neckline_nodes,
                    })
                    break

    found.sort(key=lambda x: x["breakout_pos"])
    return found


def backtest_strategy(df: pd.DataFrame, pivot_window: int = 3):
    if df is None or df.empty:
        return []
    req = {"Open", "High", "Low", "Close"}
    if not req.issubset(set(df.columns)):
        return []

    clean_df = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if len(clean_df) < (pivot_window * 2 + 12):
        return []

    patterns = _detect_patterns_in_slice(clean_df, pivot_window=pivot_window)
    trades = []
    idx_vals = clean_df.index

    for p in patterns:
        b_pos = p["breakout_pos"]
        is_bear = p["Bias"] == "Bearish"
        res, exit_pos, exit_price = _simulate_trade(
            clean_df,
            start_idx=b_pos,
            entry=p["Entry"],
            sl=p["SL"],
            tp=p["TP"],
            is_bear=is_bear,
        )
        trades.append({
            "Pattern": p["Pattern"],
            "Bias": p["Bias"],
            "Entry": p["Entry"],
            "SL": p["SL"],
            "TP": p["TP"],
            "entry": p["entry"],
            "sl": p["sl"],
            "tp": p["tp"],
            "Exit Index": str(idx_vals[exit_pos]),
            "Exit Price": round(float(exit_price), 6),
            "trade_result": res,
            "nodes": p["nodes"],
            "neckline_nodes": p["neckline_nodes"],
        })

    return trades


def run_full_analysis(df: pd.DataFrame, pivot_window: int = 3):
    if df is None or df.empty:
        return {"signal": "NEUTRAL", "reason_code": "INSUFFICIENT_DATA", "nodes": [], "neckline_nodes": []}

    req = {"Open", "High", "Low", "Close"}
    if not req.issubset(set(df.columns)):
        return {"signal": "NEUTRAL", "reason_code": "INSUFFICIENT_DATA", "nodes": [], "neckline_nodes": []}

    clean_df = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if len(clean_df) < (pivot_window * 2 + 12):
        return {"signal": "NEUTRAL", "reason_code": "INSUFFICIENT_DATA", "nodes": [], "neckline_nodes": []}

    # Search recent window so live scan focuses on active/recent setups
    recent_df = clean_df.tail(220).copy()
    patterns = _detect_patterns_in_slice(recent_df, pivot_window=pivot_window)

    if not patterns:
        return {
            "signal": "NEUTRAL",
            "reason_code": "NO_PATTERN",
            "nodes": [],
            "neckline_nodes": [],
        }

    latest = patterns[-1]
    return {
        "signal": latest["signal"],
        "pattern": latest["Pattern"],
        "bias": latest["Bias"],
        "reason_code": "VALID_HS",
        "entry": latest["entry"],
        "sl": latest["sl"],
        "tp": latest["tp"],
        "nodes": latest["nodes"],
        "neckline_nodes": latest["neckline_nodes"],
    }
