import argparse
import math
import os
import pandas as pd


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    prices = pd.read_csv(args.data)
    rows = []

    for date, group in prices.groupby("date", sort=True):
        if "close" in group.columns:
            group = group[group["close"] > 0]
        tickers = sorted(group["ticker"].dropna().unique())
        n = len(tickers)
        if n == 0:
            continue
        # Use 0.9999 instead of 1.0 to prevent float64 summation drift above 1.0.
        weight = math.floor(min(0.20, 0.9999 / n) * 1_000_000) / 1_000_000
        for ticker in tickers:
            rows.append({"date": date, "ticker": ticker, "weight": weight})

    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    out_df = pd.DataFrame(rows, columns=["date", "ticker", "weight"])
    out_df.to_csv(args.out, index=False)


if __name__ == "__main__":
    main()