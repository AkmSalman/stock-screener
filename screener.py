# ───────────────────────── SETTINGS ─────────────────────────
# Every threshold comes from the deck. Change a number, save the file, and the next run uses it.
# Position size is worked out on the web page itself from the capital you type there,
# so your capital is never stored in this (public) repository.

UNIVERSE = "all_nse"          # "all_nse" = every NSE main-board stock (2,000+, a longer run)  or  "nifty500"
MIN_AVG_TURNOVER_CR = 1.0     # a stock trading less than this many ₹ crore a day is marked "thinly traded"; 0 = no mark

STOP_LOSS_PCT      = 8.0      # default stop distance shown on the page (deck: 7–8%, never above 10%)
RISK_PER_TRADE_PCT = 1.0      # default risk per trade shown on the page (deck: 1–2% of capital)
CAPITAL            = 500000   # placeholder only; the page uses the figure you enter there

# Step 1 · 52-week highs
NEW_HIGH_WITHIN_DAYS = 5      # the stock made a 52-week high within the last N trading days

# Step 2 · flat-base breakout
BASE_MIN_WEEKS       = 5      # the sideways range lasted at least this many weeks
BASE_MAX_DEPTH_PCT   = 15     # top to bottom of the range is no deeper than this %
BREAKOUT_WITHIN_DAYS = 5      # the breakout happened within the last N trading days
BREAKOUT_VOLUME_X    = 1.5    # breakout-day volume is at least this many times the 50-day average
MAX_ABOVE_RANGE_PCT  = 5      # more than this % above the range top = "extended, don't chase"

# Minervini trend template
MIN_RS_RATING        = 70     # relative-strength rating (1–99) against all stocks screened

# Step 3 · strong industry
IND_MIN_PCT_ABOVE_200DMA = 50 # at least this % of the industry's stocks are above their 200-day MA
IND_MIN_PCT_AT_HIGHS     = 10 # at least this % of them made a 52-week high in the last month

# Step 4 · fundamentals
GROWTH_YEARS       = 3        # sales, profit and EPS rose in each of the last N yearly comparisons
MAX_DEBT_TO_EQUITY = 0.5
MIN_ROE_PCT        = 15
MIN_ROCE_PCT       = 15

# ══════════════════════════════════════════════════════════════════════
#  ENGINE — nothing below needs changing. Run this cell once.
# ══════════════════════════════════════════════════════════════════════
import io, os, math, time, logging, warnings, datetime as dt
import numpy as np
import pandas as pd
import requests

warnings.simplefilter("ignore", FutureWarning)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

try:
    import google.colab  # noqa: F401
    IN_COLAB = True
except Exception:
    IN_COLAB = False

MIN_SESSIONS   = 260     # about one year of trading days is needed for the 52-week and 200-day rules
NEAR_TOP_PCT   = 3       # "at the range top" = within this % of it (used to date the start of a base)
IND_MIN_AT_HIGHS = 3     # a strong industry needs at least this many stocks at 52-week highs
TICK, CROSS, UNKNOWN = "✓", "✗", "?"


# ───────────────────────── 1. Which stocks to screen ─────────────────────────
_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"),
    "Accept": "text/csv,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}
_NSE_FILES = {
    "nifty500": ("ind_nifty500list.csv",
                 ["https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
                  "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"]),
    "all_nse":  ("EQUITY_L.csv",
                 ["https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"]),
    # optional: used only to learn the industry of more stocks; the run carries on without them
    "totalmarket": ("ind_niftytotalmarket_list.csv",
                    ["https://nsearchives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv",
                     "https://www.niftyindices.com/IndexConstituent/ind_niftytotalmarket_list.csv"]),
    "microcap250": ("ind_niftymicrocap250_list.csv",
                    ["https://nsearchives.nseindia.com/content/indices/ind_niftymicrocap250_list.csv",
                     "https://www.niftyindices.com/IndexConstituent/ind_niftymicrocap250_list.csv"]),
}
LIST_DIR = "."           # where a copy of NSE's list is kept for the days NSE cannot be reached


def _get_nse_csv(key, optional=False):
    """NSE's official list: try a live download, then a saved copy, then ask for the file.
    An optional list that cannot be found returns None instead."""
    fname, urls = _NSE_FILES[key]
    url, path = urls[0], os.path.join(LIST_DIR, fname)
    for u in urls:
        try:
            r = requests.get(u, headers=_HEADERS, timeout=20)
            head = r.text[:400].lower()
            if r.ok and "symbol" in head and "<html" not in head:
                os.makedirs(LIST_DIR, exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(r.text)
                return pd.read_csv(io.StringIO(r.text))
        except Exception:
            pass
    if os.path.exists(path):
        print(f"  NSE download failed, using the saved copy of {fname}")
        return pd.read_csv(path)
    if optional:
        return None
    msg = (f"Could not download {fname} from NSE (NSE sometimes blocks cloud servers).\n"
           f"  Open this link in your own browser to download the file:\n  {url}\n")
    if IN_COLAB:
        from google.colab import files
        print(msg + "  Then pick that file with the button below.")
        up = files.upload()
        if up:
            return pd.read_csv(io.BytesIO(next(iter(up.values()))))
    raise RuntimeError(msg + f"  Then save it as {path} and run again.")


def _col(df, *keys):
    for c in df.columns:
        if any(k in c for k in keys):
            return c
    raise KeyError(f"NSE file has no column like {keys}; columns are {list(df.columns)}")


def _tidy(df):
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    return df


def _index_list(key, optional=False):
    """Symbol, Company and Industry from one of NSE's index lists (None if an optional list is unavailable)."""
    raw = _get_nse_csv(key, optional=optional)
    if raw is None:
        return None
    d = _tidy(raw)
    return pd.DataFrame({"Symbol": d[_col(d, "symbol")].astype(str).str.strip(),
                         "Company": d[_col(d, "company")].astype(str).str.strip(),
                         "Industry": d[_col(d, "industry")].astype(str).str.strip()})


def load_universe():
    """Table of Symbol, Company, Industry for the chosen UNIVERSE."""
    if UNIVERSE not in ("nifty500", "all_nse"):
        raise ValueError('UNIVERSE must be "nifty500" or "all_nse"')
    n5 = None
    try:
        n5 = _index_list("nifty500")
    except Exception:
        if UNIVERSE == "nifty500":
            raise
    if UNIVERSE == "nifty500":
        uni = n5
    else:
        eq = _tidy(_get_nse_csv("all_nse"))
        eq = eq[eq[_col(eq, "series")].astype(str).str.strip().isin(["EQ", "BE"])]
        uni = pd.DataFrame({"Symbol": eq[_col(eq, "symbol")].astype(str).str.strip(),
                            "Company": eq[_col(eq, "name")].astype(str).str.strip()})
        # NSE names an industry only in its index lists, so collect it from every list that can be had
        ind = {}
        for key in ("microcap250", "totalmarket"):
            try:
                extra = _index_list(key, optional=True)
            except Exception:
                extra = None
            if extra is not None:
                ind.update(zip(extra["Symbol"], extra["Industry"]))
        if n5 is not None:
            ind.update(zip(n5["Symbol"], n5["Industry"]))
        uni["Industry"] = [ind.get(sym) or "Unknown" for sym in uni["Symbol"]]
        uni.loc[uni["Industry"].isin(["nan", "None", ""]), "Industry"] = "Unknown"
        print(f"     industry known for {int((uni['Industry'] != 'Unknown').sum())} of {len(uni)} stocks")
    return uni.drop_duplicates("Symbol").reset_index(drop=True)


# ───────────────────────── 2. Price history ─────────────────────────
def _clean_prices(df):
    df = df[["Open", "High", "Low", "Close", "Volume"]].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=["High", "Low", "Close"])
    df = df[df["Volume"].fillna(0) > 0]                 # drop non-trading rows
    df = df[(df["Low"] > 0) & (df["Close"] > 0) & (df["High"] >= df["Low"])]
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    df = df.set_axis(idx.normalize())
    return df[~df.index.duplicated(keep="last")].sort_index()


