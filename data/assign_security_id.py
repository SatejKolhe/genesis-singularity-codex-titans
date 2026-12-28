import os

import pandas as pd

import identity_utils as u

OUT_COLUMNS = ["date", "ticker", "isin", "security_id", "open", "high", "low", "close", "volume"]


def main():
    u.make_folders()
    problems = []

    prices = pd.read_csv(u.PRICES_FILE, dtype=str)
    ids = pd.read_csv(u.IDENTIFIER_FILE, dtype=str).fillna("")
    for df in [prices, ids]:
        for col in ["ticker", "isin"]:
            df[col] = df[col].str.strip()

    prices["row_id"] = range(len(prices))
    prices["_date"] = pd.to_datetime(prices["date"], errors="coerce")
    ids["valid_from"] = pd.to_datetime(ids["valid_from"], errors="coerce")
    ids["valid_to"] = pd.to_datetime(ids["valid_to"], errors="coerce")    # empty = still valid

    if prices["_date"].isna().any():
        problems.append(str(prices["_date"].isna().sum()) + " price rows have an invalid date")
    if ids["valid_from"].isna().any():
        problems.append("some identifier records have no valid_from")

    # every price row meets its identifier record, then we keep the ones whose date fits
    merged = prices.merge(ids, on=["ticker", "isin"], how="left")
    fits = (merged["security_id"].notna()
            & (merged["_date"] >= merged["valid_from"])
            & (merged["valid_to"].isna() | (merged["_date"] <= merged["valid_to"])))
    matches = merged[fits]

    match_count = matches.groupby("row_id").size()
    unique_matches = matches[~matches.duplicated("row_id", keep=False)]
    prices["security_id"] = prices["row_id"].map(unique_matches.set_index("row_id")["security_id"]).fillna("")

    # ---------- checks ----------
    unmatched = prices[~prices["row_id"].isin(match_count.index)]
    if len(unmatched) > 0:
        problems.append(str(len(unmatched)) + " price rows match no identifier record. First: "
                        + unmatched.iloc[0]["date"] + " " + unmatched.iloc[0]["ticker"] + " " + unmatched.iloc[0]["isin"])

    multiple = match_count[match_count > 1]
    if len(multiple) > 0:
        problems.append(str(len(multiple)) + " price rows match more than one identifier record")

    assigned = prices[prices["security_id"] != ""]
    duplicated = assigned.duplicated(subset=["date", "security_id"], keep=False)
    if duplicated.any():
        first = assigned[duplicated].iloc[0]
        problems.append(str(duplicated.sum()) + " rows share the same date and security_id. First: "
                        + first["date"] + " " + first["security_id"])

    # unmatched rows are kept with an empty security_id, never dropped
    prices[OUT_COLUMNS].to_csv(u.PRICES_ID_FILE, index=False)

    if problems:
        with open(u.ASSIGN_LOG, "w") as f:
            f.write("\n".join(problems) + "\n")
    elif os.path.exists(u.ASSIGN_LOG):
        os.remove(u.ASSIGN_LOG)

    print("Price rows               :", len(prices))
    print("Rows with a security_id  :", len(assigned))
    print("Securities               :", assigned["security_id"].nunique())
    print("Saved to                 :", u.PRICES_ID_FILE)
    if problems:
        print()
        print("PROBLEMS (also in", u.ASSIGN_LOG + "):")
        for p in problems:
            print("  ", p)
        raise SystemExit(1)
    print("All checks passed.")


if __name__ == "__main__":
    main()