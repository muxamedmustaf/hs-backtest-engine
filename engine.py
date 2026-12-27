# -*- coding: utf-8 -*-
import numpy as np
import pandas as pd

REASON_MAP = {
    "VALID_SR_REJECTION": "تم رصد ارتداد واضح (Rejection) عند منطقة دعم أو مقاومة مؤكدة ضمن سياق السوق المناسب.",
    "INSUFFICIENT_DATA": "عدد الشموع غير كافٍ لتحليل هيكل السوق ومناطق الدعم والمقاومة.",
    "NO_PATTERN": "لا توجد إشارة ارتداد عالية الجودة متوافقة مع هيكل السوق حالياً.",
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


def _get_market_structure(prior_highs: list, prior_lows: list) -> str:
    """
    تحديد السياق الهيكلي من آخر قمتين وآخر قاعين مؤكدين فقط:
    - UPTREND: قمم أعلى وقيعان أعلى
    - DOWNTREND: قمم أدنى وقيعان أدنى
    - RANGE: تذبذب أو انتقال هيكلي
    """
    if len(prior_highs) < 2 or len(prior_lows) < 2:
        return "RANGE"

    h1, h2 = prior_highs[-2][1], prior_highs[-1][1]
    l1, l2 = prior_lows[-2][1], prior_lows[-1][1]

    if h2 > h1 and l2 > l1:
        return "UPTREND"
    if h2 < h1 and l2 < l1:
        return "DOWNTREND"
    return "RANGE"


def _cluster_levels(pivots: list, zone_tolerance: float):
    """
    تجميع القمم أو القيعان المتقاربة في مناطق (Zones) حقيقية مع حساب عدد اللمسات.
    """
    if not pivots:
        return []

    clusters = []
    for p_idx, p_val in pivots:
        matched = False
        for c in clusters:
            ref = c["level"]
            if abs(p_val - ref) / max(ref, 1e-12) <= zone_tolerance * 1.5:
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

    # ترتيب الأقوى أولاً (أكثر لمسات، ثم الأحدث)
    clusters.sort(key=lambda x: (x["touches"], x["last_idx"]), reverse=True)
    return clusters


def _has_bullish_rejection(
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    zone_low: float,
    zone_high: float,
) -> bool:
    """ارتداد صاعد واضح (BUY) عند منطقة دعم."""
    touches_zone = low_p <= zone_high and high_p >= zone_low
    closes_above = close_p > zone_high and close_p >= open_p * 0.999
    lower_wick = min(open_p, close_p) - low_p
    body = max(abs(close_p - open_p), 1e-9)
    strong_wick = lower_wick >= body * 1.2
    return bool(touches_zone and closes_above and strong_wick)


def _has_bearish_rejection(
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    zone_low: float,
    zone_high: float,
) -> bool:
    """ارتداد هابط واضح (SELL) عند منطقة مقاومة."""
    touches_zone = high_p >= zone_low and low_p <= zone_high
    closes_below = close_p < zone_low and close_p <= open_p * 1.001
    upper_wick = high_p - max(open_p, close_p)
    body = max(abs(close_p - open_p), 1e-9)
    strong_wick = upper_wick >= body * 1.2
    return bool(touches_zone and closes_below and strong_wick)


def _simulate_trade(
    df: pd.DataFrame,
    start_idx: int,
    entry: float,
    sl: float,
    tp: float,
    is_bear: bool,
):
    n = len(df)
    highs = df["High"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    closes = df["Close"].to_numpy(dtype=float)

    for j in range(start_idx + 1, n):
        h = highs[j]
        l = lows[j]
        if is_bear:
            # أولوية تحفظية: فحص وقف الخسارة أولاً داخل نفس الشمعة
            if h >= sl:
                return "LOSS", j, float(sl)
            if l <= tp:
                return "WIN", j, float(tp)
        else:
            if l <= sl:
                return "LOSS", j, float(sl)
            if h >= tp:
                return "WIN", j, float(tp)

    # إبقاء الصفقات غير المحسومة كـ OPEN لتجنب تضخيم نتائج الباكتيست
    last_idx = n - 1
    last_close = float(closes[last_idx])
    return "OPEN", last_idx, last_close


def _detect_sr_setups(
    df_slice: pd.DataFrame,
    pivot_window: int = 3,
    zone_tolerance: float = 0.0025,
    rr_ratio: float = 2.0,
    min_rr: float = 1.2,
    min_touches: int = 1,
    use_structure_filter: bool = True,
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

        # ✅ إصلاح Look-ahead Bias:
        # لا تُستخدم أي قمة أو قاع إلا بعد اكتمال شموع التأكيد (p_idx + pivot_window < i)
        prior_lows = [(p_idx, p_val) for (p_idx, p_val) in swing_lows if p_idx + pivot_window < i]
        prior_highs = [(p_idx, p_val) for (p_idx, p_val) in swing_highs if p_idx + pivot_window < i]

        structure = _get_market_structure(prior_highs, prior_lows)

        # 1. Support -> BUY Rejection (يُسمح بها في UPTREND أو RANGE عند تفعيل الفلتر)
        allow_buy = (not use_structure_filter) or (structure in ("UPTREND", "RANGE"))
        if allow_buy and prior_lows:
            support_zones = [
                z for z in _cluster_levels(prior_lows, zone_tolerance)
                if z["touches"] >= min_touches
            ]
            for zone in support_zones:
                p_val = zone["level"]
                p_idx = zone["last_idx"]
                z_low = p_val * (1.0 - zone_tolerance)
                z_high = p_val * (1.0 + zone_tolerance)

                if _has_bullish_rejection(opens[i], highs[i], lows[i], closes[i], z_low, z_high):
                    entry = float(closes[i])
                    sl = float(min(lows[i], z_low) * (1.0 - zone_tolerance * 0.5))
                    risk = entry - sl
                    if risk <= 0:
                        continue

                    # اختيار هدف منطقي عند أقرب مقاومة إن حققت min_rr، وإلا rr_ratio الافتراضي
                    default_tp = entry + risk * rr_ratio
                    res_above = sorted([val for (_, val) in prior_highs if val > entry])
                    tp = default_tp
                    if res_above:
                        nearest_res = res_above[0] * (1.0 - zone_tolerance * 0.2)
                        if (nearest_res - entry) / risk >= min_rr:
                            tp = float(min(nearest_res, default_tp))

                    used_indices.add(i)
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
                    })
                    break

        if i in used_indices:
            continue

        # 2. Resistance -> SELL Rejection (يُسمح بها في DOWNTREND أو RANGE عند تفعيل الفلتر)
        allow_sell = (not use_structure_filter) or (structure in ("DOWNTREND", "RANGE"))
        if allow_sell and prior_highs:
            resistance_zones = [
                z for z in _cluster_levels(prior_highs, zone_tolerance)
                if z["touches"] >= min_touches
            ]
            for zone in resistance_zones:
                p_val = zone["level"]
                p_idx = zone["last_idx"]
                z_low = p_val * (1.0 - zone_tolerance)
                z_high = p_val * (1.0 + zone_tolerance)

                if _has_bearish_rejection(opens[i], highs[i], lows[i], closes[i], z_low, z_high):
                    entry = float(closes[i])
                    sl = float(max(highs[i], z_high) * (1.0 + zone_tolerance * 0.5))
                    risk = sl - entry
                    if risk <= 0:
                        continue

                    default_tp = entry - risk * rr_ratio
                    sup_below = sorted([val for (_, val) in prior_lows if val < entry], reverse=True)
                    tp = default_tp
                    if sup_below:
                        nearest_sup = sup_below[0] * (1.0 + zone_tolerance * 0.2)
                        if (entry - nearest_sup) / risk >= min_rr:
                            tp = float(max(nearest_sup, default_tp))
                    if tp <= 0:
                        continue

                    used_indices.add(i)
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
                    })
                    break

    setups.sort(key=lambda x: x["breakout_pos"])
    return setups


def backtest_strategy(
    df: pd.DataFrame,
    pivot_window: int = 3,
    zone_tolerance: float = 0.0025,
    rr_ratio: float = 2.0,
    min_rr: float = 1.2,
    min_touches: int = 1,
    use_structure_filter: bool = True,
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
        min_rr=min_rr,
        min_touches=min_touches,
        use_structure_filter=use_structure_filter,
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
        min_rr=min_rr,
        min_touches=min_touches,
        use_structure_filter=use_structure_filter,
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
        "structure": latest["structure"],
        "touches": latest["touches"],
        "reason_code": "VALID_SR_REJECTION",
        "entry": latest["entry"],
        "sl": latest["sl"],
        "tp": latest["tp"],
        "nodes": latest["nodes"],
        "neckline_nodes": latest["neckline_nodes"],
    }
