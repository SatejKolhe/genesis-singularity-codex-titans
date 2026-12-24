import os

import pandas as pd

import identity_utils as u

IN_FILE = os.path.join(u.PROCESSED_DIR, "prices_universe.csv")
ACTIONS_FILE = os.path.join(u.MASTER_DIR, "corporate_actions.csv")
OUT_FILE = os.path.join(u.PROCESSED_DIR, "prices_adjusted.csv")
CHECK_FILE = os.path.join(u.PROCESSED_DIR, "adjustment_check.csv")

PRICE_COLUMNS = ["open", "high", "low", "close"]
ORDINARY_MOVE = 0.20     # after adjusting, the ex-date return should be smaller than this


def main():
    prices = pd.read_csv(IN_FILE, dtype=str).fillna("")
    for col in PRICE_COLUMNS + ["volume"]:
        prices[col] = pd.to_numeric(prices[col])
    prices["date"] = pd.to_datetime(prices["date"])

    actions = pd.read_csv(ACTIONS_FILE, dtype=str).fillna("")
    actions["ex_date"] = pd.to_datetime(actions["ex_date"])
    actions["adjustment_factor"] = pd.to_numeric(actions["adjustment_factor"])

    # keep the raw values next to the adjusted ones
    for col in PRICE_COLUMNS:
        prices["raw_" + col] = prices[col]
    prices["raw_volume"] = prices["volume"]

    # cumulative factor of every row = product of the factors of all events AFTER that row's date
    prices["cumulative_factor"] = 1.0
    for _, a in actions.iterrows():
        before_ex_date = (prices["security_id"] == a["security_id"]) & (prices["date"] < a["ex_date"])
        prices.loc[before_ex_date, "cumulative_factor"] *= a["adjustment_factor"]

    for col in PRICE_COLUMNS:
        prices[col] = prices["raw_" + col] / prices["cumulative_factor"]
    prices["volume"] = prices["raw_volume"] * prices["cumulative_factor"]

    # ---------- check: the return around every ex-date must look like an ordinary day ----------
    checks = []
    for _, a in actions.iterrows():
        g = prices[prices["security_id"] == a["security_id"]].sort_values("date")
        before = g[g["date"] < a["ex_date"]]
        after = g[g["date"] >= a["ex_date"]]
        if len(before) == 0 or len(after) == 0:
            continue
        b, f = before.iloc[-1], after.iloc[0]
        raw_ratio = b["raw_close"] / f["raw_close"]
        adjusted_return = f["close"] / b["close"] - 1
        checks.append({
            "security_id": a["security_id"],
            "current_ticker": b["current_ticker"],
            "action_type": a["action_type"],
            "ex_date": a["ex_date"].strftime("%Y-%m-%d"),
            "factor": a["adjustment_factor"],
            "raw_ratio_before_to_after": round(raw_ratio, 3),
            "adjusted_return_percent": round(adjusted_return * 100, 2),
            "result": "OK" if abs(adjusted_return) < ORDINARY_MOVE else "LOOK AT THIS",
        })
    check = pd.DataFrame(checks)
    check.to_csv(CHECK_FILE, index=False)

    # ---------- save ----------
    out = prices[["date", "current_ticker", "ticker", "isin", "security_id",
                  "open", "high", "low", "close", "volume",
                  "raw_open", "raw_high", "raw_low", "raw_close", "raw_volume", "cumulative_factor"]]
    out = out.rename(columns={"ticker": "historical_ticker"})
    out = out.sort_values(["date", "security_id"])
    out.to_csv(OUT_FILE, index=False, date_format="%Y-%m-%d", float_format="%.6f")

    print("Rows                 :", len(out))
    print("Events applied       :", len(actions))
    print("Securities adjusted  :", actions["security_id"].nunique(), "of", prices["security_id"].nunique())
    print("Dataset built on     :", pd.Timestamp.today().date(), "(write this in the README)")
    print("Saved to             :", OUT_FILE)
    print()
    if len(check) > 0:
        print(check.to_string(index=False))
        print()
        print("Events that need a look:", (check["result"] != "OK").sum())


if __name__ == "__main__":
    main()