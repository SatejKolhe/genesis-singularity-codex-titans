import os
import random

import pandas as pd

import identity_utils as u

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
NIFTY_FILE = os.path.join(THIS_DIR, "ind_nifty500list.csv")
PRICES_FILE = os.path.join(THIS_DIR, "processed", "prices_with_isin.csv")

SELECTION_FILE = os.path.join(THIS_DIR, "universe_selection.csv")          # all 500, with the full audit trail
ALLOCATION_FILE = os.path.join(THIS_DIR, "universe_sector_allocation.csv")  # sector table for the README
CANDIDATES_FILE = os.path.join(THIS_DIR, "universe_candidates.txt")        # the selected symbols

SEED = 42               # agree it with the team BEFORE running, and never change it afterwards
TARGET = 50             # number of companies to select
EDGE_DAYS = 20          # a stock must trade in the first and last 20 trading days of the window
REQUIRE_FULL_WINDOW = True


def main():
    # ---------- 1. read the NIFTY 500 list (auto-download if missing) ----------
    u.ensure_nifty500_file()
    nifty = pd.read_csv(NIFTY_FILE, dtype=str)
    nifty.columns = nifty.columns.str.strip()
    for col in nifty.columns:
        nifty[col] = nifty[col].str.strip()
    nifty = nifty.rename(columns={"Company Name": "company_name", "Industry": "sector",
                                  "Symbol": "symbol", "ISIN Code": "isin"})
    nifty = nifty[["company_name", "sector", "symbol", "isin"]]
    nifty = nifty.sort_values("symbol").reset_index(drop=True)    # fixed order before shuffling
    total = len(nifty)
    if nifty["symbol"].duplicated().any():
        print("The NIFTY file has duplicate symbols, check it first.")
        raise SystemExit(1)

    # ---------- 2. quota per sector (largest remainder method) ----------
    counts = nifty["sector"].value_counts()
    exact = counts / total * TARGET
    quota = exact.astype(int)                       # whole part
    leftover = TARGET - int(quota.sum())
    by_remainder = sorted(counts.index, key=lambda s: (-(exact[s] - quota[s]), s))
    for sector in by_remainder[:leftover]:
        quota[sector] += 1

    # ---------- 3. which companies can be used (data availability only) ----------
    prices = pd.read_csv(PRICES_FILE, usecols=["date", "ticker", "isin"], dtype=str)
    prices["date"] = pd.to_datetime(prices["date"])
    days = pd.Series(prices["date"].unique()).sort_values().tolist()
    early_cutoff = days[EDGE_DAYS - 1]
    late_cutoff = days[-EDGE_DAYS]
    combos = prices.groupby(["ticker", "isin"])["date"].agg(["min", "max"]).reset_index()

    first_dates, last_dates, eligible, reasons = [], [], [], []
    for _, r in nifty.iterrows():
        rows = combos[(combos["ticker"] == r["symbol"]) | (combos["isin"] == r["isin"])]
        if len(rows) == 0:
            first_dates.append(None)
            last_dates.append(None)
            eligible.append("N")
            reasons.append("no data in the Bhavcopy table")
            continue
        first = rows["min"].min()
        last = rows["max"].max()
        first_dates.append(first)
        last_dates.append(last)
        if REQUIRE_FULL_WINDOW and first > early_cutoff:
            eligible.append("N")
            reasons.append("first trade after the start of the window")
        elif REQUIRE_FULL_WINDOW and last < late_cutoff:
            eligible.append("N")
            reasons.append("stopped trading before the end of the window")
        else:
            eligible.append("Y")
            reasons.append("")
    nifty["first_date_in_data"] = first_dates
    nifty["last_date_in_data"] = last_dates
    nifty["eligible"] = eligible
    nifty["not_eligible_reason"] = reasons

    # ---------- 4. random selection inside each sector ----------
    nifty["order_in_sector"] = 0
    nifty["selected"] = "N"
    shortfall = []
    for sector, group in nifty.groupby("sector"):
        ids = list(group.index)                              # already sorted by symbol
        rng = random.Random(str(SEED) + ":" + sector)        # one stream per sector
        rng.shuffle(ids)
        taken = 0
        for position, i in enumerate(ids, start=1):
            nifty.at[i, "order_in_sector"] = position
            if taken < quota[sector] and nifty.at[i, "eligible"] == "Y":
                nifty.at[i, "selected"] = "Y"
                taken += 1
        if taken < quota[sector]:
            shortfall.append(sector + ": needed " + str(quota[sector]) + ", only " + str(taken) + " usable")

    if shortfall:
        print("Not enough usable companies in:")
        for line in shortfall:
            print("  ", line)
        print("Nothing was saved. Discuss the rule with your validator, do not fix it by hand.")
        raise SystemExit(1)

    # ---------- 5. save ----------
    nifty = nifty.sort_values(["sector", "order_in_sector"])
    nifty.to_csv(SELECTION_FILE, index=False, date_format="%Y-%m-%d")

    selected = nifty[nifty["selected"] == "Y"]
    with open(CANDIDATES_FILE, "w") as f:
        for symbol in sorted(selected["symbol"]):
            f.write(symbol + "\n")

    allocation = pd.DataFrame({
        "companies": counts,
        "share_percent": (counts / total * 100).round(1),
        "exact_quota": exact.round(2),
        "quota": quota,
        "usable": nifty[nifty["eligible"] == "Y"].groupby("sector").size(),
        "selected": selected.groupby("sector").size(),
    }).fillna(0).astype({"usable": int, "selected": int})
    allocation.index.name = "sector"
    allocation.sort_index().to_csv(ALLOCATION_FILE)

    # ---------- 6. summary ----------
    print("Companies in the NIFTY list :", total)
    print("Seed                        :", SEED)
    print("Window                      :", days[0].date(), "to", days[-1].date())
    print("Not usable (data rule)      :", (nifty["eligible"] == "N").sum())
    print("Selected                    :", len(selected))
    print()
    print(allocation.sort_index().to_string())
    print()
    print(selected[["sector", "symbol", "company_name"]].sort_values(["sector", "symbol"]).to_string(index=False))


if __name__ == "__main__":
    main()  