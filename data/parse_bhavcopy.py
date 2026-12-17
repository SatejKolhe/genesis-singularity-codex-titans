import os

import pandas as pd

# ---------------------------------------------------------------
# 1. Paths. All folders sit next to this script, inside data/
# ---------------------------------------------------------------
THIS_DIR = os.path.dirname(os.path.abspath(__file__))
IN_DIR = os.path.join(THIS_DIR, "extracted")      # input: csvs from step 2
OUT_DIR = os.path.join(THIS_DIR, "processed")     # output: combined table
LOG_DIR = os.path.join(THIS_DIR, "logs")
OUT_FILE = os.path.join(OUT_DIR, "prices_with_isin.csv")
PARSE_LOG = os.path.join(LOG_DIR, "parse_problems.txt")

# ---------------------------------------------------------------
# 2. Column mapping. Left side is the name in the NSE file,
#    right side is our common name (Contract 1).
#    ISIN is kept for now because we need it later to track renames.
# ---------------------------------------------------------------
OLD_COLUMNS = {
    "TIMESTAMP": "date",
    "SYMBOL": "ticker",
    "ISIN": "isin",
    "OPEN": "open",
    "HIGH": "high",
    "LOW": "low",
    "CLOSE": "close",
    "TOTTRDQTY": "volume",
}
OLD_SERIES_COLUMN = "SERIES"

UDIFF_COLUMNS = {
    "TradDt": "date",
    "TckrSymb": "ticker",
    "ISIN": "isin",
    "OpnPric": "open",
    "HghPric": "high",
    "LwPric": "low",
    "ClsPric": "close",
    "TtlTradgVol": "volume",
}
UDIFF_SERIES_COLUMN = "SctySrs"

PRICE_COLUMNS = ["open", "high", "low", "close"]
FINAL_COLUMNS = ["date", "ticker", "isin", "open", "high", "low", "close", "volume"]


def log_problem(text):
    """Print a problem and also save it in the log file."""
    print("   PROBLEM:", text)
    with open(PARSE_LOG, "a") as f:
        f.write(text + "\n")


# ---------------------------------------------------------------
# 3. Work out which date a file should contain, from its file name.
#    Used later to check that the dates inside the file are right.
# ---------------------------------------------------------------
def date_from_filename(file_name):
    if file_name.startswith("BhavCopy_NSE_CM"):
        # BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv -> 20240708
        text = file_name.split("_")[6]
        return pd.to_datetime(text, format="%Y%m%d")
    # cm02JAN2023bhav.csv -> 02JAN2023
    text = file_name[2:11]
    return pd.to_datetime(text, format="%d%b%Y")


