# -*- coding: utf-8 -*-
import calendar, datetime
import streamlit as st, yfinance as yf, plotly.graph_objects as go, pandas as pd
import numpy as np
from plotly.subplots import make_subplots
from data_provider import fetch_data, get_github_repo

# ✅ set_page_config يجب أن يكون أول أمر Streamlit
st.set_page_config(page_title="H&S Hunter Pro", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")

# ⬇️ استيراد آمن يمنع الانهيار ⬇️
try:
    from engine import run_full_analysis, backtest_strategy
except Exception as e:
    st.error(f"تأكد من وجود ملف engine.py وخلوه من الأخطاء: {e}")
    st.stop()

try:
    from engine import REASON_MAP
except ImportError:
    REASON_MAP = {}

try:
    from ffff import get_symbols_from_sheet
    SHEET_ENABLED = True
except ImportError:
    SHEET_ENABLED = False
    def get_symbols_from_sheet(*args, **kwargs): return [], "ملف ffff.py غير موجود."

st.markdown("""
<head><meta charset="UTF-8"></head>
<style>
    [data-testid="stSidebar"] { display: none !important; }
    [data-testid="collapsedControl"] { display: none !important; }
    .main .block-container { max-width: 98% !important; padding: 5.4rem 1.25rem 2rem 1.25rem !important; }
    html, body, [class*="css"] { direction: rtl; text-align: right; font-size: 16px; }
    h1, h2, h3, h4, h5, h6 { direction: rtl; text-align: right; margin-bottom: 1rem; }
    label, .stRadio label, .stTextInput label, .stSelectbox label, .stMultiSelect label { direction: rtl; text-align: right; margin-bottom: 0.5rem; }
    .stButton > button { direction: rtl; text-align: center; padding: 0.6rem 1rem; font-size: 1rem; }
    .stAlert, .stInfo, .stSuccess, .stWarning, .stError { direction: rtl; text-align: right; padding: 1rem; font-size: 16px; font-weight: bold;}
    .stDataFrame { direction: ltr; }
    div[data-testid="stHorizontalBlock"] { gap: 1.5rem; }
    div[data-testid="stVerticalBlock"] { gap: 1rem; }
    
    header[data-testid="stHeader"] {
        position: sticky !important;
        top: 0 !important;
        z-index: 999990 !important;
        background: rgba(255, 255, 255, 0.96) !important;
        backdrop-filter: blur(8px);
        border-bottom: 1px solid #e6e8ef;
        visibility: visible !important;
        opacity: 1 !important;
    }

    .sticky-top-toolbar {
        position: fixed !important;
        top: 0 !important;
        left: 0 !important;
        right: 0 !important;
        width: 100% !important;
        z-index: 999995 !important;
        background: rgba(255, 255, 255, 0.98) !important;
        backdrop-filter: blur(8px);
        border-bottom: 1px solid #d8dee9;
        border-radius: 0 0 12px 12px;
        padding: 0.45rem 0.85rem;
        box-shadow: 0 4px 14px rgba(15, 23, 42, 0.12);
    }

    .float-top {
        position: fixed; bottom: 80px; right: 20px; z-index: 99999;
        background-color: #E91E63; color: white !important; border-radius: 50%;
        width: 55px; height: 55px; display: flex; align-items: center; justify-content: center;
        font-size: 28px; text-decoration: none; box-shadow: 0 4px 10px rgba(0,0,0,0.4);
        cursor: pointer; border: none;
    }
    .float-top:hover { background-color: #C2185B; color: white; }
    .js-plotly-plot .plotly, .js-plotly-plot .main-svg { touch-action: pan-y pinch-zoom !important; }
    .chart-exit-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.5rem;
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 0.4rem 0.75rem;
        margin-bottom: 0.45rem;
    }
</style>
<div id="top"></div>
<a href="javascript:void(0);" class="float-top" onclick="
    var main = document.querySelector('.main');
    var appView = document.querySelector('div[data-testid=\'stAppViewContainer\']');
    var scrollable = document.querySelector('section.main');
    if(main) main.scrollTo({top: 0, behavior: 'smooth'});
    if(appView) appView.scrollTo({top: 0, behavior: 'smooth'});
    if(scrollable) scrollable.scrollTo({top: 0, behavior: 'smooth'});
    window.scrollTo({top: 0, behavior: 'smooth'});
" title="العودة للأعلى">⬆️</a>
""", unsafe_allow_html=True)

SHEET_ID = "1TXvF6RhSgfJ631UpnWB38Ww1OMvZVx7VonDB_y1pO3s"
DEFAULT_SHEET_NAME = "GOLD"
DEFAULT_COL_NAME = "TOKENS"

ALL_GLOBAL_INTERVALS = ["1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "4h", "1d", "5d", "1wk", "1mo", "3mo"]
ALL_PERIODS = ["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"]

IC_MARKETS_SPECS = {
    "BTC-USD":  {"contract": 1,      "min_lot": 0.01, "step": 0.01, "pip": 1.0,    "cat": "🪙 Crypto"},
    "ETH-USD":  {"contract": 1,      "min_lot": 0.01, "step": 0.01, "pip": 1.0,    "cat": "🪙 Crypto"},
    "EURUSD":   {"contract": 100000, "min_lot": 0.01, "step": 0.01, "pip": 0.0001, "cat": "💵 Major"},
    "GBPUSD":   {"contract": 100000, "min_lot": 0.01, "step": 0.01, "pip": 0.0001, "cat": "💵 Major"},
    "USDJPY=X": {"contract": 100000, "min_lot": 0.01, "step": 0.01, "pip": 0.01,   "cat": "💴 JPY"},
    "USDCHF=X": {"contract": 100000, "min_lot": 0.01, "step": 0.01, "pip": 0.0001, "cat": "💵 Major"},
    "USDCAD=X": {"contract": 100000, "min_lot": 0.01, "step": 0.01, "pip": 0.0001, "cat": "💵 Major"},
    "AUDUSD=X": {"contract": 100000, "min_lot": 0.01, "step": 0.01, "pip": 0.0001, "cat": "💵 Major"},
    "NZDUSD=X": {"contract": 100000, "min_lot": 0.01, "step": 0.01, "pip": 0.0001, "cat": "💵 Major"},
}

PLOTLY_CONFIG = {'responsive': True, 'scrollZoom': True, 'displaylogo': False, 'displayModeBar': True, 'modeBarButtonsToRemove': [], 'dragmode': 'pan', 'doubleClick': 'reset+autosize'}

def fix_symbol(sym):
    sym = str(sym).strip().upper()
    if sym in ("XAUUSD", "GOLD"): return "GC=F"
    if "/" in sym:
        base, quote = [p.strip() for p in sym.split("/", 1)]
        if quote == "USDT":
            return f"{base}-USDT"
        if quote == "USD":
            return f"{base}-USD"
        return f"{base}{quote}=X"
    if sym.endswith("-USDT") or sym.endswith("-USD"):
        return sym
    if sym.endswith("USDT") and len(sym) > 4:
        return f"{sym[:-4]}-USDT"
    if len(sym) == 6 and sym.isalpha():
        return f"{sym}=X"
    return sym

def pip_size_for(symbol):
    s = str(symbol).upper()
    for key, spec in IC_MARKETS_SPECS.items():
        if key.upper() == s: return spec["pip"]
    if "XAU" in s or "GOLD" in s: return 0.1
    if "XAG" in s or "SILVER" in s: return 0.01
    if any(x in s for x in ["BTC", "ETH"]): return 1.0
    if "JPY" in s: return 0.01
    return 0.0001

@st.cache_data(ttl=3600, show_spinner="جاري جلب العملات من الشيت...")
def get_available_symbols():
    s = set(IC_MARKETS_SPECS.keys())
    sheet_count = 0
    error_msg = None
    
    if SHEET_ENABLED:
        try:
            result = get_symbols_from_sheet(SHEET_ID, DEFAULT_SHEET_NAME, DEFAULT_COL_NAME)
            if isinstance(result, tuple) and len(result) == 2:
                sheet_symbols, err = result
                if err: error_msg = err
                elif sheet_symbols and isinstance(sheet_symbols, list):
                    for x in sheet_symbols: 
                        if x and str(x).lower() != 'nan':
                            s.add(str(x).strip().upper())
                    sheet_count = len(sheet_symbols)
            elif isinstance(result, list):
                for x in result: s.add(str(x).strip().upper())
                sheet_count = len(result)
        except Exception as e: 
            error_msg = str(e)
            
    return sorted(s), sheet_count, error_msg

all_symbols, sheet_count, sheet_error = get_available_symbols()

@st.cache_data(ttl=3600, show_spinner=False)
def _cached_smart_fetch(symbol, interval, source_choice, start_date=None, end_date=None, period=None):
    df = None
    force_dl = True if "الإنترنت" in source_choice else False
    
    if "GitHub" in source_choice or "الإنترنت" in source_choice:
        try:
            if start_date and end_date: 
                df = fetch_data(symbol, interval=interval, start_date=start_date, end_date=end_date, force_download=force_dl)
            else: 
                df = fetch_data(symbol, interval=interval, period=period, force_download=force_dl)
        except Exception:
            df = None

    if df is None or "Yahoo" in source_choice:
        try:
            if start_date and end_date:
                df = yf.download(fix_symbol(symbol), start=start_date, end=end_date, interval=interval, progress=False, auto_adjust=False)
            else:
                df = yf.download(fix_symbol(symbol), period=period, interval=interval, progress=False, auto_adjust=False)
        except Exception:
            df = None

    if df is not None and isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df

@st.cache_data(ttl=3600, show_spinner=False)
def _cached_backtest(symbol, interval, start_date, end_date, period, source_choice):
    df = _cached_smart_fetch(symbol, interval, source_choice, start_date=start_date, end_date=end_date, period=period)
    if df is None or df.empty: 
        return None, None, "فشل جلب البيانات أو لا توجد بيانات في هذه الفترة.", {}
    try: 
        trades = backtest_strategy(df)
    except Exception as e: 
        return df, None, f"خطأ داخل محرك البحث (engine.py): {str(e)}", {}
    return df, trades, None, {}

@st.cache_data(ttl=1800, show_spinner=False)
def _cached_live(symbol, interval, period, source_choice):
    df = _cached_smart_fetch(symbol, interval, source_choice, period=period)
    if df is None or df.empty: return None, None
    try: res = run_full_analysis(df)
    except Exception: return df, None
    return df, res

@st.cache_data(ttl=3600, show_spinner=False)
def _prepare_chart_data(symbol, interval, start_date, end_date, period, source_choice):
    df = _cached_smart_fetch(symbol, interval, source_choice, start_date=start_date, end_date=end_date, period=period)
    if df is None or df.empty: return None
    df = df.copy()
    df["EMA50"] = df["Close"].ewm(span=50, adjust=False).mean()
    df["EMA200"] = df["Close"].ewm(span=200, adjust=False).mean()
    return df

def compute_pips(df):
    if df is None or df.empty: return df
    df = df.copy()
    def _f(v): return float(v) if pd.notna(v) else None
    pips_l = []
    for _, row in df.iterrows():
        pip = pip_size_for(row.get("symbol") or row.get("Symbol") or "")
        e = _f(row.get("Entry"))
        x = _f(row.get("Exit Price"))
        bias = str(row.get("Bias") or "").upper()
        is_sell = "BEAR" in bias
        p = (e - x) / pip if (e and x and is_sell) else (x - e) / pip if (e and x) else None
        pips_l.append(round(p, 1) if p is not None else None)
    df["Pips"] = pips_l
    return df

def compute_dollar_pnl(df, capital=1000.0, risk_pct=2.0):
    if df is None or df.empty: return df
    df = df.copy()
    usd_list = []
    
    for _, row in df.iterrows():
        sym = str(row.get("symbol") or row.get("Symbol") or "").upper()
        try: 
            e = float(row.get("Entry"))
            x = float(row.get("Exit Price"))
            sl = float(row.get("SL"))
        except: 
            usd_list.append(None); continue
        
        # ✅ فلترة NaN قبل أي عملية حسابية
        if not (np.isfinite(e) and np.isfinite(x) and np.isfinite(sl)):
            usd_list.append(None); continue
            
        is_sell = "BEAR" in str(row.get("Bias")).upper()
        risk_distance = abs(e - sl)
        if risk_distance == 0: risk_distance = 1e-5
        
        max_risk_usd = capital * (risk_pct / 100)
        
        # ✅ تنظيف اللاحقة قبل فحص USD (رموز Yahoo مثل EURUSD=X)
        sym_clean = sym.replace("=X", "").replace("=F", "").replace("-", "").upper()
        
        if "BTC" in sym_clean or "ETH" in sym_clean: 
            lot_size = max_risk_usd / risk_distance
            pnl = ((x - e) if not is_sell else (e - x)) * lot_size
        elif "XAU" in sym_clean or "GC" in sym_clean: 
            lot_size = max_risk_usd / (risk_distance * 100)
            pnl = ((x - e) if not is_sell else (e - x)) * lot_size * 100
        else:
            if sym_clean.endswith("USD"):
                lot_size = max_risk_usd / (risk_distance * 100000)
                pnl = ((x - e) if not is_sell else (e - x)) * lot_size * 100000
            else:
                lot_size = max_risk_usd / (risk_distance * 100000)
                pnl = ((x - e) if not is_sell else (e - x)) * lot_size * 100000 / x if x else None
                
        usd_list.append(round(pnl, 2) if pnl is not None and np.isfinite(pnl) else None)
        
    df["PnL_USD"] = usd_list
    return df

def draw_pattern(fig, source):
    if source is None: return
    nodes = source.get("nodes", [])
    neckline_nodes = source.get("neckline_nodes", [])
    
    if len(nodes) > 0:
        nx = [n[0] for n in nodes]
        ny = [n[1] for n in nodes]
        fig.add_trace(go.Scatter(x=nx, y=ny, mode="lines+markers", name="Pattern", line=dict(color="#FF9800", width=2, dash="dot")), row=1, col=1)
        
    if len(neckline_nodes) == 2:
        nl_x = [neckline_nodes[0][0], neckline_nodes[1][0]]
        nl_y = [neckline_nodes[0][1], neckline_nodes[1][1]]
        fig.add_trace(go.Scatter(x=nl_x, y=nl_y, mode="lines", name="Neckline", line=dict(color="#2196F3", width=2)), row=1, col=1)

def render_current_price_box(sym, df):
    if df is None or df.empty or "Close" not in df.columns:
        st.warning(f"⚠️ لا توجد بيانات سعرية حالية لـ {sym}.")
        return
    last_close = float(df["Close"].iloc[-1])
    prev_close = float(df["Close"].iloc[-2]) if len(df) > 1 else last_close
    diff = last_close - prev_close
    pct = (diff / prev_close * 100.0) if prev_close else 0.0
    high_last = float(df["High"].iloc[-1]) if "High" in df.columns else last_close
    low_last = float(df["Low"].iloc[-1]) if "Low" in df.columns else last_close
    ts_last = str(df.index[-1])

    c1, c2, c3 = st.columns(3)
    c1.metric(f"السعر الحالي ({sym})", f"{last_close:.5f}", f"{diff:+.5f} ({pct:+.2f}%)")
    c2.metric("أعلى / أدنى (آخر شمعة)", f"{high_last:.5f} / {low_last:.5f}")
    c3.info(f"🕒 آخر تحديث: {ts_last}")

def render_chart_fast(sym, cur, df_chart_full, chart_mode="adaptive"):
    if df_chart_full is None or df_chart_full.empty:
        st.warning(f"⚠️ لا توجد بيانات كافية لرسم الشارت لـ {sym}.")
        return

    if isinstance(cur, dict):
        pass
    elif cur is None:
        cur = {}
    elif hasattr(cur, "to_dict"):
        cur = cur.to_dict()
    else:
        try:
            cur = dict(cur)
        except Exception:
            cur = {}
    nodes = cur.get("nodes", [])
    df_full = df_chart_full.copy()

    if nodes and len(nodes) >= 2:
        try:
            pattern_start = pd.to_datetime(nodes[0][0])
            pattern_end = pd.to_datetime(nodes[-1][0])
            span = pattern_end - pattern_start
            if span <= pd.Timedelta(0):
                span = pd.Timedelta(hours=24)

            if chart_mode == "adaptive":
                x_min = pattern_start - span * 1.5
                x_max = pattern_end + span * 1.5
                idx_min = max(0, df_full.index.searchsorted(x_min))
                idx_max = min(len(df_full), df_full.index.searchsorted(x_max))
                df_window = df_full.iloc[idx_min:idx_max].copy()
                if len(df_window) > 250:
                    mid = len(df_window) // 2
                    df_window = df_window.iloc[max(0, mid-125):min(len(df_window), mid+125)]
                if df_window.empty:
                    df_window = df_full.tail(150).copy()
                    x_min, x_max = df_window.index[0], df_window.index[-1]
            else:
                df_window = df_full.copy()
                x_min, x_max = df_window.index[0], df_window.index[-1]
        except Exception:
            df_window = df_full.tail(150).copy()
            x_min, x_max = df_window.index[0], df_window.index[-1]
    else:
        df_window = df_full.tail(150).copy()
        x_min, x_max = df_window.index[0], df_window.index[-1]

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.8, 0.2])
    fig.add_trace(go.Candlestick(x=df_window.index, open=df_window["Open"], high=df_window["High"], low=df_window["Low"], close=df_window["Close"], name="Price"), row=1, col=1)
    
    if "EMA50" in df_window.columns: fig.add_trace(go.Scatter(x=df_window.index, y=df_window["EMA50"], line=dict(color="orange", width=1), name="EMA 50"), row=1, col=1)
    if "EMA200" in df_window.columns: fig.add_trace(go.Scatter(x=df_window.index, y=df_window["EMA200"], line=dict(color="blue", width=1), name="EMA 200"), row=1, col=1)
    
    if nodes:
        draw_pattern(fig, cur)
        try:
            e_val = float(cur.get("entry") or 0)
            s_val = float(cur.get("sl") or 0)
            t_val = float(cur.get("tp") or 0)
            
            if e_val > 0: fig.add_hline(y=e_val, line_dash="dash", line_color="#2196F3", annotation_text=f"الدخول: {e_val}", annotation_position="top left", row=1, col=1)
            if s_val > 0: fig.add_hline(y=s_val, line_dash="dash", line_color="#F44336", annotation_text=f"وقف الخسارة: {s_val}", annotation_position="bottom left", row=1, col=1)
            if t_val > 0: fig.add_hline(y=t_val, line_dash="dash", line_color="#4CAF50", annotation_text=f"الهدف: {t_val}", annotation_position="top left", row=1, col=1)
        except Exception:
            pass
    
    if "Volume" in df_window.columns:
        fig.add_trace(go.Bar(x=df_window.index, y=df_window["Volume"], name="Volume", marker_color='rgba(158, 158, 158, 0.5)'), row=2, col=1)
    
    fig.update_layout(
        template="plotly_white", height=650, autosize=True, xaxis_rangeslider_visible=False, 
        dragmode="pan", hovermode="x unified", margin=dict(l=10, r=60, t=40, b=40), 
        yaxis=dict(side="right", showgrid=True, gridcolor="#EEEEEE", fixedrange=False, automargin=True),
        yaxis2=dict(side="right", showgrid=False, fixedrange=False, automargin=True),
        xaxis=dict(showgrid=True, gridcolor="#F5F5F5", range=[x_min, x_max], fixedrange=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5)
    )
    st.markdown("""
    <div class="chart-exit-bar">
        <span style="font-weight:bold;font-size:14px;">📊 شارت: """ + str(sym) + """</span>
        <button type="button" onclick="
            var els = [document.querySelector('.main'), document.querySelector('div[data-testid=\'stAppViewContainer\']'), document.querySelector('section.main'), window];
            els.forEach(function(el){ if(el && el.scrollTo) el.scrollTo({top: 0, behavior: 'smooth'}); });
        " style="background:#1e293b;color:#fff;border:none;border-radius:6px;padding:0.35rem 0.75rem;font-size:13px;font-weight:bold;cursor:pointer;">🔝 القائمة العلوية</button>
    </div>
    """, unsafe_allow_html=True)
    st.plotly_chart(fig, use_container_width=True, config=PLOTLY_CONFIG)

