import os
import sqlite3

import pandas as pd

import identity_utils as u

DB_FILE = os.path.join(u.PROCESSED_DIR, "singularity_data.db")
IN_FILE = os.path.join(u.PROCESSED_DIR, "prices_adjusted.csv")
OUT_FILE = os.path.join(u.PROCESSED_DIR, "prices.csv")
COLUMNS = ["date", "ticker", "open", "high", "low", "close", "volume"]


def export_prices(db_path=DB_FILE, csv_path=IN_FILE, out_file=OUT_FILE):
    """Export the Contract 1 table (date, ticker, open, high, low, close, volume) from SQLite or CSV."""
    if db_path and os.path.exists(db_path):
        with sqlite3.connect(db_path) as conn:
            out = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM prices_contract1", conn)
        source_name = db_path
    else:
        prices = pd.read_csv(csv_path, dtype=str)
        for col in ["open", "high", "low", "close", "volume"]:
            prices[col] = pd.to_numeric(prices[col])
        out = pd.DataFrame({
            "date": prices["date"],
            "ticker": prices["current_ticker"],
            "open": prices["open"].round(4),
            "high": prices["high"].round(4),
            "low": prices["low"].round(4),
            "close": prices["close"].round(4),
            "volume": prices["volume"].round().astype("int64"),
        })
        out = out.sort_values(["date", "ticker"]).reset_index(drop=True)
        source_name = csv_path

    # Contract 1 invariant checks before saving
    problems = []
    if list(out.columns) != COLUMNS:
        problems.append(f"unexpected columns: {list(out.columns)}")
    if out.isna().any().any():
        problems.append("there are empty values")
    if out.duplicated(["date", "ticker"]).any():
        problems.append("duplicate (date, ticker) rows")
    if (out[["open", "high", "low", "close"]] <= 0).any().any():
        problems.append("non-positive prices present")
    if (out["volume"] < 0).any():
        problems.append("negative volume present")
    if problems:
        print("STOPPED:", ", ".join(problems))
        raise SystemExit(1)

    out[COLUMNS].to_csv(out_file, index=False)
    print("Source   :", source_name)
    print("Rows     :", len(out))
    print("Tickers  :", out["ticker"].nunique())
    print("Dates    :", out["date"].min(), "to", out["date"].max())
    print("Columns  :", ", ".join(COLUMNS))
    print("Saved to :", out_file)
    return out_file


def main():
    export_prices()


if __name__ == "__main__":
    main()