FETCH_BUDGET_MIN = 25    # stop asking Yahoo for prices after this many minutes and work with what arrived
PRICE_HISTORY = "5y"     # how far back prices are downloaded ("2y" is the least the screen needs); the
                         # "passing since" dates can look back about one year less than this


def fetch_prices(symbols, batch=50):
    """Daily prices from Yahoo Finance, adjusted for splits and bonuses (NSE symbol + '.NS')."""
    import yfinance as yf
    out = {}

    def _pull(group):
        tickers = [s + ".NS" for s in group]
        data = None
        for attempt in range(3):
            try:
                # auto_adjust=False keeps prices adjusted for splits and bonuses only (not dividends),
                # which is what NSE's 52-week-high list and most charting sites show
                data = yf.download(tickers, period=PRICE_HISTORY, interval="1d", auto_adjust=False,
                                   group_by="ticker", threads=True, progress=False)
                if data is not None and len(data):
                    break
            except Exception:
                data = None
            time.sleep(5 * (attempt + 1))
        if data is None or not len(data) or not isinstance(data.columns, pd.MultiIndex):
            return
        have = set(data.columns.get_level_values(0))
        for s, t in zip(group, tickers):
            if t in have:
                try:
                    df = _clean_prices(data[t])
                except Exception:
                    continue
                if len(df):
                    out[s] = df

    started, total = time.time(), len(symbols)
    for k in range(0, total, batch):
        if time.time() - started > FETCH_BUDGET_MIN * 60:
            print(f"  prices: stopped after {FETCH_BUDGET_MIN} minutes with {len(out)} of {total} received")
            break
        before = len(out)
        _pull(symbols[k:k + batch])
        asked = min(k + batch, total)
        print(f"  prices: {asked}/{total} requested, {len(out)} received")
        if asked >= 300 and len(out) < 0.2 * asked:
            raise RuntimeError(f"Yahoo Finance returned prices for only {len(out)} of the first {asked} stocks. "
                               "This is usually a temporary rate limit: the next run will try again.")
        # most of a batch missing is the sign of a rate limit: give Yahoo a rest before asking for more
        time.sleep(20 if len(out) - before < 0.5 * len(symbols[k:k + batch]) else 1.5)
    for pause in (20, 45):                              # second chances for whatever is still missing
        missing = [sym for sym in symbols if sym not in out]
        if not missing or len(missing) == total or time.time() - started > FETCH_BUDGET_MIN * 60:
            break
        time.sleep(pause)
        before = len(out)
        for k in range(0, len(missing), 25):
            _pull(missing[k:k + 25])
            time.sleep(2)
        print(f"  prices: retried {len(missing)} missing, {len(out) - before} more received")
        if len(out) == before:
            break
    if not out:
        raise RuntimeError("Yahoo Finance returned no price data. This is usually a temporary rate "
                           "limit: wait 15-30 minutes and run again.")
    return out


# ───────────────────────── 3. Chart rules ─────────────────────────
def _base_ending_at(h, l, end):
    """Flat base in the sessions up to and including index `end`.

    Definition: take the longest recent stretch in which the whole high-low range stays within
    BASE_MAX_DEPTH_PCT. The base starts on the first day price came within NEAR_TOP_PCT of the
    top of that range, and must have lasted BASE_MIN_WEEKS since then. A steady climber fails
    (it only reached its top recently); a stock stuck under a ceiling for weeks passes.
    Returns (sessions, range_top, range_bottom) or None.
    """
    need = BASE_MIN_WEEKS * 5
    max_len = min(end + 1, 252)
    if max_len < need:
        return None
    hh = np.maximum.accumulate(h[end::-1][:max_len])
    ll = np.minimum.accumulate(l[end::-1][:max_len])
    ok = (1 - ll / hh) <= BASE_MAX_DEPTH_PCT / 100
    n_ok = max_len if ok.all() else int(np.argmin(ok))
    if n_ok < need:
        return None
    seg_h = h[end - n_ok + 1:end + 1]
    seg_l = l[end - n_ok + 1:end + 1]
    top = float(seg_h.max())
    first = int(np.argmax(seg_h >= top * (1 - NEAR_TOP_PCT / 100)))
    length = n_ok - first
    if length < need:
        return None
    return length, top, float(seg_l[first:].min())


def _find_breakout(h, l, c, v):
    """First close above a flat base's range top within the last BREAKOUT_WITHIN_DAYS sessions."""
    n, first_price_only = len(c), None
    for i in range(max(60, n - BREAKOUT_WITHIN_DAYS), n):
        base = _base_ending_at(h, l, i - 1)
        if base is None or c[i] <= base[1]:
            continue
        avg = v[i - 50:i].mean()
        volx = float(v[i] / avg) if avg > 0 else float("nan")
        hit = {"i": i, "sessions": base[0], "top": base[1], "bottom": base[2],
               "volx": volx, "vol_ok": bool(volx >= BREAKOUT_VOLUME_X)}
        if hit["vol_ok"]:
            return hit
        first_price_only = first_price_only or hit
    return first_price_only


