# -*- coding: utf-8 -*-
import numpy as np
import pandas as pd

REASON_MAP = {
    "VALID_SR_REJECTION": "تم رصد ارتداد واضح (Rejection) عند منطقة دعم مؤكدة ضمن سياق السوق المناسب.",
    "INSUFFICIENT_DATA": "عدد الشموع غير كافٍ لتحليل هيكل السوق ومناطق الدعم.",
    "NO_PATTERN": "لا توجد إشارة ارتداد عالية الجودة متوافقة مع هيكل السوق حالياً.",
    "INVALIDATED_SETUP": "تم إبطال الإشارة السابقة بسبب اختراق أو زخم معاكس.",
}


def _compute_atr(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(closes)
    atr = np.full(n, np.nan, dtype=float)
    if n < 2:
        return atr
    prev_close = np.roll(closes, 1)
    tr = np.maximum(
        highs - lows,
        np.maximum(np.abs(highs - prev_close), np.abs(lows - prev_close)),
    )
    tr[0] = highs[0] - lows[0]
    alpha = 1.0 / max(period, 1)
    curr = tr[0]
    atr[0] = curr
    for i in range(1, n):
        curr = (1.0 - alpha) * curr + alpha * tr[i]
        atr[i] = curr
    return atr


def _compute_ema(closes: np.ndarray, period: int) -> np.ndarray:
    n = len(closes)
    ema = np.full(n, np.nan, dtype=float)
    if n == 0 or period <= 1:
        return closes.astype(float).copy()
    alpha = 2.0 / (period + 1.0)
    curr = float(closes[0])
    ema[0] = curr
    for i in range(1, n):
        curr = alpha * float(closes[i]) + (1.0 - alpha) * curr
        ema[i] = curr
    return ema


def _confirmed_pivots_up_to(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    eval_idx: int,
    window: int = 3,
    lookback_bars: int = 220,
):
    """
    يستخرج القمم والقيعان المؤكدة حتى eval_idx فقط دون أي تسرب مستقبلي،
    ويستبعد المستويات التي تم كسرها بإغلاق صريح قبل eval_idx.
    """
    start_scan = max(window, eval_idx - lookback_bars)
    end_confirm = eval_idx - window
    if end_confirm <= start_scan:
        return [], []

    raw_highs = []
    raw_lows = []
    for p in range(start_scan, end_confirm):
        h_slice = highs[p - window : p + window + 1]
        l_slice = lows[p - window : p + window + 1]
        if highs[p] == np.max(h_slice) and np.sum(h_slice == highs[p]) == 1:
            raw_highs.append((p, float(highs[p])))
        if lows[p] == np.min(l_slice) and np.sum(l_slice == lows[p]) == 1:
            raw_lows.append((p, float(lows[p])))

    valid_highs = []
    for p_idx, p_val in raw_highs:
        post_closes = closes[p_idx + window : eval_idx]
        if len(post_closes) == 0 or np.max(post_closes) <= p_val * 1.003:
            valid_highs.append((p_idx, p_val))

    valid_lows = []
    for p_idx, p_val in raw_lows:
        post_closes = closes[p_idx + window : eval_idx]
        if len(post_closes) == 0 or np.min(post_closes) >= p_val * 0.997:
            valid_lows.append((p_idx, p_val))

    return valid_highs, valid_lows


def _get_market_structure(prior_highs: list, prior_lows: list) -> str:
    if len(prior_highs) < 2 or len(prior_lows) < 2:
        return "RANGE"
    h1, h2 = prior_highs[-2][1], prior_highs[-1][1]
    l1, l2 = prior_lows[-2][1], prior_lows[-1][1]
    if h2 > h1 and l2 > l1:
        return "UPTREND"
    if h2 < h1 and l2 < l1:
        return "DOWNTREND"
    return "RANGE"


def _cluster_levels(pivots: list, tol_ratio: float):
    if not pivots:
        return []
    clusters = []
    for p_idx, p_val in pivots:
        matched = False
        for c in clusters:
            ref = c["level"]
            if abs(p_val - ref) / max(ref, 1e-12) <= tol_ratio * 1.5:
                c["values"].append(p_val)
                c["indices"].append(p_idx)
                c["level"] = float(np.mean(c["values"]))
                c["touches"] = len(c["values"])
                c["last_idx"] = max(c["indices"])
                matched = True
                break
        if not matched:
            clusters.append({
                "level": float(p_val),
                "values": [float(p_val)],
                "indices": [int(p_idx)],
                "touches": 1,
                "last_idx": int(p_idx),
            })
    clusters.sort(key=lambda x: (x["touches"], x["last_idx"]), reverse=True)
    return clusters


def _has_bullish_rejection(
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    zone_low: float,
    zone_high: float,
    atr_val: float,
) -> bool:
    touches_zone = low_p <= zone_high and high_p >= zone_low
    closes_above = close_p > zone_high and close_p >= open_p * 0.999
    lower_wick = min(open_p, close_p) - low_p
    body = max(abs(close_p - open_p), 1e-9)
    strong_wick = lower_wick >= body * 1.2
    atr_ok = True if (np.isnan(atr_val) or atr_val <= 0) else (lower_wick >= atr_val * 0.25)
    return bool(touches_zone and closes_above and strong_wick and atr_ok)


def _has_bearish_rejection(
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    zone_low: float,
    zone_high: float,
    atr_val: float,
) -> bool:
    touches_zone = high_p >= zone_low and low_p <= zone_high
    closes_below = close_p < zone_low and close_p <= open_p * 1.001
    upper_wick = high_p - max(open_p, close_p)
    body = max(abs(close_p - open_p), 1e-9)
    strong_wick = upper_wick >= body * 1.2
    atr_ok = True if (np.isnan(atr_val) or atr_val <= 0) else (upper_wick >= atr_val * 0.25)
    return bool(touches_zone and closes_below and strong_wick and atr_ok)


def _simulate_trade(
    df: pd.DataFrame,
    start_idx: int,
    entry: float,
    sl: float,
    tp: float,
    is_bear: bool,
    max_holding_bars: int = 120,
    atr_arr: np.ndarray | None = None,
):
    n = len(df)
    highs = df["High"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    closes = df["Close"].to_numpy(dtype=float)

    limit_idx = min(n - 1, start_idx + max_holding_bars) if max_holding_bars > 0 else (n - 1)

    for j in range(start_idx + 1, limit_idx + 1):
        h = highs[j]
        l = lows[j]
        c = closes[j]
        atr_j = atr_arr[j] if (atr_arr is not None and j < len(atr_arr)) else np.nan

        if is_bear:
            if h >= sl:
                return "LOSS", j, float(sl)
            if not np.isnan(atr_j) and atr_j > 0 and c > sl + atr_j * 1.5:
                return "INVALIDATED", j, float(c)
            if l <= tp:
                return "WIN", j, float(tp)
        else:
            if l <= sl:
                return "LOSS", j, float(sl)
            if not np.isnan(atr_j) and atr_j > 0 and c < sl - atr_j * 1.5:
                return "INVALIDATED", j, float(c)
            if h >= tp:
                return "WIN", j, float(tp)

    if limit_idx < n - 1:
        return "EXPIRED", limit_idx, float(closes[limit_idx])

    last_idx = n - 1
    return "OPEN", last_idx, float(closes[last_idx])


def _prepare_clean_df(df: pd.DataFrame) -> pd.DataFrame | None:
    if df is None or df.empty:
        return None
    req = {"Open", "High", "Low", "Close"}
    if not req.issubset(set(df.columns)):
        return None
    clean = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if clean.empty:
        return None
    clean = clean[~clean.index.duplicated(keep="last")].sort_index()
    valid_price = (
        (clean["Open"] > 0)
        & (clean["High"] > 0)
        & (clean["Low"] > 0)
        & (clean["Close"] > 0)
        & (clean["High"] >= clean["Low"])
    )
    clean = clean[valid_price]
    return clean if not clean.empty else None


def _detect_sr_setups(
    df_slice: pd.DataFrame,
    pivot_window: int = 3,
    zone_tolerance: float = 0.0025,
    rr_ratio: float = 2.0,
    min_rr: float = 1.2,
    min_touches: int = 1,
    use_structure_filter: bool = True,
    use_ema_filter: bool = False,
    use_volume_filter: bool = False,
    allow_short: bool = False,
    lookback_bars: int = 220,
    cooldown_bars: int = 3,
    live_only: bool = False,
):
    if df_slice is None or len(df_slice) < (pivot_window * 2 + 12):
        return []

    opens = df_slice["Open"].to_numpy(dtype=float)
    highs = df_slice["High"].to_numpy(dtype=float)
    lows = df_slice["Low"].to_numpy(dtype=float)
    closes = df_slice["Close"].to_numpy(dtype=float)
    idx_vals = df_slice.index
    n = len(df_slice)

    atr = _compute_atr(highs, lows, closes, period=14)
    ema_fast = _compute_ema(closes, 50)
    ema_slow = _compute_ema(closes, 200)

    has_vol = "Volume" in df_slice.columns
    vols = df_slice["Volume"].to_numpy(dtype=float) if has_vol else None

    setups = []
    last_signal_idx = -10**9
    start_eval = (n - 1) if live_only else (pivot_window * 2 + 4)

    for i in range(start_eval, n):
        if i - last_signal_idx < cooldown_bars:
            continue

        prior_highs, prior_lows = _confirmed_pivots_up_to(
            highs, lows, closes, eval_idx=i, window=pivot_window, lookback_bars=lookback_bars
        )
        structure = _get_market_structure(prior_highs, prior_lows)

        atr_i = atr[i]
        dyn_tol = zone_tolerance
        if not np.isnan(atr_i) and atr_i > 0 and closes[i] > 0:
            atr_ratio = atr_i / closes[i]
            dyn_tol = float(np.clip(max(zone_tolerance, atr_ratio * 0.35), zone_tolerance * 0.5, 0.03))

        vol_ok = True
        if use_volume_filter and vols is not None and i >= 20:
            vol_avg = np.nanmean(vols[i - 20 : i])
            if vol_avg > 0:
                vol_ok = bool(vols[i] >= vol_avg * 0.9)

        if not vol_ok:
            continue

        # 1. Support -> BUY
        ema_buy_ok = True
        if use_ema_filter and n >= 200 and not np.isnan(ema_slow[i]):
            ema_buy_ok = bool(closes[i] >= ema_fast[i] * 0.98 or closes[i] >= ema_slow[i] * 0.97)

        allow_buy = ((not use_structure_filter) or (structure in ("UPTREND", "RANGE"))) and ema_buy_ok
        if allow_buy and prior_lows:
            support_zones = [
                z for z in _cluster_levels(prior_lows, dyn_tol)
                if z["touches"] >= min_touches
            ]
            for zone in support_zones:
                p_val = zone["level"]
                p_idx = zone["last_idx"]
                z_low = p_val * (1.0 - dyn_tol)
                z_high = p_val * (1.0 + dyn_tol)

                if _has_bullish_rejection(opens[i], highs[i], lows[i], closes[i], z_low, z_high, atr_i):
                    entry = float(closes[i])
                    buffer_val = atr_i * 0.25 if (not np.isnan(atr_i) and atr_i > 0) else (entry * dyn_tol * 0.5)
                    sl = float(min(lows[i], z_low) - buffer_val)
                    risk = entry - sl
                    if risk <= 0:
                        continue

                    default_tp = entry + risk * rr_ratio
                    res_above = sorted([val for (_, val) in prior_highs if val > entry])
                    tp = default_tp
                    if res_above:
                        nearest_res = res_above[0] * (1.0 - dyn_tol * 0.2)
                        if (nearest_res - entry) / risk >= min_rr:
                            tp = float(min(nearest_res, default_tp))

                    last_signal_idx = i
                    setups.append({
                        "breakout_pos": i,
                        "Pattern": "Support Rejection",
                        "Bias": "Bullish",
                        "signal": "BUY",
                        "structure": structure,
                        "touches": zone["touches"],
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
                        "chart_meta": {
                            "anchor_index": str(idx_vals[p_idx]),
                            "signal_index": str(idx_vals[i]),
                            "draw_mode": "anchored_segment",
                        },
                    })
                    break

        if last_signal_idx == i or not allow_short:
            continue

        # 2. Resistance -> SELL (معطّل افتراضياً: allow_short=False)
        ema_sell_ok = True
        if use_ema_filter and n >= 200 and not np.isnan(ema_slow[i]):
            ema_sell_ok = bool(closes[i] <= ema_fast[i] * 1.02 or closes[i] <= ema_slow[i] * 1.03)

        allow_sell = ((not use_structure_filter) or (structure in ("DOWNTREND", "RANGE"))) and ema_sell_ok
        if allow_sell and prior_highs:
            resistance_zones = [
                z for z in _cluster_levels(prior_highs, dyn_tol)
                if z["touches"] >= min_touches
            ]
            for zone in resistance_zones:
                p_val = zone["level"]
                p_idx = zone["last_idx"]
                z_low = p_val * (1.0 - dyn_tol)
                z_high = p_val * (1.0 + dyn_tol)

                if _has_bearish_rejection(opens[i], highs[i], lows[i], closes[i], z_low, z_high, atr_i):
                    entry = float(closes[i])
                    buffer_val = atr_i * 0.25 if (not np.isnan(atr_i) and atr_i > 0) else (entry * dyn_tol * 0.5)
                    sl = float(max(highs[i], z_high) + buffer_val)
                    risk = sl - entry
                    if risk <= 0:
                        continue

                    default_tp = entry - risk * rr_ratio
                    sup_below = sorted([val for (_, val) in prior_lows if val < entry], reverse=True)
                    tp = default_tp
                    if sup_below:
                        nearest_sup = sup_below[0] * (1.0 + dyn_tol * 0.2)
                        if (entry - nearest_sup) / risk >= min_rr:
                            tp = float(max(nearest_sup, default_tp))
                    if tp <= 0:
                        continue

                    last_signal_idx = i
                    setups.append({
                        "breakout_pos": i,
                        "Pattern": "Resistance Rejection",
                        "Bias": "Bearish",
                        "signal": "SELL",
                        "structure": structure,
                        "touches": zone["touches"],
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
                        "chart_meta": {
                            "anchor_index": str(idx_vals[p_idx]),
                            "signal_index": str(idx_vals[i]),
                            "draw_mode": "anchored_segment",
                        },
                    })
                    break

    return setups


def backtest_strategy(
    df: pd.DataFrame,
    pivot_window: int = 3,
    zone_tolerance: float = 0.0025,
    rr_ratio: float = 2.0,
    min_rr: float = 1.2,
    min_touches: int = 1,
    use_structure_filter: bool = True,
    use_ema_filter: bool = False,
    use_volume_filter: bool = False,
    allow_short: bool = False,
    lookback_bars: int = 220,
    cooldown_bars: int = 3,
    max_holding_bars: int = 120,
):
    clean_df = _prepare_clean_df(df)
    if clean_df is None or len(clean_df) < (pivot_window * 2 + 12):
        return []

    atr_arr = _compute_atr(
        clean_df["High"].to_numpy(dtype=float),
        clean_df["Low"].to_numpy(dtype=float),
        clean_df["Close"].to_numpy(dtype=float),
        period=14,
    )

    setups = _detect_sr_setups(
        clean_df,
        pivot_window=pivot_window,
        zone_tolerance=zone_tolerance,
        rr_ratio=rr_ratio,
        min_rr=min_rr,
        min_touches=min_touches,
        use_structure_filter=use_structure_filter,
        use_ema_filter=use_ema_filter,
        use_volume_filter=use_volume_filter,
        allow_short=allow_short,
        lookback_bars=lookback_bars,
        cooldown_bars=cooldown_bars,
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
            max_holding_bars=max_holding_bars,
            atr_arr=atr_arr,
        )
        trades.append({
            "Pattern": s["Pattern"],
            "Bias": s["Bias"],
            "Structure": s["structure"],
            "Touches": s["touches"],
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
            "chart_meta": s["chart_meta"],
        })

    return trades


def run_full_analysis(
    df: pd.DataFrame,
    pivot_window: int = 3,
    zone_tolerance: float = 0.0025,
    rr_ratio: float = 2.0,
    min_rr: float = 1.2,
    min_touches: int = 1,
    use_structure_filter: bool = True,
    use_ema_filter: bool = False,
    use_volume_filter: bool = False,
    allow_short: bool = False,
    lookback_bars: int = 220,
    cooldown_bars: int = 3,
    max_holding_bars: int = 120,
    live_only: bool = True,
):
    clean_df = _prepare_clean_df(df)
    if clean_df is None or len(clean_df) < (pivot_window * 2 + 12):
        return {"signal": "NEUTRAL", "reason_code": "INSUFFICIENT_DATA", "nodes": [], "neckline_nodes": []}

    recent_df = clean_df.tail(max(lookback_bars + pivot_window * 4, 260)).copy()
    setups = _detect_sr_setups(
        recent_df,
        pivot_window=pivot_window,
        zone_tolerance=zone_tolerance,
        rr_ratio=rr_ratio,
        min_rr=min_rr,
        min_touches=min_touches,
        use_structure_filter=use_structure_filter,
        use_ema_filter=use_ema_filter,
        use_volume_filter=use_volume_filter,
        allow_short=allow_short,
        lookback_bars=lookback_bars,
        cooldown_bars=cooldown_bars,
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
    atr_arr = _compute_atr(
        recent_df["High"].to_numpy(dtype=float),
        recent_df["Low"].to_numpy(dtype=float),
        recent_df["Close"].to_numpy(dtype=float),
        period=14,
    )
    status, _, _ = _simulate_trade(
        recent_df,
        start_idx=latest["breakout_pos"],
        entry=latest["entry"],
        sl=latest["sl"],
        tp=latest["tp"],
        is_bear=(latest["Bias"] == "Bearish"),
        max_holding_bars=max_holding_bars,
        atr_arr=atr_arr,
    )

    if status == "INVALIDATED" and live_only:
        return {
            "signal": "NEUTRAL",
            "reason_code": "INVALIDATED_SETUP",
            "nodes": [],
            "neckline_nodes": [],
        }

    return {
        "signal": latest["signal"],
        "pattern": latest["Pattern"],
        "bias": latest["Bias"],
        "structure": latest["structure"],
        "touches": latest["touches"],
        "status": status,
        "reason_code": "VALID_SR_REJECTION",
        "entry": latest["entry"],
        "sl": latest["sl"],
        "tp": latest["tp"],
        "nodes": latest["nodes"],
        "neckline_nodes": latest["neckline_nodes"],
        "chart_meta": latest["chart_meta"],
    }