with st.expander("⚙️ إدارة البيانات (GitHub) - اضغط للفتح", expanded=False):
    repo = get_github_repo()
    if repo:
        st.success(f"✅ متصل بـ: {repo.full_name}")
        
        if sheet_count > 0: st.success(f"📊 تم جلب **{sheet_count}** عملة من الشيت بنجاح + العملات الافتراضية. الإجمالي: **{len(all_symbols)}** عملة.")
        else: st.error(f"⚠️ فشل جلب العملات من الشيت! السبب: {sheet_error if sheet_error else 'قد يكون اسم الشيت أو العمود غير صحيح.'}")
        
        dl_mode = st.radio("طريقة التنزيل:", ["الكل (شيت)", "مجموعة محددة", "عملة واحدة"], horizontal=True, key="dl_mode")
        intvs_to_dl = st.multiselect("اختر الأطُر الزمنية للتنزيل:", ALL_GLOBAL_INTERVALS, default=["1h", "4h"], key="dl_intvs")
        
        if dl_mode == "الكل (شيت)":
            st.info(f"سيتم تنزيل **جميع** العملات ({len(all_symbols)} عملة).")
            if st.button("📥 تنزيل وحفظ الكل", use_container_width=True):
                with st.status("جاري تحديث البيانات وحفظها...", expanded=True) as status:
                    for i, sym in enumerate(all_symbols):
                        st.write(f"[{i+1}/{len(all_symbols)}] تحديث {sym}...")
                        for intv in intvs_to_dl:
                            _cached_smart_fetch(fix_symbol(sym), intv, "الإنترنت", period="max")
                    st.cache_data.clear()
                    status.update(label="✅ تم التحديث والحفظ!", state="complete", expanded=False)
                    
        elif dl_mode == "مجموعة محددة":
            selected_syms = st.multiselect("اختر العملات المراد تنزيلها:", all_symbols, default=all_symbols[:5], key="dl_selected_syms")
            if st.button("📥 تنزيل وحفظ المحدد", use_container_width=True) and selected_syms:
                with st.status(f"جاري تحديث {len(selected_syms)} عملات...", expanded=True) as status:
                    for i, sym in enumerate(selected_syms):
                        st.write(f"[{i+1}/{len(selected_syms)}] تحديث {sym}...")
                        for intv in intvs_to_dl:
                            _cached_smart_fetch(fix_symbol(sym), intv, "الإنترنت", period="max")
                    st.cache_data.clear()
                    status.update(label="✅ تم التحديث والحفظ!", state="complete", expanded=False)
                    
        elif dl_mode == "عملة واحدة":
            single_sym = st.text_input("أدخل رمز العملة (مثال: XAUUSD أو EURUSD):", value="BTC-USD", key="single_dl_sym")
            if st.button("📥 تنزيل وحفظ العملة", use_container_width=True) and single_sym:
                with st.status(f"جاري تحديث {single_sym}...", expanded=True) as status:
                    for intv in intvs_to_dl:
                        st.write(f"تحديث {single_sym} للإطار {intv}...")
                        _cached_smart_fetch(fix_symbol(single_sym), intv, "الإنترنت", period="max")
                    st.cache_data.clear()
                    status.update(label=f"✅ تم تحديث {single_sym}!", state="complete", expanded=False)
    else:
        st.warning("⚠️ لم يتم ربط GitHub. يرجى إضافة التوكن في الإعدادات.")

