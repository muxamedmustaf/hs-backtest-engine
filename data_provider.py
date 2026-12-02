# -*- coding: utf-8 -*-
import pandas as pd
import streamlit as st
from datetime import datetime
import time
import base64
import io
import requests

try:
    from github import Github
    HAS_GITHUB = True
except ImportError:
    HAS_GITHUB = False

PROVIDER = "twelve_data"
TWELVE_DATA_API_KEY = "951d7884292c4734aee5e4fc82878dc3"
TARGET_TIMEZONE = "GMT+2"

GITHUB_TOKEN = st.secrets.get("GITHUB_TOKEN", "YOUR_GITHUB_TOKEN_HERE")
GITHUB_REPO = st.secrets.get("GITHUB_REPO", "muxamedmustaf/hs-backtest-engine")
DATA_BRANCH = "main"
DATA_FOLDER = "market_data"


def get_github_repo():
    if not HAS_GITHUB or not GITHUB_TOKEN or GITHUB_TOKEN == "YOUR_GITHUB_TOKEN_HERE":
        return None
    try:
        g = Github(GITHUB_TOKEN)
        return g.get_repo(GITHUB_REPO)
    except Exception:
        return None


def _candidate_filenames(symbol, interval):
    raw = str(symbol).strip().upper()
    norm_usdt = raw.replace("/", "-").replace("_", "-")
    variants = {
        raw,
        norm_usdt,
        raw.replace("/", "_").replace("-", "_").replace("=", "_"),
        raw.replace("=X", "").replace("-USD", "_USD").replace("=F", "_F"),
        raw.replace("=", "_").replace("-", "_"),
        raw.replace("=X", "_X").replace("-USD", "_USD"),
    }
    if raw in ("XAUUSD", "GOLD", "GC=F"):
        variants.update({"XAUUSD", "GC_F", "XAU_USD"})
    if raw in ("BTC-USD", "BTCUSD", "BTC/USD", "BTC-USDT", "BTC/USDT"):
        variants.update({"BTC_USD", "BTC-USD", "BTC_USDT", "BTC-USDT"})

    names = []
    for v in variants:
        v_clean = v.strip("_")
        if v_clean:
            names.append(f"{DATA_FOLDER}/{v_clean}_{interval}.parquet")
    return list(dict.fromkeys(names))


def _normalize_df(df):
    if df is None or df.empty:
        return None
    out = df.copy()
    rename_map = {
        "open": "Open", "high": "High", "low": "Low",
        "close": "Close", "volume": "Volume"
    }
    out.rename(columns={k: v for k, v in rename_map.items() if k in out.columns}, inplace=True)
    if not isinstance(out.index, pd.DatetimeIndex):
        if "datetime" in out.columns:
            out.index = pd.to_datetime(out["datetime"], errors="coerce")
        elif "Date" in out.columns:
            out.index = pd.to_datetime(out["Date"], errors="coerce")
        else:
            out.index = pd.to_datetime(out.index, errors="coerce")
    out = out[~out.index.isna()]
    for col in ["Open", "High", "Low", "Close"]:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=[c for c in ["Open", "High", "Low", "Close"] if c in out.columns])
    out = out.sort_index()
    out = out[~out.index.duplicated(keep="last")]
    return out if not out.empty else None


def load_from_github(symbol, interval):
    if not GITHUB_REPO:
        return None
    headers = {}
    if GITHUB_TOKEN and GITHUB_TOKEN != "YOUR_GITHUB_TOKEN_HERE":
        headers["Authorization"] = f"token {GITHUB_TOKEN}"

    for file_path in _candidate_filenames(symbol, interval):
        raw_url = f"https://raw.githubusercontent.com/{GITHUB_REPO}/{DATA_BRANCH}/{file_path}"
        try:
            r = requests.get(raw_url, headers=headers, timeout=6)
            if r.status_code == 200:
                df = pd.read_parquet(io.BytesIO(r.content))
                norm = _normalize_df(df)
                if norm is not None:
                    return norm
        except Exception:
            continue
    return None


