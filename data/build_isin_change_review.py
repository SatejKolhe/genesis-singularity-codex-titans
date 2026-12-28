import pandas as pd

import identity_utils as u

COLUMNS = [
    "company_name", "ticker", "old_isin", "new_isin", "effective_date",
    "change_reason", "circular_reference", "circular_url",
    "continuity_status", "verification_status", "evidence_reference", "notes",
    # extra columns: what our own Bhavcopy data shows (this is NOT proof of identity)
    "in_universe", "data_old_last_date", "data_new_first_date", "data_check",
]


def main():
    u.make_folders()
    combos, data_start, data_end = u.load_combos()
    names = u.load_company_names()

    ticker_review = u.read_review(u.TICKER_REVIEW_FILE)
    pairs = []
    if len(ticker_review) > 0:
        pairs = list(zip(ticker_review["old_ticker"], ticker_review["new_ticker"]))
    universe = u.load_universe(pairs)

    found = {}   # (ticker, old_isin, new_isin) -> row

    def add(ticker, old_isin, new_isin, old_last, new_first):
        gap = (new_first - old_last).days
        if gap <= 0:
            check = "DATES OVERLAP, look at this one closely"
        else:
            check = str(gap) + " calendar days between last old row and first new row"
        found[(ticker, old_isin, new_isin)] = {
            "company_name": names.get(ticker, ""),
            "ticker": ticker,
            "old_isin": old_isin,
            "new_isin": new_isin,
            "effective_date": "",
            "change_reason": "",
            "circular_reference": "",
            "circular_url": "",
            "continuity_status": "UNVERIFIED",
            "verification_status": "UNVERIFIED",
            "evidence_reference": "",
            "notes": "",
            "in_universe": "Y" if ticker in universe else "N",
            "data_old_last_date": old_last.strftime("%Y-%m-%d"),
            "data_new_first_date": new_first.strftime("%Y-%m-%d"),
            "data_check": check,
        }

    # case 1: the same ticker appears with more than one ISIN
    for ticker, g in combos.groupby("ticker"):
        if len(g) < 2:
            continue
        g = g.sort_values("first_date").reset_index(drop=True)
        for i in range(len(g) - 1):
            a = g.iloc[i]
            b = g.iloc[i + 1]
            add(ticker, a["isin"], b["isin"], a["last_date"], b["first_date"])

    # case 2: a ticker change where the ISIN changed as well
    if len(ticker_review) > 0:
        for _, r in ticker_review.iterrows():
            if r["data_old_isin"] == "" or r["data_new_isin"] == "":
                continue
            if r["data_old_isin"] == r["data_new_isin"]:
                continue
            add(r["new_ticker"], r["data_old_isin"], r["data_new_isin"],
                pd.to_datetime(r["data_old_last_date"]), pd.to_datetime(r["data_new_first_date"]))

    new_rows = pd.DataFrame(list(found.values()), columns=COLUMNS)

    # never overwrite the manual work: keep every existing row, add only new events
    old_rows = u.read_review(u.ISIN_REVIEW_FILE)
    if len(old_rows) > 0:
        def make_key(df):
            return df["ticker"] + "|" + df["old_isin"] + "|" + df["new_isin"]
        new_by_key = new_rows.drop_duplicates(subset=["ticker", "old_isin", "new_isin"]).copy()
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

    result = result.sort_values(["in_universe", "ticker"], ascending=[False, True])
    result.to_csv(u.ISIN_REVIEW_FILE, index=False)

    print("ISIN changes found       :", len(new_rows))
    print("   touching the universe :", (new_rows["in_universe"] == "Y").sum())
    print("New rows added           :", len(fresh))
    print("Saved to                 :", u.ISIN_REVIEW_FILE)


if __name__ == "__main__":
    main()