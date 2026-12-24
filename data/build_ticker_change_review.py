import os

import pandas as pd

import identity_utils as u

MAX_GAP_DAYS = 10

COLUMNS = [
    "company_name", "old_ticker", "new_ticker", "source_effective_date",
    "verified_effective_date", "circular_reference", "circular_url",
    "verification_status", "notes",
    # extra columns: what our own Bhavcopy data shows (this is NOT proof of identity)
    "in_universe", "data_old_isin", "data_old_last_date",
    "data_new_isin", "data_new_first_date", "data_check",
]


def main():
    u.make_folders()
    u.ensure_symbol_changes_file()

    combos, data_start, data_end = u.load_combos()
    tickers_in_data = set(combos["ticker"])

    # only events inside our data window that touch a ticker we have data for
    events = u.read_symbol_changes()
    events = events[events["old_ticker"] != events["new_ticker"]]
    events = events[(events["effective_date"] >= data_start) & (events["effective_date"] <= data_end)]
    events = events[events["old_ticker"].isin(tickers_in_data) | events["new_ticker"].isin(tickers_in_data)]

    universe = u.load_universe(list(zip(events["old_ticker"], events["new_ticker"])))

    rows = []
    for _, e in events.sort_values("effective_date").iterrows():
        a = u.find_old_side(combos, e["old_ticker"], e["effective_date"])
        b = u.find_new_side(combos, e["new_ticker"], e["effective_date"])

        old_isin = old_last = new_isin = new_first = ""
        if a is not None:
            old_isin = a["isin"]
            old_last = a["last_date"].strftime("%Y-%m-%d")
        if b is not None:
            new_isin = b["isin"]
            new_first = b["first_date"].strftime("%Y-%m-%d")

        if a is None:
            check = "old ticker has no data before this date"
        elif b is None:
            check = "new ticker has no data from this date"
        else:
            gap = (b["first_date"] - a["last_date"]).days
            if a["isin"] == b["isin"]:
                check = "same ISIN"
            else:
                check = "ISIN DIFFERS (this also needs an ISIN review row)"
            check += ", " + str(gap) + " calendar days between last old row and first new row"
            if gap > MAX_GAP_DAYS:
                check += ", LONG GAP"

        in_universe = "Y" if (e["old_ticker"] in universe or e["new_ticker"] in universe) else "N"
        rows.append({
            "company_name": e["company_name"],
            "old_ticker": e["old_ticker"],
            "new_ticker": e["new_ticker"],
            "source_effective_date": e["effective_date"].strftime("%Y-%m-%d"),
            "verified_effective_date": "",
            "circular_reference": "",
            "circular_url": "",
            "verification_status": "UNVERIFIED",
            "notes": "",
            "in_universe": in_universe,
            "data_old_isin": old_isin,
            "data_old_last_date": old_last,
            "data_new_isin": new_isin,
            "data_new_first_date": new_first,
            "data_check": check,
        })

    new_rows = pd.DataFrame(rows, columns=COLUMNS)

    # never overwrite the manual work: keep every existing row, add only new events
    old_rows = u.read_review(u.TICKER_REVIEW_FILE)
    if len(old_rows) > 0:
        def make_key(df):
            return df["old_ticker"] + "|" + df["new_ticker"] + "|" + df["source_effective_date"]
        new_by_key = new_rows.drop_duplicates(subset=["old_ticker", "new_ticker", "source_effective_date"]).copy()
        new_by_key["_k"] = make_key(new_by_key)
        in_univ_map = new_by_key.set_index("_k")["in_universe"]
        old_rows["_k"] = make_key(old_rows)
        old_rows["in_universe"] = old_rows["_k"].map(in_univ_map).fillna(old_rows["in_universe"])
        old_rows = old_rows.drop(columns=["_k"])
        fresh = new_rows[~make_key(new_rows).isin(make_key(old_rows))]
        result = pd.concat([old_rows, fresh], ignore_index=True).fillna("")
    else:
        fresh = new_rows
        result = new_rows

    result = result.sort_values(["in_universe", "source_effective_date"], ascending=[False, True])
    result.to_csv(u.TICKER_REVIEW_FILE, index=False)

    print("Data window              :", data_start.date(), "to", data_end.date())
    print("Ticker changes in window :", len(new_rows))
    print("   touching the universe :", (new_rows["in_universe"] == "Y").sum())
    print("New rows added           :", len(fresh))
    print("Saved to                 :", u.TICKER_REVIEW_FILE)


if __name__ == "__main__":
    main()