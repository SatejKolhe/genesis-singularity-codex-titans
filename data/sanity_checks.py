import os

import pandas as pd

import identity_utils as u

IN_FILE = os.path.join(u.PROCESSED_DIR, "prices_adjusted.csv")
SECOND_SOURCE_FILE = os.path.join(u.PROCESSED_DIR, "second_source_check.csv")
LOG_FILE = os.path.join(u.THIS_DIR, "validation_log.csv")          # committed: it records your decisions
SUMMARY_FILE = os.path.join(u.THIS_DIR, "validation_checks_run.csv")
HOLIDAY_FILE = os.path.join(u.LOG_DIR, "no_file.txt")              # weekdays NSE had no file for
BIG_MOVE = 0.20
TOLERANCE = 1e-6

flags = []


def flag(date, ticker, check, detail):
    flags.append({"date": pd.Timestamp(date).strftime("%Y-%m-%d"), "ticker": ticker,
                  "check": check, "detail": detail})


def main():
    flags.clear()
    prices = pd.read_csv(IN_FILE, dtype=str)
    number_columns = [c for c in prices.columns if c not in ("date", "current_ticker", "historical_ticker", "isin", "security_id")]
    for col in number_columns:
        prices[col] = pd.to_numeric(prices[col])
    prices["date"] = pd.to_datetime(prices["date"])
    prices = prices.sort_values(["security_id", "date"]).reset_index(drop=True)

    # every trading day of the whole market, from the full Bhavcopy table
    market_days = pd.read_csv(u.PRICES_FILE, usecols=["date"], dtype=str)["date"]
    market_days = list(pd.Series(pd.to_datetime(market_days).unique()).sort_values())
    position = {d: i for i, d in enumerate(market_days)}

    # ---- check 1: prices above zero, volume not negative ----
    for col in ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]:
        for _, r in prices[prices[col] <= 0].iterrows():
            flag(r["date"], r["current_ticker"], "price_not_above_zero", col + " = " + str(r[col]))
    for col in ["volume", "raw_volume"]:
        for _, r in prices[prices[col] < 0].iterrows():
            flag(r["date"], r["current_ticker"], "negative_volume", col + " = " + str(r[col]))

    # ---- check 2: low <= open and close <= high ----
    for prefix in ["", "raw_"]:
        o, h, l, c = prefix + "open", prefix + "high", prefix + "low", prefix + "close"
        bad = prices[(prices[l] > prices[o] + TOLERANCE) | (prices[l] > prices[c] + TOLERANCE)
                     | (prices[h] < prices[o] - TOLERANCE) | (prices[h] < prices[c] - TOLERANCE)
                     | (prices[l] > prices[h] + TOLERANCE)]
        for _, r in bad.iterrows():
            flag(r["date"], r["current_ticker"], "ohlc_order",
                 prefix + "open/high/low/close = " + ", ".join(str(round(r[x], 4)) for x in [o, h, l, c]))

    # ---- check 3: one row per date and ticker ----
    for key in ["security_id", "current_ticker"]:
        for _, r in prices[prices.duplicated(["date", key], keep="first")].iterrows():
            flag(r["date"], r["current_ticker"], "duplicate_row", "more than one row for the same date and " + key)

    # ---- check 4: every date is a trading day ----
    holidays = set()
    if os.path.exists(HOLIDAY_FILE):
        with open(HOLIDAY_FILE) as f:
            holidays = set(line.strip() for line in f if line.strip())
    else:
        print("WARNING: no holiday list at", HOLIDAY_FILE, "- only weekends are checked")
    for _, r in prices.iterrows():
        if r["date"].dayofweek >= 5:
            flag(r["date"], r["current_ticker"], "not_a_weekday", "special session? " + r["date"].day_name())
        elif r["date"].strftime("%Y-%m-%d") in holidays:
            flag(r["date"], r["current_ticker"], "on_a_holiday", "NSE published no file for this weekday")

    # ---- check 5: no missing trading days for any stock ----
    missing_total = 0
    expected_total = 0
    for sid, g in prices.groupby("security_id"):
        ticker = g["current_ticker"].iloc[0]
        first, last = position[g["date"].min()], position[g["date"].max()]
        expected = set(range(first, last + 1))
        have = set(position[d] for d in g["date"] if d in position)
        expected_total += len(expected)
        gone = sorted(expected - have)
        missing_total += len(gone)
        run_start = None
        for i, p in enumerate(gone):
            if run_start is None:
                run_start = p
            if i == len(gone) - 1 or gone[i + 1] != p + 1:
                flag(market_days[run_start], ticker, "missing_trading_days",
                     str(p - run_start + 1) + " trading day(s) missing, " + str(market_days[run_start].date())
                     + " to " + str(market_days[p].date()))
                run_start = None

    # ---- check 6: daily move beyond 20 percent (on adjusted prices) ----
    prices["previous_close"] = prices.groupby("security_id")["close"].shift(1)
    prices["move"] = prices["close"] / prices["previous_close"] - 1
    for _, r in prices[prices["move"].abs() > BIG_MOVE].iterrows():
        flag(r["date"], r["current_ticker"], "move_beyond_20pct",
             str(round(r["move"] * 100, 1)) + "% close to close (" + str(round(r["previous_close"], 2))
             + " to " + str(round(r["close"], 2)) + ")")

    # ---- check 7: agreement with a second source (Yahoo Finance split-adjusted) ----
    if os.path.exists(SECOND_SOURCE_FILE):
        ss = pd.read_csv(SECOND_SOURCE_FILE, dtype=str).fillna("")
        for _, r in ss[ss["status"] == "MISMATCH"].iterrows():
            flag(r["date"], r["ticker"], "second_source_mismatch",
                 f"{r['check_type']}: ours={r['our_close']} vs yahoo={r['yahoo_close']} ({r['pct_diff']}% diff)")

    # ---- check 8: row count near stocks x trading days ----
    stocks = prices["security_id"].nunique()
    print("Row count: rows =", len(prices), ", expected from first to last date of each stock =", expected_total,
          ", missing =", missing_total, ", stocks =", stocks, ", market trading days =", len(market_days))

    # ---------- write the log, keeping what you already wrote in the action column ----------
    log = pd.DataFrame(flags, columns=["date", "ticker", "check", "detail"])
    log["action"] = ""
    if os.path.exists(LOG_FILE):
        old = pd.read_csv(LOG_FILE, dtype=str).fillna("")
        old["key"] = old["date"] + "|" + old["ticker"] + "|" + old["check"]
        log["key"] = log["date"] + "|" + log["ticker"] + "|" + log["check"]
        log["action"] = log["key"].map(old.drop_duplicates("key").set_index("key")["action"]).fillna("")
        log = log.drop(columns=["key"])
    log = log.sort_values(["check", "ticker", "date"])
    log.to_csv(LOG_FILE, index=False)

    names = ["price_not_above_zero", "negative_volume", "ohlc_order", "duplicate_row", "not_a_weekday",
             "on_a_holiday", "missing_trading_days", "move_beyond_20pct", "second_source_mismatch"]
    summary = pd.DataFrame({"check": names, "flags": [(log["check"] == n).sum() for n in names]})
    summary["run_on"] = str(pd.Timestamp.today().date())
    summary.to_csv(SUMMARY_FILE, index=False)

    print()
    print(summary.to_string(index=False))
    print()
    print("Flags without an action written yet:", (log["action"] == "").sum())
    print("Log:", LOG_FILE)


if __name__ == "__main__":
    main()