# ---------------------------------------------------------------
# 4. Parse one csv file into the common format.
#    Returns a DataFrame, or None if the file has a problem.
# ---------------------------------------------------------------
def parse_one(file_name):
    path = os.path.join(IN_DIR, file_name)

    # read everything as text first, so pandas does not guess types
    df = pd.read_csv(path, dtype=str)
    df.columns = df.columns.str.strip()      # remove stray spaces in headers

    # 4a. Detect the format from the column names, not from the file name
    if "TckrSymb" in df.columns:
        columns = UDIFF_COLUMNS
        series_column = UDIFF_SERIES_COLUMN
        date_format = "%Y-%m-%d"             # UDiFF dates are already ISO
    elif "SYMBOL" in df.columns:
        columns = OLD_COLUMNS
        series_column = OLD_SERIES_COLUMN
        date_format = "%d-%b-%Y"             # old format: 02-JAN-2023
    else:
        log_problem(file_name + ": unknown format, columns are " + str(list(df.columns)))
        return None

    # 4b. Make sure every column we need is really there
    needed = list(columns.keys()) + [series_column]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        log_problem(file_name + ": missing columns " + str(missing))
        return None

    # 4c. Keep only the EQ series (normal equity shares).
    #     This drops BE, BZ, SM, bonds, ETFs in other series, etc.
    df[series_column] = df[series_column].str.strip()
    df = df[df[series_column] == "EQ"]

    # 4d. Keep only the columns we need and rename them to the common names
    df = df[list(columns.keys())].rename(columns=columns)

    # 4e. Clean the text columns
    df["ticker"] = df["ticker"].str.strip()
    df["isin"] = df["isin"].str.strip()
    df["date"] = df["date"].str.strip()

    # 4f. Convert the date to a real date (written back out as 2026-12-14)
    df["date"] = pd.to_datetime(df["date"], format=date_format, errors="coerce")

    # 4g. Convert prices and volume to numbers.
    #     Anything that cannot be converted becomes NaN, and we log it below.
    for col in PRICE_COLUMNS + ["volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # 4h. Rows that could not be parsed: log them, do not hide them
    bad = df[df[["date"] + PRICE_COLUMNS + ["volume"]].isna().any(axis=1)]
    if len(bad) > 0:
        log_problem(file_name + ": " + str(len(bad)) + " rows could not be parsed, "
                    "first ticker: " + str(bad["ticker"].iloc[0]) + " (rows left out)")
        df = df.drop(bad.index)

    # 4i. Check the dates inside the file match the date in the file name
    expected_date = date_from_filename(file_name)
    wrong_dates = df[df["date"] != expected_date]
    if len(wrong_dates) > 0:
        log_problem(file_name + ": " + str(len(wrong_dates)) + " rows have a date "
                    "different from the file name date " + str(expected_date.date()))

    # 4j. Volume must be a whole number
    df["volume"] = df["volume"].astype("int64")

    return df[FINAL_COLUMNS]


# ---------------------------------------------------------------
# 5. Main: parse every file, join them, check, and save
# ---------------------------------------------------------------
def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)

    # start a fresh problem log for this run
    if os.path.exists(PARSE_LOG):
        os.remove(PARSE_LOG)

    print("Reading csvs from:", IN_DIR)
    file_names = sorted(f for f in os.listdir(IN_DIR) if f.endswith(".csv"))
    print("Files found:", len(file_names))

    tables = []
    old_count = 0
    udiff_count = 0
    problem_files = 0

    for i, name in enumerate(file_names, start=1):
        df = parse_one(name)
        if df is None:
            problem_files += 1
            continue
        tables.append(df)

        if name.startswith("BhavCopy_NSE_CM"):
            udiff_count += 1
        else:
            old_count += 1

        if i % 100 == 0:
            print(i, "of", len(file_names), "done")

    # 5a. Join all days into one long table
    prices = pd.concat(tables, ignore_index=True)

    # 5b. Sort by date, then ticker
    prices = prices.sort_values(["date", "ticker"]).reset_index(drop=True)

    # 5c. Basic checks. These only report, they never change the data.
    if (prices[PRICE_COLUMNS] <= 0).any().any():
        log_problem("some prices are zero or negative")
    if (prices["volume"] < 0).any():
        log_problem("some volumes are negative")
    if (prices["low"] > prices["high"]).any():
        log_problem("some rows have low above high")

    duplicates = prices.duplicated(subset=["date", "ticker"]).sum()
    if duplicates > 0:
        log_problem(str(duplicates) + " duplicate (date, ticker) rows found")

    # 5d. Save. Dates are written in ISO format (2026-12-14).
    prices.to_csv(OUT_FILE, index=False, date_format="%Y-%m-%d")

    # 5e. Summary
    print()
    print("Old format files parsed  :", old_count)
    print("UDiFF files parsed       :", udiff_count)
    print("Files with problems      :", problem_files)
    print("Total rows               :", len(prices))
    print("Different tickers        :", prices["ticker"].nunique())
    print("Different trading days   :", prices["date"].nunique())
    print("First date               :", prices["date"].min().date())
    print("Last date                :", prices["date"].max().date())
    print("Saved to                 :", OUT_FILE)


if __name__ == "__main__":
    main()