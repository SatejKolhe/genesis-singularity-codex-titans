import json
import os
import random
import time

import pandas as pd
import requests

import identity_utils as u

IN_FILE = os.path.join(u.PROCESSED_DIR, "prices_adjusted.csv")
ACTIONS_FILE = os.path.join(u.MASTER_DIR, "corporate_actions.csv")
OUT_FILE = os.path.join(u.PROCESSED_DIR, "second_source_check.csv")
CACHE_DIR = os.path.join(u.LOG_DIR, "second_source_cache")

SEED = 42
RANDOM_SAMPLE_SIZE = 20
TOLERANCE_PCT = 2.5   # allow small rounding / tick / corporate-action edge differences
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def fetch_yahoo_series(ticker, start_date, end_date, session, use_cache=True):
    """Fetch split-adjusted (NOT dividend-adjusted) daily close from Yahoo Finance v8 chart API."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache_path = os.path.join(CACHE_DIR, f"{ticker}.json")
    data = None

    if use_cache and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            data = None

    if data is None:
        p1 = int(pd.Timestamp(start_date).timestamp()) - 86400 * 5
        p2 = int(pd.Timestamp(end_date).timestamp()) + 86400 * 5
        url = (
            f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}.NS"
            f"?period1={p1}&period2={p2}&interval=1d&events=div,split"
        )
        time.sleep(0.5)
        try:
            r = session.get(url, timeout=15)
            if r.status_code != 200:
                return None, f"http_{r.status_code}"
            data = r.json()
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except requests.RequestException as e:
            return None, f"network_error:{type(e).__name__}"

    try:
        result = data["chart"]["result"][0]
        timestamps = result["timestamp"]
        closes = result["indicators"]["quote"][0]["close"]
        rows = {}
        for ts, c in zip(timestamps, closes):
            if c is not None:
                d_str = pd.to_datetime(ts, unit="s", utc=True).tz_convert("Asia/Kolkata").strftime("%Y-%m-%d")
                rows[d_str] = float(c)
        return rows, "ok"
    except (KeyError, IndexError, TypeError):
        return None, "parse_error"


def main():
    u.make_folders()
    prices = pd.read_csv(IN_FILE, dtype=str)
    prices["close"] = pd.to_numeric(prices["close"])
    prices["date_dt"] = pd.to_datetime(prices["date"])

    start_date = prices["date"].min()
    end_date = prices["date"].max()

    # 1. Select 20 random rows across the universe (reproducible with SEED)
    rng = random.Random(SEED)
    sample_indices = sorted(rng.sample(range(len(prices)), min(RANDOM_SAMPLE_SIZE, len(prices))))
    targets = []
    for idx in sample_indices:
        r = prices.iloc[idx]
        targets.append((r["date"], r["current_ticker"], float(r["close"]), "random_sample"))

    # 2. Also include day-before and ex-date for every adjusted corporate action
    if os.path.exists(ACTIONS_FILE):
        actions = pd.read_csv(ACTIONS_FILE, dtype=str)
        for _, a in actions.iterrows():
            sid = a["security_id"]
            ex = pd.Timestamp(a["ex_date"])
            g = prices[prices["security_id"] == sid].sort_values("date_dt")
            before = g[g["date_dt"] < ex]
            after = g[g["date_dt"] >= ex]
            if len(before) > 0:
                b = before.iloc[-1]
                targets.append((b["date"], b["current_ticker"], float(b["close"]), "pre_ex_date"))
            if len(after) > 0:
                f_row = after.iloc[0]
                targets.append((f_row["date"], f_row["current_ticker"], float(f_row["close"]), "on_ex_date"))

    # Deduplicate targets
    seen = set()
    unique_targets = []
    for d, t, c, kind in targets:
        if (d, t) not in seen:
            seen.add((d, t))
            unique_targets.append((d, t, c, kind))

    session = requests.Session()
    session.headers.update(HEADERS)

    yahoo_cache = {}
    results = []
    network_failures = 0

    for d_str, ticker, our_close, kind in unique_targets:
        if ticker not in yahoo_cache:
            series, status = fetch_yahoo_series(ticker, start_date, end_date, session)
            yahoo_cache[ticker] = (series, status)
        series, status = yahoo_cache[ticker]

        if series is None:
            if status.startswith("network_error"):
                network_failures += 1
            results.append({
                "date": d_str,
                "ticker": ticker,
                "check_type": kind,
                "our_close": round(our_close, 4),
                "yahoo_close": None,
                "pct_diff": None,
                "status": "NETWORK_UNAVAILABLE" if status.startswith("network_error") else f"NO_DATA({status})",
            })
            continue

        y_close = series.get(d_str)
        if y_close is None:
            results.append({
                "date": d_str,
                "ticker": ticker,
                "check_type": kind,
                "our_close": round(our_close, 4),
                "yahoo_close": None,
                "pct_diff": None,
                "status": "MISSING_DATE_ON_YAHOO",
            })
            continue

        pct_diff = abs(our_close - y_close) / y_close * 100.0
        row_status = "MATCH" if pct_diff <= TOLERANCE_PCT else "MISMATCH"
        results.append({
            "date": d_str,
            "ticker": ticker,
            "check_type": kind,
            "our_close": round(our_close, 4),
            "yahoo_close": round(y_close, 4),
            "pct_diff": round(pct_diff, 3),
            "status": row_status,
        })

    out_df = pd.DataFrame(results)
    out_df.to_csv(OUT_FILE, index=False)

    matched = (out_df["status"] == "MATCH").sum()
    mismatched = (out_df["status"] == "MISMATCH").sum()
    print(f"Second-source rows checked : {len(out_df)}")
    print(f"Matched (<= {TOLERANCE_PCT}% diff)   : {matched}")
    print(f"Mismatched                 : {mismatched}")
    print(f"Other (missing/network)    : {len(out_df) - matched - mismatched}")
    print(f"Saved to                   : {OUT_FILE}")

    if mismatched > 0:
        print("\nMismatches found:")
        print(out_df[out_df["status"] == "MISMATCH"].to_string(index=False))


if __name__ == "__main__":
    main()