def save_to_github(symbol, interval, df):
    repo = get_github_repo()
    norm = _normalize_df(df)
    if repo is None or norm is None:
        return False
    clean_sym = str(symbol).strip().upper().replace("/", "_").replace("=", "_").replace("-", "_")
    file_path = f"{DATA_FOLDER}/{clean_sym}_{interval}.parquet"
    buffer = io.BytesIO()
    norm.to_parquet(buffer, engine="pyarrow")
    content = base64.b64encode(buffer.getvalue()).decode("utf-8")
    try:
        contents = repo.get_contents(file_path, ref=DATA_BRANCH)
        repo.update_file(contents.path, f"Update {symbol} {interval}", content, contents.sha, branch=DATA_BRANCH)
    except Exception:
        try:
            repo.create_file(file_path, f"Create {symbol} {interval}", content, branch=DATA_BRANCH)
        except Exception as e:
            st.error(f"فشل حفظ البيانات في GitHub: {e}")
            return False
    return True


def adjust_timezone(df):
    norm = _normalize_df(df)
    if norm is None:
        return None
    out = norm.copy()
    if getattr(out.index, "tz", None) is not None:
        out.index = out.index.tz_convert(None)
    out.index = out.index + pd.Timedelta(hours=2)
    return out


def _timeframe_twelve(tf):
    return {
        "1m": "1min", "2m": "1min", "5m": "5min", "15m": "15min",
        "30m": "30min", "60m": "1h", "1h": "1h", "4h": "4h", "1d": "1day"
    }.get(tf, "1h")


def _symbol_twelve(symbol):
    s = str(symbol).upper().strip()
    if s in ("GC=F", "XAUUSD", "GOLD"):
        return "XAU/USD"
    if s.endswith("-USDT"):
        base = s[:-5].strip("/-_")
        return f"{base}/USDT"
    if s.endswith("/USDT"):
        base = s[:-5].strip("/-_")
        return f"{base}/USDT"
    if s.endswith("USDT") and len(s) > 4 and s.isalpha():
        base = s[:-4]
        return f"{base}/USDT"
    if "-USD" in s:
        return s.replace("-USD", "/USD")
    if "/" in s:
        parts = [p.strip() for p in s.split("/") if p.strip()]
        if len(parts) == 2:
            return f"{parts[0]}/{parts[1]}"
    if s.endswith("=X"):
        s = s.replace("=X", "")
        if len(s) == 6:
            return f"{s[:3]}/{s[3:]}"
        return s
    if len(s) == 6 and s.isalpha():
        return f"{s[:3]}/{s[3:]}"
    return s


def _fetch_twelve(symbol, interval="1h", start_date=None, end_date=None):
    try:
        from twelvedata import TDClient
    except ImportError:
        return None

    td = TDClient(apikey=TWELVE_DATA_API_KEY)
    tf = _timeframe_twelve(interval)
    sym = _symbol_twelve(symbol)

    try:
        ts = td.time_series(symbol=sym, interval=tf, timezone="UTC", outputsize=5000)
        df = ts.as_pandas()
        if df is None or df.empty:
            return None
        df = df.iloc[::-1]
        norm = _normalize_df(df)
        if norm is None:
            return None
        if start_date and end_date:
            end_dt = pd.to_datetime(end_date) + pd.Timedelta(days=1)
            norm = norm[(norm.index >= pd.to_datetime(start_date)) & (norm.index <= end_dt)]
        time.sleep(2)
        return norm
    except Exception as e:
        st.error(f"خطأ من Twelve Data: {e}")
        return None


def fetch_data(symbol, interval="1h", period="3mo", start_date=None, end_date=None, cache_hours=None, force_download=False, **kwargs):
    df_github = load_from_github(symbol, interval)

    if not force_download and df_github is not None and not df_github.empty:
        if start_date and end_date:
            end_dt = pd.to_datetime(end_date) + pd.Timedelta(days=1)
            df_filtered = df_github[(df_github.index >= pd.to_datetime(start_date)) & (df_github.index <= end_dt)]
            if not df_filtered.empty:
                return adjust_timezone(df_filtered)
        return adjust_timezone(df_github)

    df_new = _fetch_twelve(symbol, interval, start_date, end_date)
    if df_new is not None and not df_new.empty:
        save_to_github(symbol, interval, df_new)
        return adjust_timezone(df_new)

    return adjust_timezone(df_github)