def analyse(sym, df, asof):
    """Every chart measurement for one stock."""
    rec = {"Symbol": sym}
    n = len(df)
    if n < MIN_SESSIONS:
        rec["Data note"] = f"only {n} trading days of history (needs {MIN_SESSIONS})"
        return rec
    h, l = df["High"].to_numpy(float), df["Low"].to_numpy(float)
    c, v = df["Close"].to_numpy(float), df["Volume"].to_numpy(float)
    close, last = float(c[-1]), df.index[-1]

    notes = []
    if (asof - last).days > 5:
        notes.append(f"no trading since {last:%d %b %Y}")
    if (c[1:] / c[:-1])[-252:].min() < 0.60:
        notes.append("fell over 40% in one day in the past year: possible unadjusted split, bonus or demerger")

    sma50, sma150, sma200 = c[-50:].mean(), c[-150:].mean(), c[-200:].mean()
    sma200_1m = c[-222:-22].mean()
    hi52, lo52 = float(h[-252:].max()), float(l[-252:].min())
    days_since_high = int(np.argmax(h[-252:][::-1]))          # 0 = made the high in the latest session

    wk = pd.Series(c, index=df.index).resample("W-FRI").last().dropna()
    wma = wk.rolling(30).mean().dropna()
    wma_now = float(wma.iloc[-1]) if len(wma) else float("nan")
    wma_slope = float(wma.iloc[-1] / wma.iloc[-5] - 1) * 100 if len(wma) >= 5 else float("nan")

    rec.update({
        "Date": last.date(), "Close": close,
        "SMA50": sma50, "SMA150": sma150, "SMA200": sma200,
        "30wk MA": wma_now, "30wk MA 4wk change %": wma_slope,
        "52w high": hi52, "52w low": lo52,
        "% below 52w high": (1 - close / hi52) * 100,
        "% above 52w low": (close / lo52 - 1) * 100,
        "Days since 52w high": days_since_high,
        "T1": bool(close > sma150 and close > sma200),
        "T2": bool(sma150 > sma200),
        "T3": bool(sma200 > sma200_1m),
        "T4": bool(sma50 > sma150 and sma50 > sma200),
        "T5": bool(close > sma50),
        "T6": bool(close >= lo52 * 1.30),
        "T7": bool(close >= hi52 * 0.75),
        "_rs_raw": 0.4 * (c[-1] / c[-64] - 1) + 0.2 * ((c[-1] / c[-127] - 1) + (c[-1] / c[-190] - 1)
                                                      + (c[-1] / c[-253] - 1)),
        "_above200": bool(close > sma200),
        "Avg turnover ₹cr": float((c[-50:] * v[-50:]).mean() / 1e7),
        "Data note": "; ".join(notes),
    })
    if wma_slope > 0.5 and close > wma_now:
        rec["Stage"] = "2 Advancing"
    elif wma_slope < -0.5 and close < wma_now:
        rec["Stage"] = "4 Declining"
    else:
        rec["Stage"] = "1 or 3 Sideways"
    rec["_stage2"] = bool(close > wma_now and wma_slope > 0)

    bo = _find_breakout(h, l, c, v)
    if bo:
        rec.update({
            "Breakout date": df.index[bo["i"]].date(),
            "Range top": bo["top"], "Range bottom": bo["bottom"],
            "Base weeks": round(bo["sessions"] / 5, 1),
            "Base depth %": (1 - bo["bottom"] / bo["top"]) * 100,
            "Breakout volume ×": bo["volx"], "_bo_vol_ok": bo["vol_ok"],
            "% above range top": (close / bo["top"] - 1) * 100,
            "_bo_ago": n - 1 - bo["i"], "_bo_sessions": bo["sessions"],
        })
    cur = _base_ending_at(h, l, n - 1)
    broke_out = bool(bo and close > bo["top"])       # already above its range top: not "still in a base"
    if cur and close <= cur[1] and not broke_out:
        rec.update({"_in_base": True, "_w_sessions": cur[0], "_w_bottom": cur[2], "Watch: range top": cur[1],
                    "Watch: base weeks": round(cur[0] / 5, 1),
                    "Watch: base depth %": (1 - cur[2] / cur[1]) * 100,
                    "Watch: % below range top": (1 - close / cur[1]) * 100})
    return rec


def screen_charts(prices, uni):
    """Run every chart rule on every stock. Returns (all_stocks, industries, data_date)."""
    asof = max(df.index[-1] for df in prices.values())
    def _safe(sym, df):
        try:
            return analyse(sym, df, asof)
        except Exception as e:
            return {"Symbol": sym, "Data note": f"price data could not be analysed ({type(e).__name__})"}

    A = pd.DataFrame([_safe(sym, df) for sym, df in prices.items()])
    A = uni.merge(A, on="Symbol", how="inner")
    if "Close" not in A or A["Close"].notna().sum() == 0:
        raise RuntimeError("No stock has a full year of price history in the downloaded data. "
                           "Yahoo Finance may be rate-limiting: wait 15-30 minutes and run again.")
    for col in ["_bo_vol_ok", "_in_base", "Breakout date", "Range top", "Range bottom", "Base weeks",
                "Base depth %", "Breakout volume ×", "% above range top", "Watch: range top",
                "Watch: base weeks", "Watch: base depth %", "Watch: % below range top",
                "_bo_ago", "_bo_sessions", "_w_sessions", "_w_bottom"]:
        if col not in A:
            A[col] = np.nan
    A["Data note"] = A["Data note"].fillna("")
    ok = A["Close"].notna()

    rk = A.loc[ok, "_rs_raw"].rank()
    A.loc[ok, "RS rating"] = ((rk - 1) / max(len(rk) - 1, 1) * 98 + 1).round()
    A["T8"] = A["RS rating"] >= MIN_RS_RATING
    tcols = [f"T{i}" for i in range(1, 9)]
    A["Trend score"] = (A[tcols] == True).sum(axis=1).where(ok)            # noqa: E712
    A["_trend"] = A["Trend score"] == 8
    A["_at_high"] = A["Days since 52w high"] < NEW_HIGH_WITHIN_DAYS
    A["_stage2"] = A["_stage2"] == True                                   # noqa: E712
    A["_clean"] = ok & (A["Data note"] == "")
    A["_breakout"] = (A["_bo_vol_ok"] == True) & (A["% above range top"] > 0)   # noqa: E712
    A["_chart_pass"] = A["_clean"] & A["_at_high"] & A["_trend"] & A["_stage2"] & A["_breakout"]

    # Step 3: industry strength, measured on the stocks whose industry NSE gives us
    known = ok & A["Industry"].notna() & (A["Industry"] != "Unknown")
    G = A[known].assign(_h=A["Days since 52w high"] <= 21, _a=A["_above200"] == True)   # noqa: E712
    ind = G.groupby("Industry").agg(**{
        "Stocks": ("Symbol", "size"),
        "% above 200-day MA": ("_a", lambda s: s.mean() * 100),
        "At 52w highs (1 month)": ("_h", "sum"),
        "% at 52w highs": ("_h", lambda s: s.mean() * 100),
        "Average RS": ("RS rating", "mean"),
    }).reset_index()
    ind["Strong"] = ((ind["% above 200-day MA"] >= IND_MIN_PCT_ABOVE_200DMA)
                     & (ind["% at 52w highs"] >= IND_MIN_PCT_AT_HIGHS)
                     & (ind["At 52w highs (1 month)"] >= IND_MIN_AT_HIGHS))
    ind = ind.sort_values(["Strong", "% at 52w highs", "Average RS"], ascending=False).reset_index(drop=True)
    A["_ind_strong"] = A["Industry"].map(dict(zip(ind["Industry"], ind["Strong"])))   # NaN = not known

    def why_not(r):
        if pd.isna(r["Close"]) or r["Data note"]:
            return r["Data note"]
        out = []
        if not r["_at_high"]:
            out.append(f"not at a 52-week high ({r['% below 52w high']:.0f}% below)")
        if not r["_trend"]:
            fails = ",".join(str(i) for i in range(1, 9) if r[f"T{i}"] != True)   # noqa: E712
            out.append(f"trend template {int(r['Trend score'])}/8 (fails rule {fails})")
        if not r["_stage2"]:
            out.append("not in Stage 2 (30-week MA not rising, or price below it)")
        if pd.notna(r["Range top"]):
            if r["_bo_vol_ok"] != True:                                    # noqa: E712
                out.append(f"breakout without volume ({r['Breakout volume ×']:.1f}× average)")
            elif not r["% above range top"] > 0:
                out.append("broke out but has fallen back into the range")
        elif r["_in_base"] == True:                                        # noqa: E712
            out.append(f"still inside its flat base ({r['Watch: % below range top']:.1f}% below the range top)")
        else:
            out.append(f"no flat-base breakout in the last {BREAKOUT_WITHIN_DAYS} sessions")
        return "; ".join(out)

    A["Why not on the shortlist"] = A.apply(why_not, axis=1)
    return A, ind, asof


