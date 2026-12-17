# Data pipeline: NSE daily prices

This folder builds the price table that the rest of the project reads. It takes the official NSE end-of-day files (bhavcopy) for the last five years and turns them into one clean table, one row per stock per day.

This README covers the steps from the raw download up to the single combined CSV. Ticker renames, split and bonus adjustment, the sanity checks and the final `prices.csv` export are separate steps and are documented when they are added.

## 1. Source

| Item | Value |
|---|---|
| Source | NSE daily bhavcopy (official end-of-day file, one per trading day) |
| Host | `https://nsearchives.nseindia.com` |
| Window | 2021-12-01 to the day the script is run |
| Download date | ____ (fill in) |
| Why this source | It is the official file, so we do the adjustment ourselves and can explain every number. |

NSE has two file formats, and the script handles both:

| Period | File name | URL path |
|---|---|---|
| Before 8 July 2024 (old format) | `cm02JAN2023bhav.csv.zip` | `/content/historical/EQUITIES/<year>/<MON>/` |
| From 8 July 2024 (UDiFF) | `BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv.zip` | `/content/cm/` |

Prices in these files are **raw**: they are not adjusted for splits or bonuses.

## 2. Folder layout

```
data/
├── download_bhavcopy.py     step 1: download the zip files
├── check_downloads.py       step 2: check the zip files
├── extract_bhavcopy.py      step 3: extract the csv files
├── parse_bhavcopy.py        step 4: combine everything into one table
├── raw/                     original zip files, never edited
├── extracted/               csv files taken out of the zips
├── processed/               the combined table
└── logs/                    problems found while running the scripts
```

`raw/`, `extracted/`, `processed/` and `logs/` are created by the scripts and are listed in `.gitignore`. Everything in them can be rebuilt by running the steps below.

## 3. Requirements

```
pip install requests pandas
```

## 4. How to run

Run the steps in this order. Each script finds its own folder, so you can run them from the repo root (`python data/download_bhavcopy.py`) or from inside `data/` (`python download_bhavcopy.py`). Both give the same result.

### Step 1: Download the raw files

```
python download_bhavcopy.py
```

- Downloads one zip per weekday into `raw/`, exactly as received.
- Picks the old or the UDiFF URL from the date (cutoff: 8 July 2024).
- Waits 1.5 seconds between requests and downloads one file at a time.
- Skips files that are already in `raw/`, so it is safe to run again.
- A 404 means NSE had no file that day (a holiday). The date goes to `logs/no_file.txt` and is not retried.
- Other errors are retried 3 times, then the date goes to `logs/failed.txt`.
- It stops after 10 failures in a row, in case NSE has blocked the connection.
- It takes about 30 to 40 minutes the first time.

Before the full run, you can test it on a short window that crosses the format change: set `START = date(2024, 7, 1)` and `END = date(2024, 7, 12)`, run it, then set the dates back.

### Step 2: Check the downloads

```
python check_downloads.py
```

Counts the zip files by format and lists any file that is not a valid zip. Expect about 245 to 250 files per year, and an empty list of corrupt files.

If `logs/failed.txt` exists, run Step 1 again. It only fetches the dates that are missing. If a corrupt zip is reported, delete that one file from `raw/` and run Step 1 again.

### Step 3: Extract the csv files

```
python extract_bhavcopy.py
```

- Reads each zip in `raw/` and writes its csv into `extracted/`. The zip files are only opened for reading and are never changed or deleted.
- Expects exactly one csv inside each zip. Anything else goes to `logs/extract_problems.txt`.
- Writes to a temporary `.part` file and renames it when the size matches, so a crash never leaves a half-written csv.
- Skips csv files that are already extracted.

Check: the number of csv files in `extracted/` equals the number of zip files in `raw/`, and `logs/extract_problems.txt` does not exist.

### Step 4: Parse everything into one table

```
python parse_bhavcopy.py
```

Reads every csv in `extracted/` and writes one combined file:

```
processed/prices_with_isin.csv
```

What the script does to each file:

1. Reads everything as text, so pandas does not guess types.
2. Detects the format from the column names (not from the file name).
3. Keeps only the `EQ` series (normal equity shares).
4. Renames the columns to the common names in the table below.
5. Converts the date to ISO format (`2026-12-14`), the prices to decimals and the volume to a whole number.
6. Leaves out rows that cannot be parsed and logs them in `logs/parse_problems.txt`.
7. Checks that the dates inside a file match the date in the file name.

Then it joins all days, sorts by date and ticker, and checks that prices are above zero, volume is not negative, low is not above high, and there is one row per date and ticker. The checks only report, they never change the data.

## 5. Column mapping

| Common name | Old format | UDiFF |
|---|---|---|
| `date` | `TIMESTAMP` (`02-JAN-2023`) | `TradDt` (`2024-07-08`) |
| `ticker` | `SYMBOL` | `TckrSymb` |
| `isin` | `ISIN` | `ISIN` |
| `open` | `OPEN` | `OpnPric` |
| `high` | `HIGH` | `HghPric` |
| `low` | `LOW` | `LwPric` |
| `close` | `CLOSE` | `ClsPric` |
| `volume` | `TOTTRDQTY` | `TtlTradgVol` |
| series (used to filter, then dropped) | `SERIES` | `SctySrs` |

The output columns, in order:

```
date, ticker, isin, open, high, low, close, volume
```

`isin` is kept on purpose. The ticker rename step needs it, and it is dropped only when the final seven-column `prices.csv` is exported (`date, ticker, open, high, low, close, volume`).

## 6. What the combined table is

- One long table: one row per stock per trading day, for every EQ stock in the NSE files.
- Prices are raw (not adjusted for splits or bonuses).
- Gaps are not filled. A day with no EQ row for a stock stays missing.
- Rows that failed parsing are left out and logged, not repaired by hand.

## 7. Results of the last run

Fill these in after the final run, from the script output:

| Item | Value |
|---|---|
| Zip files downloaded | ____ |
| Old format files | ____ |
| UDiFF files | ____ |
| Holidays skipped (lines in `logs/no_file.txt`) | ____ |
| Failed downloads (`logs/failed.txt`) | ____ |
| Extract problems | ____ |
| Parse problems | ____ |
| Total rows | ____ |
| Different tickers | ____ |
| Trading days | ____ (1,244 in the first run) |
| First / last date | ____ / ____ |

## 8. Known limits

- Prices are raw, so a split or bonus shows up as a sudden drop. This is handled in the adjustment step.
- The same company can appear under two tickers after a rename. This is handled in the ticker rename step.
- Only the `EQ` series is kept. If a stock moves to another series for a while, those days are missing from its history.
- The table holds every EQ stock, not only the project universe. Choosing the universe is a later step.

## 9. Rebuild from scratch

On a clean clone, with `raw/`, `extracted/`, `processed/` and `logs/` missing:

```
pip install requests pandas
python download_bhavcopy.py
python check_downloads.py
python extract_bhavcopy.py
python parse_bhavcopy.py
```

The result is `processed/prices_with_isin.csv`.