st.markdown('<div class="sticky-top-toolbar">', unsafe_allow_html=True)
_tb_c1, _tb_c2 = st.columns([3, 1])
with _tb_c1:
    app_mode = st.radio("وضع التطبيق:", ["🚀 الماسح الحي", "🧪 مختبر الاختبار الرجعي"], horizontal=True, key="top_toolbar_app_mode")
with _tb_c2:
    if st.button("🔄 تحديث البيانات", use_container_width=True, key="top_toolbar_refresh"):
        st.cache_data.clear()
        st.rerun()
st.markdown('</div>', unsafe_allow_html=True)

# ================= BACKTEST MODE =================
if app_mode == "🧪 مختبر الاختبار الرجعي":
    st.markdown("### 🧪 مختبر الكتف والكتفين (H&S)")
    
    bt_data_source = st.radio(
        "📁 مصدر البيانات للمحاكاة:",
        ["📁 البيانات المحفوظة (GitHub - سريع جداً)", "🌐 جلب مباشر من الإنترنت (API - قد يكون بطيئاً)", "🌐 Yahoo Finance (بديل)"],
        horizontal=True
    )

    bt_mode = st.radio("طريقة الفحص:", ["سهم فردي", "🎯 مجموعة"], horizontal=True)
    if bt_mode == "سهم فردي":
        bt_symbols = [st.text_input("رمز الأصل", value="BTC-USD")]
    else:
        c1, c2 = st.columns(2)
        if c1.button("✅ تحديد كل العملات (من الشيت والافتراضية)", use_container_width=True):
            st.session_state["bt_selected_symbols"] = all_symbols; st.rerun()
        if c2.button("❌ إلغاء التحديد", use_container_width=True):
            st.session_state["bt_selected_symbols"] = []; st.rerun()
        if "bt_selected_symbols" not in st.session_state: st.session_state["bt_selected_symbols"] = ["BTC-USD"]
        bt_symbols = st.multiselect("اختر:", all_symbols, key="bt_selected_symbols")

    now = datetime.datetime.now()
    st.markdown("#### 📅 اختيار الفترة الزمنية")
    date_mode = st.radio("طريقة تحديد الفترة:", ["📅 تواريخ مخصصة", "⏳ فترة سريعة"], horizontal=True, key="bt_date_mode")
    
    sd, ed, period = None, None, None
    if date_mode == "📅 تواريخ مخصصة":
        c1, c2, c3 = st.columns(3)
        sd = c1.date_input("من:", value=datetime.date(now.year-1, 1, 1)).strftime("%Y-%m-%d")
        ed = c2.date_input("إلى:", value=datetime.date.today()).strftime("%Y-%m-%d")
        interval = c3.selectbox("الإطار الزمني:", ALL_GLOBAL_INTERVALS, index=ALL_GLOBAL_INTERVALS.index("1h"))
    else:
        c1, c2 = st.columns(2)
        period = c1.selectbox("اختر الفترة السريعة:", ALL_PERIODS, index=ALL_PERIODS.index("1y"))
        interval = c2.selectbox("الإطار الزمني:", ALL_GLOBAL_INTERVALS, index=ALL_GLOBAL_INTERVALS.index("1h"))

    if st.button("📊 بدء المحاكاة", use_container_width=True) and bt_symbols:
        results, dfs, all_stats = [], {}, []
        
        with st.status(f"جاري محاكاة {len(bt_symbols)} رموز...", expanded=True) as status:
            for i, sym in enumerate(bt_symbols):
                st.write(f"⏳ **جاري معالجة {sym}** (خطوة {i+1}/{len(bt_symbols)})...")
                df, trades, error_msg, stats = _cached_backtest(fix_symbol(sym), interval, sd, ed, period, bt_data_source)
                
                if error_msg:
                    st.error(f"❌ **{sym}:** {error_msg}")
                    continue 
                    
                if df is not None:
                    dfs[sym] = df
                    if stats: stats["symbol"] = sym; all_stats.append(stats)
                    
                    if trades:
                        tdf = pd.DataFrame(trades)
                        # ✅ إضافة عمود symbol حتى تعمل حسابات البيبس والدولار بشكل صحيح
                        tdf["symbol"] = sym
                        results.append({"symbol": sym, "trades_df": tdf, "total": len(tdf)})
                        st.success(f"✅ تم العثور على {len(tdf)} نموذج لـ {sym}.")
                    else:
                        st.warning(f"⚠️ **{sym}:** لم يتم العثور على أي نماذج H&S في هذه الفترة.")
            
            if results:
                status.update(label=f"✅ اكتملت المحاكاة. تم العثور على نماذج في {len(results)} أصول.", state="complete", expanded=False)
            else:
                status.update(label="⚠️ اكتملت المحاكاة. لم يتم العثور على أي نماذج.", state="error", expanded=True)

        st.session_state["bt_results"] = results
        st.session_state["bt_dfs"] = dfs
        st.session_state["bt_stats"] = all_stats
        st.session_state["bt_sd"], st.session_state["bt_ed"], st.session_state["bt_period"], st.session_state["bt_int"] = sd, ed, period, interval

    if "bt_results" in st.session_state and not st.session_state["bt_results"] and st.session_state.get("bt_dfs"):
        st.info("ℹ️ لم يكتمل نموذج H&S في الفترة المحددة، لكن يمكنك متابعة السعر الحالي والشارت أدناه:")
        dfs_only = st.session_state["bt_dfs"]
        sel_no_sig_sym = st.selectbox("اختر الأصل لعرض السعر والشارت:", list(dfs_only.keys()), key="bt_no_sig_sym")
        df_no_sig = _prepare_chart_data(fix_symbol(sel_no_sig_sym), st.session_state["bt_int"], st.session_state["bt_sd"], st.session_state["bt_ed"], st.session_state["bt_period"], bt_data_source)
        if df_no_sig is None or df_no_sig.empty:
            df_no_sig = dfs_only[sel_no_sig_sym]
        render_current_price_box(sel_no_sig_sym, df_no_sig)
        render_chart_fast(sel_no_sig_sym, {}, df_no_sig, "adaptive")

    if "bt_results" in st.session_state and st.session_state["bt_results"]:
        rl = st.session_state["bt_results"]
        all_dfs = [r["trades_df"] for r in rl if not r["trades_df"].empty]
        
        if all_dfs:
            tab1, tab2, tab3, tab4 = st.tabs(["📉 الرسوم البيانية", "📋 جدول كل الإشارات", "🧠 التشخيص الذكي", "🧮 الحاسبات التفاعلية"])
            
            with tab4:
                st.subheader("🧮 الحاسبات التفاعلية وإدارة المخاطر")
                
                st.markdown("#### 1️⃣ الإعدادات العامة للحساب")
                c1, c2 = st.columns(2)
                capital = c1.number_input("رأس المال الكلي ($):", min_value=10.0, value=1000.0, step=100.0, key="calc_capital")
                risk_per_trade_pct = c2.slider("نسبة المخاطرة لكل صفقة (%):", min_value=1, max_value=10, value=2, key="calc_risk_pct")
                
                max_risk_usd = capital * (risk_per_trade_pct / 100)
                st.info(f"💰 أقصى خسارة مسموحة لكل صفقة: **${max_risk_usd:.2f}**")
                
                st.markdown("---")
                st.markdown("#### 2️⃣ حاسبة الإشارة الحالية والنتائج الكلية")
                
                opts = [f"{r['symbol']} ({r['total']})" for r in rl]
                sel_idx_calc = st.selectbox("اختر الأصل للتحليل:", opts, key="calc_sel_sym")
                ai_calc = rl[opts.index(sel_idx_calc)]
                sym_calc, tdf_calc = ai_calc["symbol"], ai_calc["trades_df"]
                
                if not tdf_calc.empty:
                    tdf_calc = compute_dollar_pnl(compute_pips(tdf_calc), capital=capital, risk_pct=risk_per_trade_pct)
                    
                    sig_options = [f"إشارة {i+1} | اتجاه: {'بيع 🔴' if 'Bear' in str(tdf_calc.iloc[i].get('Bias', '')) else 'شراء 🟢'}" for i in range(len(tdf_calc))]
                    selected_sig_str = st.selectbox("اختر الإشارة لعرض تفاصيلها:", sig_options, index=len(tdf_calc)-1, key="calc_sig_idx")
                    sig_idx = sig_options.index(selected_sig_str)
                    
                    cur_calc = tdf_calc.iloc[sig_idx]
                    e_val = float(cur_calc.get("Entry", 0))
                    s_val = float(cur_calc.get("SL", 0))
                    t_val = float(cur_calc.get("TP", 0))
                    is_bear = "Bear" in str(cur_calc.get("Bias", ""))
                    
                    if e_val > 0:
                        risk_pts = abs(e_val - s_val)
                        reward_pts = abs(t_val - e_val)
                        risk_move_pct = (risk_pts / e_val) * 100
                        reward_move_pct = (reward_pts / e_val) * 100
                        rr = reward_move_pct / risk_move_pct if risk_move_pct > 0 else 0
                        
                        col1, col2, col3, col4 = st.columns(4)
                        col1.metric("سعر الدخول", f"{e_val:.5f}", "بيع" if is_bear else "شراء", delta_color="inverse" if is_bear else "normal")
                        col2.metric("وقف الخسارة (SL)", f"{s_val:.5f}", f"-{risk_move_pct:.2f}%", delta_color="inverse")
                        col3.metric("الهدف (TP)", f"{t_val:.5f}", f"+{reward_move_pct:.2f}%", delta_color="normal")
                        col4.metric("نسبة المخاطرة/الربح", f"1 : {rr:.2f}")
                        
                        st.markdown("##### 📊 ملخص جميع إشارات هذا الأصل بالدولار:")
                        wins = tdf_calc[tdf_calc["trade_result"] == "WIN"]
                        losses = tdf_calc[tdf_calc["trade_result"] == "LOSS"]
                        
                        total_profit_usd = wins["PnL_USD"].sum() if "PnL_USD" in wins else 0
                        total_loss_usd = losses["PnL_USD"].sum() if "PnL_USD" in losses else 0
                        net_pnl = total_profit_usd + total_loss_usd
                        
                        c1, c2, c3, c4 = st.columns(4)
                        c1.metric("إجمالي الأرباح", f"+${total_profit_usd:.2f}", f"{len(wins)} صفقة", delta_color="normal")
                        c2.metric("إجمالي الخسائر", f"${total_loss_usd:.2f}", f"{len(losses)} صفقة", delta_color="inverse")
                        c3.metric("صافي الربح/الخسارة", f"${net_pnl:.2f}", delta_color="normal" if net_pnl > 0 else "inverse")
                        c4.metric("نسبة النجاح", f"{(len(wins)/len(tdf_calc)*100):.1f}%" if len(tdf_calc)>0 else "0%")

            with tab2:
                st.subheader("📋 قائمة بجميع الإشارات التي تم العثور عليها")
                opts = [f"{r['symbol']} ({r['total']})" for r in rl]
                sel_idx = st.selectbox("اختر الأصل لعرض إشاراته:", opts, key="table_sel")
                ai = rl[opts.index(sel_idx)]
                sym, tdf = ai["symbol"], ai["trades_df"]
                
                if not tdf.empty:
                    # ✅ استخدام نفس قيم رأس المال/المخاطرة من تبويب الحاسبة
                    cap_tbl = st.session_state.get("calc_capital", 1000.0)
                    risk_tbl = st.session_state.get("calc_risk_pct", 2)
                    tdf_pips = compute_pips(tdf)
                    tdf_pips = compute_dollar_pnl(tdf_pips, capital=cap_tbl, risk_pct=risk_tbl)
                    display_cols = ["Pattern", "Bias", "Entry", "SL", "TP", "Exit Index", "Exit Price", "trade_result", "Pips", "PnL_USD"]
                    available_cols = [c for c in display_cols if c in tdf_pips.columns]
                    st.dataframe(tdf_pips[available_cols], use_container_width=True, height=600)

            with tab3:
                st.subheader("📊 تحليل النتائج وخطة التطوير الذاتي")
                combined_df = pd.concat(all_dfs, ignore_index=True)
                # ✅ استخدام القيم من الحاسبة بدلاً من التثبيت
                cap_diag = st.session_state.get("calc_capital", 1000.0)
                risk_diag = st.session_state.get("calc_risk_pct", 2)
                combined_df = compute_dollar_pnl(compute_pips(combined_df), capital=cap_diag, risk_pct=risk_diag) 
                
                closed = combined_df[combined_df["trade_result"].isin(["WIN", "LOSS"])]
                wins = len(closed[closed["trade_result"] == "WIN"])
                losses = len(closed[closed["trade_result"] == "LOSS"])
                wr = round((wins / len(closed) * 100), 1) if len(closed) > 0 else 0
                
                total_profit_all = closed[closed["trade_result"] == "WIN"]["PnL_USD"].sum()
                total_loss_all = closed[closed["trade_result"] == "LOSS"]["PnL_USD"].sum()
                
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("إجمالي المغلقة", len(closed))
                c2.metric("الرابحة", wins, f"{wr}%")
                c3.metric("إجمالي الأرباح الكلية", f"+${total_profit_all:.2f}", delta_color="normal")
                c4.metric("إجمالي الخسائر الكلية", f"${total_loss_all:.2f}", delta_color="inverse")

            with tab1:
                opts = [f"{r['symbol']} ({r['total']})" for r in rl]
                ai = rl[opts.index(st.selectbox("اختر الأصل:", opts, key="chart_sel"))]
                sym, tdf = ai["symbol"], ai["trades_df"]
                
                if not tdf.empty:
                    chart_mode_label = st.radio("نطاق الرسم:", ["📉 الرسم المتكيف (سريع جداً)", "🗺️ كامل الفترة (قد يكون بطيئاً)"], horizontal=True)
                    chart_mode = "adaptive" if "المتكيف" in chart_mode_label else "full"
                    
                    si = st.session_state.get(f"signal_index_{sym}", len(tdf)-1)
                    if si >= len(tdf) or si < 0:
                        si = len(tdf) - 1
                        st.session_state[f"signal_index_{sym}"] = si

                    n1, n2, n3 = st.columns([1, 2, 1])
                    with n1:
                        if st.button("⬅️ السابق", use_container_width=True, key="bt_prev_top"): st.session_state[f"signal_index_{sym}"] = max(0, si - 1); st.rerun()
                    with n2:
                        st.markdown(f"<div style='text-align:center;padding-top:8px;font-weight:bold;'>إشارة {si+1} من {len(tdf)}</div>", unsafe_allow_html=True)
                    with n3:
                        if st.button("التالي ➡️", use_container_width=True, key="bt_next_top"): st.session_state[f"signal_index_{sym}"] = min(len(tdf)-1, si + 1); st.rerun()
                            
                    cur = tdf.iloc[si]
                    
                    df_chart = _prepare_chart_data(fix_symbol(sym), st.session_state["bt_int"], st.session_state["bt_sd"], st.session_state["bt_ed"], st.session_state["bt_period"], bt_data_source)
                    render_current_price_box(sym, df_chart)
                    render_chart_fast(sym, cur, df_chart, chart_mode)
                    
                    st.markdown("<br>", unsafe_allow_html=True)
                    n4, n5, n6 = st.columns([1, 2, 1])
                    with n4:
                        if st.button("⬅️ السابق", key="bt_prev_bottom", use_container_width=True): st.session_state[f"signal_index_{sym}"] = max(0, si - 1); st.rerun()
                    with n6:
                        if st.button("التالي ➡️", key="bt_next_bottom", use_container_width=True): st.session_state[f"signal_index_{sym}"] = min(len(tdf)-1, si + 1); st.rerun()