# ───────────────────────── 3b. Since when has it been passing? ─────────────────────────
def rs_history(prices):
    """RS rating (1-99) of every stock on every past session, ranked against the stocks trading that day.
    Same formula as the rating used for today."""
    raw = {}
    for sym, df in prices.items():
        c = df["Close"]
        if len(c) >= 253:
            raw[sym] = (0.4 * (c / c.shift(63) - 1)
                        + 0.2 * ((c / c.shift(126) - 1) + (c / c.shift(189) - 1) + (c / c.shift(252) - 1)))
    M = pd.DataFrame(raw).sort_index()
    n = M.notna().sum(axis=1)
    return (M.rank(axis=1).sub(1).div((n - 1).clip(lower=1), axis=0) * 98 + 1).round()


def _daily_checks(df):
    """For every past session: do trend-template rules 1 to 7 hold, and is the stock in Stage 2?
    The definitions are the ones analyse() applies to the latest session.
    Returns (rules_1_to_7, rules_known, stage2, stage2_known), one value per session."""
    c, h, l = df["Close"], df["High"], df["Low"]
    s50, s150, s200 = c.rolling(50).mean(), c.rolling(150).mean(), c.rolling(200).mean()
    hi, lo = h.rolling(252).max(), l.rolling(252).min()
    t17 = ((c > s150) & (c > s200) & (s150 > s200) & (s200 > s200.shift(22)) & (s50 > s150) & (s50 > s200)
           & (c > s50) & (c >= lo * 1.30) & (c >= hi * 0.75))
    t17_known = s200.shift(22).notna() & hi.notna()
    # 30-week average as it stood on each day: the 29 finished weeks before it plus that day's close
    wk = c.resample("W-FRI").last().dropna()
    week = c.index + pd.to_timedelta((4 - c.index.dayofweek) % 7, unit="D")
    wma = pd.Series((wk.rolling(29).sum().shift(1).reindex(week).to_numpy() + c.to_numpy()) / 30, index=c.index)
    wma_4wk_ago = pd.Series(wk.rolling(30).mean().shift(4).reindex(week).to_numpy(), index=c.index)
    stage2 = (c > wma) & (wma > wma_4wk_ago)
    return t17, t17_known, stage2, wma.notna() & wma_4wk_ago.notna()


def _run_start(flags, known):
    """First day of the unbroken run of passes that ends on the latest session.
    open_ended=True means the run reaches back to the first day the rule could be worked out."""
    f, k = flags.to_numpy(bool), known.to_numpy(bool)
    i = len(f) - 1
    while i > 0 and f[i - 1] and k[i - 1]:
        i -= 1
    return flags.index[i].strftime("%Y-%m-%d"), bool(i == 0 or not k[i - 1])


def passing_since(df, rs):
    """Since when has this stock passed all eight trend-template rules, and since when has it been in Stage 2?
    Call it only for a stock that passes both on the latest session. rs = its row of rs_history()."""
    t17, t17_known, stage2, stage2_known = _daily_checks(df)
    out = {}
    if rs is not None:
        rs = rs.reindex(df.index)
        trend, known = (t17 & (rs >= MIN_RS_RATING)).copy(), (t17_known & rs.notna()).copy()
        trend.iloc[-1] = known.iloc[-1] = True              # the latest session is already established
        out["_trend_since"], out["_trend_since_open"] = _run_start(trend, known)
    stage2, stage2_known = stage2.copy(), stage2_known.copy()
    stage2.iloc[-1] = stage2_known.iloc[-1] = True
    out["_stage2_since"], out["_stage2_since_open"] = _run_start(stage2, stage2_known)
    return out


def add_since(frame, prices):
    """Add the 'passing since' dates to a table of stocks. Never stops the run: a stock it cannot date is left blank."""
    cols = ["_trend_since", "_trend_since_open", "_stage2_since", "_stage2_since_open"]
    frame = frame.copy()
    for col in cols:
        frame[col] = None
    if not len(frame):
        return frame
    try:
        hist = rs_history(prices)
    except Exception:
        hist = None
    for idx, sym in frame["Symbol"].items():
        try:
            res = passing_since(prices[sym], hist[sym] if hist is not None and sym in hist else None)
        except Exception:
            res = {}
        for col in cols:
            frame.at[idx, col] = res.get(col)
    return frame


# ───────────────────────── 4. Fundamentals (shortlist only) ─────────────────────────
def fetch_fundamentals(symbol):
    """Raw statements from Yahoo Finance. Anything Yahoo doesn't have comes back empty."""
    import yfinance as yf
    tk, raw = yf.Ticker(symbol + ".NS"), {}
    for key, attr in [("inc", "income_stmt"), ("qinc", "quarterly_income_stmt"),
                      ("bs", "balance_sheet"), ("info", "info")]:
        try:
            raw[key] = getattr(tk, attr)
        except Exception:
            raw[key] = None
        time.sleep(0.4)
    return raw


