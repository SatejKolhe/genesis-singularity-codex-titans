import os

import pandas as pd

import identity_utils as u

UNIVERSE_FILE = os.path.join(u.THIS_DIR, "universe_selection.csv")
OUT_FILE = os.path.join(u.PROCESSED_DIR, "prices_universe.csv")
SUMMARY_FILE = os.path.join(u.PROCESSED_DIR, "universe_securities.csv")


def main():
    selection = pd.read_csv(UNIVERSE_FILE, dtype=str).fillna("")
    chosen = selection[selection["selected"] == "Y"]
    ids = pd.read_csv(u.IDENTIFIER_FILE, dtype=str)
    master = pd.read_csv(u.MASTER_FILE, dtype=str).fillna("")

    # ---------- 1. find the security_id of every selected company ----------
    problems = []
    rows = []
    for _, c in chosen.iterrows():
        found = ids[(ids["ticker"] == c["symbol"]) | (ids["isin"] == c["isin"])]["security_id"].unique()
        if len(found) == 0:
            problems.append(c["symbol"] + ": not found in the identity tables")
        elif len(found) > 1:
            problems.append(c["symbol"] + ": history is split across " + ", ".join(found)
                            + ". A ticker or ISIN change for this company is not verified yet.")
        else:
            rows.append({"symbol": c["symbol"], "company_name": c["company_name"],
                         "sector": c["sector"], "security_id": found[0]})

    if problems:
        print("STOPPED. Fix these in the review files (verify the missing event), then run the two build scripts again:")
        for p in problems:
            print("  ", p)
        raise SystemExit(1)

    wanted = pd.DataFrame(rows)
    if wanted["security_id"].duplicated().any():
        print("STOPPED. Two selected companies share one security_id:")
        print(wanted[wanted["security_id"].duplicated(keep=False)])
        raise SystemExit(1)

    # ---------- 2. keep only those securities ----------
    prices = pd.read_csv(u.PRICES_ID_FILE, dtype=str).fillna("")
    prices = prices[prices["security_id"].isin(wanted["security_id"])]
    prices = prices.merge(master[["security_id", "current_ticker"]], on="security_id", how="left")
    prices = prices.sort_values(["date", "security_id"])
    prices.to_csv(OUT_FILE, index=False)

    # ---------- 3. one summary row per security ----------
    total_days = pd.read_csv(u.PRICES_ID_FILE, usecols=["date"], dtype=str)["date"].nunique()
    summary = prices.groupby("security_id").agg(
        first_date=("date", "min"),
        last_date=("date", "max"),
        trading_days=("date", "nunique"),
        tickers_used=("ticker", lambda s: " > ".join(pd.unique(s))),
        isins_used=("isin", "nunique"),
    ).reset_index()
    summary["coverage"] = (summary["trading_days"] / total_days).round(3)
    summary = wanted.merge(summary, on="security_id").sort_values("symbol")
    summary.to_csv(SUMMARY_FILE, index=False)

    print("Selected companies :", len(chosen))
    print("Securities kept    :", len(wanted))
    print("Rows kept          :", len(prices))
    print("Trading days       :", total_days)
    print()
    print(summary[["symbol", "security_id", "first_date", "last_date", "coverage", "tickers_used", "isins_used"]]
          .to_string(index=False))
    print()
    print("Coverage below 0.98:")
    print(summary[summary["coverage"] < 0.98][["symbol", "first_date", "last_date", "coverage"]].to_string(index=False))


if __name__ == "__main__":
    main()