# ================= LIVE SCAN MODE =================
else:
    st.markdown("### 🚀 الماسح الحي")
    
    live_data_source = st.radio(
        "📡 مصدر البيانات:",
        ["📁 البيانات المحفوظة (GitHub - سريع جداً)", "🌐 جلب مباشر من الإنترنت (API - قد يكون بطيئاً)", "🌐 Yahoo Finance (بديل)"],
        horizontal=True
    )

    live_mode = st.radio("طريقة الفحص:", ["سهم فردي", "🎯 مجموعة"], horizontal=True, key="live_mode_radio")
    if live_mode == "سهم فردي":
        symbols = [st.text_input("رمز:", value="BTC-USD", key="live_sym_input")]
    else:
        c1, c2 = st.columns(2)
        if c1.button("✅ تحديد كل العملات (من الشيت والافتراضية)", use_container_width=True, key="live_sel_all"):
            st.session_state["live_selected_symbols"] = all_symbols; st.rerun()
        if c2.button("❌ إلغاء التحديد", use_container_width=True, key="live_clr_all"):
            st.session_state["live_selected_symbols"] = []; st.rerun()
        if "live_selected_symbols" not in st.session_state: st.session_state["live_selected_symbols"] = ["BTC-USD"]
        symbols = st.multiselect("اختر العملات:", all_symbols, key="live_selected_symbols")

    interval = st.selectbox("الإطار الزمني:", ALL_GLOBAL_INTERVALS, index=ALL_GLOBAL_INTERVALS.index("1h"))
    period = st.selectbox("الفترة:", ALL_PERIODS, index=ALL_PERIODS.index("3mo"))
    
    if st.button("🚀 بدء المسح", use_container_width=True) and symbols:
        valid = []
        scanned = []
        for sym in symbols:
            df, res = _cached_live(fix_symbol(sym), interval, period, live_data_source)
            if df is not None and not df.empty:
                scanned.append({"symbol": sym, "result": res or {}})
            if res and res.get("signal") in ("STRONG BUY", "STRONG SELL"):
                valid.append({"symbol": sym, "result": res})
        st.session_state["live_valid"] = valid
        st.session_state["live_scanned"] = scanned
        st.session_state["live_interval"] = interval
        st.session_state["live_period"] = period
        st.session_state["live_source"] = live_data_source

    if "live_scanned" in st.session_state:
        valid = st.session_state.get("live_valid", [])
        scanned = st.session_state.get("live_scanned", [])
        l_int = st.session_state.get("live_interval", interval)
        l_per = st.session_state.get("live_period", period)
        l_src = st.session_state.get("live_source", live_data_source)

        if valid:
            st.success(f"تم العثور على {len(valid)} إشارة")
            
            si = st.session_state.get("live_signal_index", 0)
            if si >= len(valid) or si < 0:
                si = 0
                st.session_state["live_signal_index"] = si
                
            n1, n2, n3 = st.columns([1, 2, 1])
            with n1:
                if st.button("⬅️ السابق", use_container_width=True, key="live_prev_top"): st.session_state["live_signal_index"] = max(0, si - 1); st.rerun()
            with n2:
                st.markdown(f"<div style='text-align:center;padding-top:8px;font-weight:bold;'>إشارة {si+1} من {len(valid)}</div>", unsafe_allow_html=True)
            with n3:
                if st.button("التالي ➡️", use_container_width=True, key="live_next_top"): st.session_state["live_signal_index"] = min(len(valid)-1, si + 1); st.rerun()

            ar, sym = valid[si]["result"], valid[si]["symbol"]
            st.write(f"**{sym}** - {ar['signal']}")
            df_chart = _prepare_chart_data(fix_symbol(sym), l_int, None, None, l_per, l_src)
            render_current_price_box(sym, df_chart)
            if df_chart is not None: render_chart_fast(sym, ar, df_chart, "adaptive")
            
            st.markdown("<br>", unsafe_allow_html=True)
            n4, n5, n6 = st.columns([1, 2, 1])
            with n4:
                if st.button("⬅️ السابق", key="live_prev_bottom", use_container_width=True): st.session_state["live_signal_index"] = max(0, si - 1); st.rerun()
            with n6:
                if st.button("التالي ➡️", key="live_next_bottom", use_container_width=True): st.session_state["live_signal_index"] = min(len(valid)-1, si + 1); st.rerun()
        elif scanned:
            st.info("ℹ️ لا توجد إشارة H&S مكتملة حالياً، لكن يمكنك متابعة السعر الحالي والشارت لأي عملة تم فحصها:")
            scan_syms = [x["symbol"] for x in scanned]
            sel_scan_sym = st.selectbox("اختر العملة لعرض السعر والشارت:", scan_syms, key="live_nosig_sym")
            sel_item = next(x for x in scanned if x["symbol"] == sel_scan_sym)
            df_chart = _prepare_chart_data(fix_symbol(sel_scan_sym), l_int, None, None, l_per, l_src)
            render_current_price_box(sel_scan_sym, df_chart)
            if df_chart is not None: render_chart_fast(sel_scan_sym, sel_item["result"], df_chart, "adaptive")
        else:
            st.warning("⚠️ تعذر جلب البيانات للعملات المحددة. جرّب تغيير مصدر البيانات أو الإطار الزمني.")