def _stmt_row(df, *names):
    """One line of a statement, newest period first, whatever the exact label spelling."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.Series(dtype=float)
    labels = {str(i).replace(" ", "").lower(): i for i in df.index}
    for nm in names:
        if nm.lower() in labels:
            row = df.loc[labels[nm.lower()]]
            if isinstance(row, pd.DataFrame):
                row = row.iloc[0]
            row = pd.to_numeric(row, errors="coerce")
            try:
                return row.sort_index(ascending=False)
            except Exception:
                return row
    return pd.Series(dtype=float)


def _rose_each_year(s, years):
    """True if the figure rose in each of the last `years` comparisons that Yahoo has; None if no data."""
    vals = s.to_numpy(float)
    pairs = [(vals[j], vals[j + 1]) for j in range(min(years, len(vals) - 1))
             if not (np.isnan(vals[j]) or np.isnan(vals[j + 1]))]
    if not pairs:
        return None, float("nan")
    a, b = pairs[0]
    latest = (a / b - 1) * 100 if b > 0 else float("nan")
    return all(x > y for x, y in pairs), latest


def _quarter_yoy(s):
    """Latest quarter against the same quarter a year earlier, in %; nan if not available."""
    s = s.dropna()
    if len(s) < 2:
        return float("nan")
    d0 = pd.Timestamp(s.index[0])
    for d, val in s.iloc[1:].items():
        if abs((d0 - pd.Timestamp(d)).days - 365) <= 25 and val > 0:
            return float(s.iloc[0] / val - 1) * 100
    return float("nan")


def check_fundamentals(raw, industry=""):
    """Apply the six Step 3/4 business checks. Each is True, False or None (no data)."""
    inc, qinc, bs = raw.get("inc"), raw.get("qinc"), raw.get("bs")
    info = raw.get("info") if isinstance(raw.get("info"), dict) else {}
    sector = f"{industry} {info.get('sector', '')} {info.get('industry', '')}".lower()
    lender = any(k in sector for k in ("financial", "bank", "insurance", "nbfc"))
    out, checks = {}, {}

    def num(x):
        try:
            x = float(x)
            return x if np.isfinite(x) else float("nan")
        except Exception:
            return float("nan")

    for label, names, info_key in [
            ("Sales", ("TotalRevenue", "OperatingRevenue"), "revenueGrowth"),
            ("Profit", ("NetIncome", "NetIncomeCommonStockholders"), "earningsQuarterlyGrowth"),
            ("EPS", ("DilutedEPS", "BasicEPS"), "earningsGrowth")]:
        rose, latest = _rose_each_year(_stmt_row(inc, *names), GROWTH_YEARS)
        q = _quarter_yoy(_stmt_row(qinc, *names))
        if np.isnan(q):
            q = num(info.get(info_key)) * 100
        out[f"{label} growth % (year)"] = latest
        out[f"{label} growth % (qtr YoY)"] = q
        checks[label] = None if rose is None else bool(rose and not q < 0)

    debt = _stmt_row(bs, "TotalDebt")
    equity = _stmt_row(bs, "StockholdersEquity", "CommonStockEquity", "TotalEquityGrossMinorityInterest")
    assets, cur_liab = _stmt_row(bs, "TotalAssets"), _stmt_row(bs, "CurrentLiabilities")
    ni, ebit = _stmt_row(inc, "NetIncome"), _stmt_row(inc, "EBIT", "OperatingIncome")

    def first(s):
        s = s.dropna()
        return float(s.iloc[0]) if len(s) else float("nan")

    eq0 = first(equity)
    de = first(debt) / eq0 if eq0 > 0 else float("nan")
    if np.isnan(de):
        de = num(info.get("debtToEquity")) / 100          # Yahoo quotes this one in percent
    eqs = equity.dropna()
    avg_eq = float(eqs.iloc[:2].mean()) if len(eqs) else float("nan")
    roe = first(ni) / avg_eq * 100 if avg_eq > 0 else float("nan")
    if np.isnan(roe):
        roe = num(info.get("returnOnEquity")) * 100
    cap = first(assets) - first(cur_liab)
    roce = first(ebit) / cap * 100 if cap > 0 else float("nan")

    out["Debt/Equity"], out["ROE %"], out["ROCE %"] = de, roe, roce
    checks["ROE"] = None if np.isnan(roe) else bool(roe >= MIN_ROE_PCT)
    if lender:      # borrowing is a lender's raw material, so D/E and ROCE are not meaningful
        out["Debt/Equity"] = out["ROCE %"] = float("nan")
    else:
        checks["Debt"] = None if np.isnan(de) else bool(de <= MAX_DEBT_TO_EQUITY)
        checks["ROCE"] = None if np.isnan(roce) else bool(roce >= MIN_ROCE_PCT)

    known = {k: v for k, v in checks.items() if v is not None}
    fails = [k for k, v in known.items() if not v]
    missing = [k for k, v in checks.items() if v is None]
    out["Fundamentals"] = (f"{len(known) - len(fails)}/{len(known)} pass"
                           + (f", fails {', '.join(fails)}" if fails else "")
                           + (f", no data for {', '.join(missing)}" if missing else "")
                           + (" (lender: debt and ROCE skipped)" if lender else ""))
    out["_fund_pass"] = (len(known) >= 3 and not fails)
    out["_fund_known"] = len(known)
    label = info.get("industry") or info.get("sector")
    out["_yahoo_industry"] = str(label).strip() if isinstance(label, str) and label.strip() else None
    return out


# ───────────────────────── 5. Entry, stop and position size ─────────────────────────
def position_plan(close):
    stop = round(close * (1 - STOP_LOSS_PCT / 100), 2)
    per_share = close - stop
    qty = int(min(CAPITAL * RISK_PER_TRADE_PCT / 100 // per_share, CAPITAL // close)) if per_share > 0 else 0
    return {"Stop ₹": stop, "Shares": qty, "Position ₹": round(qty * close),
            "% of capital": round(qty * close / CAPITAL * 100, 1), "Risk if stopped ₹": round(qty * per_share)}


# ───────────────────────── 6. Put it together ─────────────────────────
def _marks(df, cols):
    df = df.copy()
    for c in cols:
        df[c] = [TICK if x is True or x == True else (CROSS if x is False or x == False else UNKNOWN)   # noqa: E712
                 for x in df[c]]
    return df


def _show(title, df, empty="none today"):
    print("\n" + "═" * 78 + f"\n{title}\n" + "═" * 78)
    if df is None or df.empty:
        print(f"  ({empty})")
        return
    df = df.reset_index(drop=True)
    df.index += 1
    try:
        from IPython.display import display
        display(df.round(2))
    except Exception:
        print(df.round(2).to_string())


UNIVERSE_LABEL = {"nifty500": "Nifty 500", "all_nse": "NSE main-board"}


def _rules_table(asof):
    rows = [
        ("Data as of", f"{asof:%d %b %Y}"),
        ("Universe", UNIVERSE_LABEL.get(UNIVERSE, UNIVERSE)),
        ("Step 1 · 52-week high", f"made a 52-week high within the last {NEW_HIGH_WITHIN_DAYS} trading days"),
        ("Step 2 · flat base", f"at least {BASE_MIN_WEEKS} weeks since price first came within {NEAR_TOP_PCT}% of the "
                              f"range top, whole range no deeper than {BASE_MAX_DEPTH_PCT}%"),
        ("Step 2 · breakout", f"close above the range top within the last {BREAKOUT_WITHIN_DAYS} trading days on "
                              f"volume ≥ {BREAKOUT_VOLUME_X}× the 50-day average, and still above it"),
        ("Weinstein Stage 2", "close above the 30-week MA, and the 30-week MA higher than 4 weeks ago"),
        ("Minervini T1", "price above the 150-day and 200-day MAs"),
        ("Minervini T2", "150-day MA above the 200-day MA"),
        ("Minervini T3", "200-day MA higher than one month (22 sessions) ago"),
        ("Minervini T4", "50-day MA above the 150-day and 200-day MAs"),
        ("Minervini T5", "price above the 50-day MA"),
        ("Minervini T6", "price at least 30% above its 52-week low"),
        ("Minervini T7", "price within 25% of its 52-week high"),
        ("Minervini T8", f"RS rating ≥ {MIN_RS_RATING}. RS = percentile rank, among the stocks screened, of "
                         "0.4×3-month + 0.2×6-month + 0.2×9-month + 0.2×12-month return"),
        ("Passing since", "the first day of the current unbroken run in which the stock passed all eight trend-template "
                          "rules (and, separately, was in Stage 2). It is how old the uptrend is, not a buy date: in the "
                          "deck the buy point is the flat-base breakout. 'Since before' means the run is older than the "
                          "price history the screen downloads"),
        ("Step 3 · strong industry", f"≥ {IND_MIN_PCT_ABOVE_200DMA}% of its stocks above the 200-day MA, ≥ "
                                     f"{IND_MIN_PCT_AT_HIGHS}% (and at least {IND_MIN_AT_HIGHS}) at a 52-week high in the last month. "
                                     "NSE names an industry only for stocks in its index lists; for any other stock "
                                     "this step is marked not checked"),
        ("Step 4 · growth", f"sales, net profit and EPS each rose in every one of the last {GROWTH_YEARS} yearly "
                            "comparisons Yahoo has, and the latest quarter is not below the same quarter last year"),
        ("Step 4 · quality", f"debt/equity ≤ {MAX_DEBT_TO_EQUITY}, ROE ≥ {MIN_ROE_PCT}%, ROCE ≥ {MIN_ROCE_PCT}% "
                             "(debt and ROCE skipped for banks, NBFCs and insurers)"),
        ("Step 5 · stop and size", f"stop {STOP_LOSS_PCT}% below the latest close; shares sized so a stop-out costs "
                                   f"{RISK_PER_TRADE_PCT}% of ₹{CAPITAL:,.0f}"),
        ("Step 5 · don't chase", f"more than {MAX_ABOVE_RANGE_PCT}% above the range top is marked Extended"),
        ("Step 5 · exit", "Weinstein, as in the deck: exit when the stock closes below a flattening or falling 30-week MA. "
                          "The page shows the current 30-week MA as the exit line. The deck sets no price target"),
    ] + ([("Thinly traded", f"average daily turnover (price × volume over the last 50 sessions) below "
                            f"₹{MIN_AVG_TURNOVER_CR:g} crore. The stock stays on the shortlist with this mark")]
         if MIN_AVG_TURNOVER_CR > 0 else []) + [
        ("Data source", "prices and financial statements: Yahoo Finance via yfinance · stock list and industries: NSE"),
        ("Reminder", "A rules-based filter for study. Not investment advice. Check every figure before acting."),
    ]
    return pd.DataFrame(rows, columns=["Rule", "Definition used in this run"])


def compute_screen():
    """Steps 1 to 5 for the whole universe. Returns the raw tables; presenting them is a separate job."""
    in_hours = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5, minutes=30))
    if in_hours.weekday() < 5 and dt.time(9, 15) <= in_hours.time() <= dt.time(15, 30):
        print("NOTE: the market is open, so today's price and volume are incomplete. "
              "Run after 4 pm IST for final signals.\n")

    print("1/4  Loading the stock list from NSE ...")
    uni = load_universe()
    print(f"     {len(uni)} stocks")
    print("2/4  Downloading two years of daily prices from Yahoo Finance ...")
    prices = fetch_prices(list(uni["Symbol"]))
    print("3/4  Applying the chart rules ...")
    A, ind, asof = screen_charts(prices, uni)

    short = A[A["_chart_pass"]].sort_values("RS rating", ascending=False).copy()
    print(f"4/4  Checking fundamentals for {len(short)} shortlisted stock(s) ...")
    extra = []
    for _, r in short.iterrows():
        f = check_fundamentals(fetch_fundamentals(r["Symbol"]), str(r["Industry"]))
        f.update(position_plan(r["Close"]))
        extra.append(f)
    if extra:
        short = pd.concat([short.reset_index(drop=True), pd.DataFrame(extra)], axis=1)
        short["_extended"] = short["% above range top"] > MAX_ABOVE_RANGE_PCT
        short["Entry zone"] = np.where(short["_extended"], "Extended, don't chase",
                                       f"Within {MAX_ABOVE_RANGE_PCT}% of range top")
        short["Industry strong"] = short["_ind_strong"]

        def verdict(r):
            miss = []
            if r["_ind_strong"] == False:                                   # noqa: E712
                miss.append("industry not strong")
            if not r["_fund_pass"]:
                miss.append("fundamentals" if r["_fund_known"] >= 3 else "fundamentals data missing")
            if r["_extended"]:
                miss.append("extended")
            if miss:
                return "Chart ✓, but: " + ", ".join(miss)
            return "ALL FILTERS PASS" + (" (industry not checked)" if pd.isna(r["_ind_strong"]) else "")

        short["Verdict"] = short.apply(verdict, axis=1)
        short["_ord"] = ~short["Verdict"].str.startswith("ALL")
        short = short.sort_values(["_ord", "RS rating"], ascending=[True, False]).reset_index(drop=True)

    watch = A[A["_clean"] & A["_trend"] & A["_stage2"] & (A["_in_base"] == True)             # noqa: E712
              & (A["Watch: % below range top"] <= MAX_ABOVE_RANGE_PCT)]
    watch = watch.sort_values(["Watch: % below range top", "RS rating"], ascending=[True, False])
    highs = A[A["_clean"] & A["_at_high"] & A["_trend"] & A["_stage2"] & ~A["_chart_pass"]]
    highs = highs.sort_values("RS rating", ascending=False)
    both = add_since(pd.concat([short[["Symbol"]], watch[["Symbol"]]], ignore_index=True), prices).drop_duplicates("Symbol")
    short = short.merge(both, on="Symbol", how="left")
    watch = watch.merge(both, on="Symbol", how="left")
    return {"A": A, "ind": ind, "asof": asof, "short": short, "watch": watch, "highs": highs,
            "prices": prices, "requested": len(uni)}


def run_screen():
    """Run everything, show the tables and save the Excel file (used by the notebook)."""
    R = compute_screen()
    A, ind, asof, short, watch, highs = R["A"], R["ind"], R["asof"], R["short"], R["watch"], R["highs"]
    if len(short):
        short = _marks(short, ["Industry strong"])

    short_cols = ["Symbol", "Company", "Industry", "Verdict", "Close", "Entry zone", "% above range top",
                  "Range top", "Breakout date", "Breakout volume ×", "Base weeks", "Base depth %", "RS rating",
                  "Industry strong", "Fundamentals", "Sales growth % (year)", "Profit growth % (year)",
                  "EPS growth % (year)", "Sales growth % (qtr YoY)", "Profit growth % (qtr YoY)",
                  "Debt/Equity", "ROE %", "ROCE %", "Stop ₹", "Shares", "Position ₹", "% of capital",
                  "Risk if stopped ₹", "Avg turnover ₹cr"]
    short_out = short[[c for c in short_cols if c in short]] if len(short) else pd.DataFrame(columns=short_cols)

    watch_out = watch[["Symbol", "Company", "Industry", "Close", "Watch: range top", "Watch: % below range top",
                       "Watch: base weeks", "Watch: base depth %", "RS rating", "% below 52w high"]].rename(
        columns={"Watch: range top": "Range top (trigger)", "Watch: % below range top": "% below range top",
                 "Watch: base weeks": "Base weeks", "Watch: base depth %": "Base depth %"})

    highs_out = highs[["Symbol", "Company", "Industry", "Close", "RS rating", "% below 52w high",
                       "Why not on the shortlist"]]

    tcols = [f"T{i}" for i in range(1, 9)]
    all_cols = (["Symbol", "Company", "Industry", "Date", "Close", "Why not on the shortlist", "Stage", "Trend score"]
                + tcols + ["RS rating", "52w high", "% below 52w high", "52w low", "% above 52w low",
                           "Days since 52w high", "SMA50", "SMA150", "SMA200", "30wk MA", "30wk MA 4wk change %",
                           "Breakout date", "Range top", "Base weeks", "Base depth %", "Breakout volume ×",
                           "% above range top", "Avg turnover ₹cr", "Data note"])
    all_out = _marks(A[[c for c in all_cols if c in A]].sort_values("RS rating", ascending=False), tcols)
    all_out.loc[all_out["Close"].isna(), tcols] = ""
    ind_out = _marks(ind, ["Strong"])

    n_pass = int(short_out["Verdict"].astype(str).str.startswith("ALL").sum()) if len(short_out) else 0
    print(f"\nData as of {asof:%A %d %B %Y} · {int(A['Close'].notna().sum())} stocks screened · "
          f"{len(short_out)} pass the chart filters · {n_pass} pass every filter")
    _show("SHORTLIST · at a 52-week high + flat-base breakout on volume + Stage 2 + trend template 8/8",
          short_out, "no stock passes every chart filter today. That is normal: these setups are rare. "
                     "See the watchlist below")
    _show(f"WATCHLIST · in a flat base, uptrend confirmed, within {MAX_ABOVE_RANGE_PCT}% of the range top "
          f"(no breakout yet)", watch_out.head(25))
    _show("AT 52-WEEK HIGHS · uptrend confirmed, but no flat-base breakout (top 25 by RS)", highs_out.head(25))
    _show("INDUSTRIES · strongest first", ind_out)

    fname = f"stage2_screen_{asof:%Y-%m-%d}.xlsx"
    sheets = {"Shortlist": short_out, "Watchlist": watch_out, "At 52w highs": highs_out,
              "Industries": ind_out, "All stocks": all_out, "Rules used": _rules_table(asof)}
    with pd.ExcelWriter(fname, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df = df.round(2)
            df.to_excel(xw, sheet_name=name, index=False)
            ws = xw.sheets[name]
            ws.freeze_panes = "B2"
            for j, col in enumerate(df.columns, start=1):
                width = max([len(str(col))] + [len(str(x)) for x in df[col].head(200)])
                ws.column_dimensions[ws.cell(row=1, column=j).column_letter].width = min(max(width + 2, 8), 60)
    print(f"\nSaved everything to {fname}")
    if IN_COLAB:
        try:
            from google.colab import files
            files.download(fname)
        except Exception:
            print("  (find it in the Files panel on the left)")
    return {"shortlist": short_out, "watchlist": watch_out, "at_highs": highs_out,
            "industries": ind_out, "all": all_out, "file": fname}


# ══════════════════════════════════════════════════════════════════════
#  WEBSITE — write the results to site/data.json for the web page
# ══════════════════════════════════════════════════════════════════════
import json, shutil, sys

LIST_DIR = "universe"     # NSE's stock list is kept here as a fallback for days NSE cannot be reached
SPARK_SESSIONS = 130      # about six months of closes for the small chart beside each stock
MIN_COVERAGE = 0.80       # publish only if prices arrived for at least this share of the universe
WATCHLIST_MAX = 80        # longest lists sent to the page (nearest to the range top first; strongest first)
HIGHS_MAX = 200


def _n(x, nd=2):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, nd) if math.isfinite(x) else None


def _t(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) or x == "" else str(x)


def _b(x):
    return True if x == True else (False if x == False else None)      # noqa: E712


def _spark(prices, sym, base_end_ago, sessions):
    """Recent closes plus where the flat base sits inside them (positions count from the left)."""
    c = prices[sym]["Close"].to_numpy(float)[-SPARK_SESSIONS:]
    end = len(c) - 1 - int(base_end_ago)
    return {"closes": [round(float(v), 2) for v in c],
            "base_from": max(end - int(sessions) + 1, 0), "base_to": end}


def build_payload(R):
    A, ind, asof, short, watch, highs, prices = (R[k] for k in ("A", "ind", "asof", "short", "watch", "highs", "prices"))
    out = {"meta": {
        "asof": asof.strftime("%Y-%m-%d"),
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "universe": UNIVERSE_LABEL.get(UNIVERSE, UNIVERSE),
        "requested": int(R["requested"]), "screened": int(A["Close"].notna().sum()),
        "stop_loss_pct": STOP_LOSS_PCT, "risk_pct": RISK_PER_TRADE_PCT,
        "max_above_range_pct": MAX_ABOVE_RANGE_PCT, "breakout_within_days": BREAKOUT_WITHIN_DAYS,
        "new_high_within_days": NEW_HIGH_WITHIN_DAYS, "breakout_volume_x": BREAKOUT_VOLUME_X,
        "min_rs": MIN_RS_RATING,
    }}

    out["shortlist"] = []
    for _, r in short.iterrows():
        missing = []
        industry, ind_known = _t(r["Industry"]), _b(r["_ind_strong"]) is not None
        if r["_ind_strong"] == False:                                       # noqa: E712
            missing.append("Industry is not strong")
        elif not ind_known:                    # step 3 could not be run, so this is not a full pass
            missing.append("Industry not checked")
            industry = _t(r.get("_yahoo_industry")) or "Industry not known"
        if not r["_fund_pass"]:
            missing.append("Fundamentals fail" if r["_fund_known"] >= 3 else "Fundamentals data missing")
        if r["_extended"]:
            missing.append("Extended")
        turnover = _n(r["Avg turnover ₹cr"], 2)
        if MIN_AVG_TURNOVER_CR > 0 and turnover is not None and turnover < MIN_AVG_TURNOVER_CR:
            missing.append("Thinly traded (" + (f"about ₹{turnover:g} crore a day" if turnover >= 0.1
                                               else "under ₹0.1 crore a day") + ")")
        out["shortlist"].append({
            "symbol": r["Symbol"], "company": _t(r["Company"]), "industry": industry,
            "close": _n(r["Close"]), "all_pass": not missing, "missing": missing,
            "extended": bool(r["_extended"]), "pct_above_top": _n(r["% above range top"], 1),
            "range_top": _n(r["Range top"]), "range_bottom": _n(r["Range bottom"]),
            "breakout_date": _t(r["Breakout date"]), "breakout_vol_x": _n(r["Breakout volume ×"], 1),
            "base_weeks": _n(r["Base weeks"], 1), "base_depth": _n(r["Base depth %"], 1),
            "rs": _n(r["RS rating"], 0), "pct_below_high": _n(r["% below 52w high"], 1),
            "industry_strong": _b(r["_ind_strong"]),
            "fund_pass": bool(r["_fund_pass"]), "fund_known": int(r["_fund_known"]),
            "fund_summary": _t(r["Fundamentals"]),
            "sales_y": _n(r["Sales growth % (year)"], 1), "profit_y": _n(r["Profit growth % (year)"], 1),
            "eps_y": _n(r["EPS growth % (year)"], 1), "sales_q": _n(r["Sales growth % (qtr YoY)"], 1),
            "profit_q": _n(r["Profit growth % (qtr YoY)"], 1), "de": _n(r["Debt/Equity"]),
            "roe": _n(r["ROE %"], 1), "roce": _n(r["ROCE %"], 1),
            "turnover_cr": _n(r["Avg turnover ₹cr"], 1),
            "stage2": bool(r["_stage2"]), "trend": [bool(r[f"T{i}"] == True) for i in range(1, 9)],   # noqa: E712
            "ma50": _n(r["SMA50"]), "ma150": _n(r["SMA150"]), "ma200": _n(r["SMA200"]),
            "wma30": _n(r["30wk MA"]), "wma30_chg": _n(r["30wk MA 4wk change %"], 1),
            "pct_above_low": _n(r["% above 52w low"], 0),
            "trend_since": _t(r.get("_trend_since")), "trend_since_open": _b(r.get("_trend_since_open")) is True,
            "stage2_since": _t(r.get("_stage2_since")), "stage2_since_open": _b(r.get("_stage2_since_open")) is True,
            "spark": _spark(prices, r["Symbol"], r["_bo_ago"] + 1, r["_bo_sessions"]),
        })

    # full passes first, then the strongest
    out["shortlist"].sort(key=lambda x: (not x["all_pass"], -(x["rs"] or 0)))

    out["watchlist"] = [{
        "symbol": r["Symbol"], "company": _t(r["Company"]), "industry": _t(r["Industry"]),
        "close": _n(r["Close"]), "range_top": _n(r["Watch: range top"]), "range_bottom": _n(r["_w_bottom"]),
        "pct_below_top": _n(r["Watch: % below range top"], 1), "base_weeks": _n(r["Watch: base weeks"], 1),
        "base_depth": _n(r["Watch: base depth %"], 1), "rs": _n(r["RS rating"], 0),
        "trend_since": _t(r.get("_trend_since")), "trend_since_open": _b(r.get("_trend_since_open")) is True,
        "stage2_since": _t(r.get("_stage2_since")), "stage2_since_open": _b(r.get("_stage2_since_open")) is True,
        "spark": _spark(prices, r["Symbol"], 0, r["_w_sessions"]),
    } for _, r in watch.head(WATCHLIST_MAX).iterrows()]

    out["highs"] = [{
        "symbol": r["Symbol"], "company": _t(r["Company"]), "industry": _t(r["Industry"]), "close": _n(r["Close"]),
        "rs": _n(r["RS rating"], 0), "pct_below_high": _n(r["% below 52w high"], 1),
        "why": _t(r["Why not on the shortlist"]),
    } for _, r in highs.head(HIGHS_MAX).iterrows()]

    out["industries"] = [{
        "industry": r["Industry"], "stocks": int(r["Stocks"]), "pct_above_200": _n(r["% above 200-day MA"], 0),
        "at_highs": int(r["At 52w highs (1 month)"]), "pct_at_highs": _n(r["% at 52w highs"], 0),
        "avg_rs": _n(r["Average RS"], 0), "strong": bool(r["Strong"]),
    } for _, r in ind.iterrows()]

    out["all"] = [{
        "symbol": r["Symbol"], "company": _t(r["Company"]), "industry": _t(r["Industry"]), "close": _n(r["Close"]),
        "rs": _n(r["RS rating"], 0), "trend": _n(r["Trend score"], 0), "stage": _t(r.get("Stage")),
        "pct_below_high": _n(r["% below 52w high"], 1),
        "why": "On the shortlist" if r["_chart_pass"] else _t(r["Why not on the shortlist"]),
    } for _, r in A.sort_values("RS rating", ascending=False, na_position="last").iterrows()]

    skip = ("Data as of", "Step 5 · stop and size", "Reminder")
    out["rules"] = [[a, b] for a, b in _rules_table(asof).itertuples(index=False) if a not in skip]
    at = next(i for i, row in enumerate(out["rules"]) if row[0] == "Step 5 · don't chase")
    out["rules"].insert(at, ["Step 5 · stop and size",
                             "the deck gives the stop as a percentage: typically 7–8% below the buy price and never "
                             "more than about 10%. The page takes the latest close as the buy price and sizes the "
                             "shares so that a stop-out costs the share of capital you enter (the deck: 1–2%)"])
    if UNIVERSE == "all_nse":
        out["rules"][0] = ["Universe", "every NSE main-board stock in the EQ and BE series. "
                                       "SME (Emerge) stocks are not included"]
    return out


def main(out_dir="site"):
    R = compute_screen()
    got, asked = len(R["prices"]), int(R["requested"])
    if got < MIN_COVERAGE * asked:
        sys.exit(f"\nSTOPPED: prices arrived for only {got} of {asked} stocks, so the relative-strength and "
                 f"industry figures would be unreliable. Nothing was published; the website keeps its previous "
                 f"results. This is usually a temporary Yahoo Finance rate limit, and the next run will try again.")
    payload = build_payload(R)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "data.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    shutil.copy(os.path.join("web", "index.html"), os.path.join(out_dir, "index.html"))
    os.makedirs("results", exist_ok=True)
    with open(os.path.join("results", "latest.json"), "w", encoding="utf-8") as f:
        json.dump({k: payload[k] for k in ("meta", "shortlist", "watchlist")}, f, ensure_ascii=False, indent=1, allow_nan=False)
    m = payload["meta"]
    print(f"\nData as of {m['asof']}: {m['screened']} of {m['requested']} stocks screened, "
          f"{len(payload['shortlist'])} on the shortlist "
          f"({sum(s['all_pass'] for s in payload['shortlist'])} pass every filter), "
          f"{len(payload['watchlist'])} on the watchlist. Website files written to {out_dir}/")


if __name__ == "__main__":
    main()
