import os
import re
import time
import pandas as pd
import requests

THIS_DIR = os.path.dirname(os.path.abspath(__file__))

RAW_DIR = os.path.join(THIS_DIR, "raw")
PROCESSED_DIR = os.path.join(THIS_DIR, "processed")
REVIEW_DIR = os.path.join(PROCESSED_DIR, "review")
MASTER_DIR = os.path.join(PROCESSED_DIR, "master")
LOG_DIR = os.path.join(THIS_DIR, "logs")

PRICES_FILE = os.path.join(PROCESSED_DIR, "prices_with_isin.csv")
PRICES_ID_FILE = os.path.join(PROCESSED_DIR, "prices_with_security_id.csv")
SYMBOL_CHANGE_FILE = os.path.join(RAW_DIR, "nse_symbol_changes.csv")
NIFTY_FILE = os.path.join(THIS_DIR, "ind_nifty500list.csv")
CANDIDATES_FILE = os.path.join(THIS_DIR, "universe_candidates.txt")

TICKER_REVIEW_FILE = os.path.join(REVIEW_DIR, "ticker_change_review.csv")
ISIN_REVIEW_FILE = os.path.join(REVIEW_DIR, "isin_change_review.csv")
MASTER_FILE = os.path.join(MASTER_DIR, "security_master.csv")
IDENTIFIER_FILE = os.path.join(MASTER_DIR, "security_identifiers.csv")

TICKER_LOG = os.path.join(LOG_DIR, "ticker_mapping_problems.txt")
ISIN_LOG = os.path.join(LOG_DIR, "isin_mapping_problems.txt")
SECURITY_LOG = os.path.join(LOG_DIR, "security_mapping_problems.txt")
ASSIGN_LOG = os.path.join(LOG_DIR, "security_assignment_problems.txt")


def make_folders():
    for folder in [RAW_DIR, REVIEW_DIR, MASTER_DIR, LOG_DIR]:
        os.makedirs(folder, exist_ok=True)


NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}


def _download_nse_csv(urls, dest_path, expected_marker):
    """Download a CSV from NSE/NiftyIndices with HTML guard and atomic write."""
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    session = requests.Session()
    session.headers.update(NSE_HEADERS)
    try:
        session.get("https://www.nseindia.com", timeout=15)
    except requests.RequestException:
        pass

    last_err = None
    for url in urls:
        time.sleep(1.5)
        try:
            r = session.get(url, timeout=30)
            r.raise_for_status()
            text = r.text
            if text.lstrip().lower().startswith(("<!doctype html", "<html")):
                last_err = f"HTML returned from {url}"
                continue
            if expected_marker not in text[:300]:
                last_err = f"Unexpected CSV format from {url}"
                continue
            tmp_path = dest_path + ".part"
            with open(tmp_path, "wb") as f:
                f.write(r.content)
            os.replace(tmp_path, dest_path)
            print(f"Downloaded {os.path.basename(dest_path)} from {url}")
            return dest_path
        except requests.RequestException as e:
            last_err = f"{type(e).__name__}: {e}"
    raise RuntimeError(f"Failed to download {os.path.basename(dest_path)}: {last_err}")


def ensure_nifty500_file(force=False):
    """Ensure ind_nifty500list.csv exists; download automatically from NSE if missing."""
    if not force and os.path.exists(NIFTY_FILE) and os.path.getsize(NIFTY_FILE) > 0:
        return NIFTY_FILE
    urls = [
        "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
        "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
    ]
    return _download_nse_csv(urls, NIFTY_FILE, "Symbol")


def ensure_symbol_changes_file(force=False):
    """Ensure raw/nse_symbol_changes.csv exists; download automatically from NSE if missing."""
    if not force and os.path.exists(SYMBOL_CHANGE_FILE) and os.path.getsize(SYMBOL_CHANGE_FILE) > 0:
        return SYMBOL_CHANGE_FILE
    urls = [
        "https://nsearchives.nseindia.com/content/equities/symbolchange.csv",
    ]
    return _download_nse_csv(urls, SYMBOL_CHANGE_FILE, "OLD SYMBOL")


def load_combos():
    """One row per (ticker, isin) with the first and last date seen in the Bhavcopy data."""
    prices = pd.read_csv(PRICES_FILE, usecols=["date", "ticker", "isin"], dtype=str)
    prices["date"] = pd.to_datetime(prices["date"])
    combos = prices.groupby(["ticker", "isin"]).agg(
        first_date=("date", "min"),
        last_date=("date", "max"),
    ).reset_index()
    return combos, prices["date"].min(), prices["date"].max()


def find_old_side(combos, ticker, date, isin=None):
    """The latest (ticker, isin) record that ends before the date. None if there is no such record."""
    rows = combos[(combos["ticker"] == ticker) & (combos["last_date"] < date)]
    if isin is not None:
        rows = rows[rows["isin"] == isin]
    if len(rows) == 0:
        return None
    return rows.sort_values("last_date").iloc[-1]


def find_new_side(combos, ticker, date, isin=None):
    """The first (ticker, isin) record that starts on or after the date. None if there is no such record."""
    rows = combos[(combos["ticker"] == ticker) & (combos["first_date"] >= date)]
    if isin is not None:
        rows = rows[rows["isin"] == isin]
    if len(rows) == 0:
        return None
    return rows.sort_values("first_date").iloc[0]


def read_symbol_changes():
    """NSE's symbol change file with clean column names and real dates (auto-downloads if missing)."""
    ensure_symbol_changes_file()
    sc = pd.read_csv(SYMBOL_CHANGE_FILE, dtype=str).fillna("")
    sc.columns = sc.columns.str.strip()
    sc = sc.rename(columns={
        "NAME OF THE COMPANY": "company_name",
        "OLD SYMBOL": "old_ticker",
        "NEW SYMBOL": "new_ticker",
        "EFFECTIVE DATE": "effective_date",
    })
    for col in sc.columns:
        sc[col] = sc[col].str.strip()
    sc["effective_date"] = pd.to_datetime(sc["effective_date"], format="%d-%b-%Y", errors="coerce")
    return sc


# review columns that hold dates
DATE_COLUMNS = ["source_effective_date", "verified_effective_date", "effective_date",
                "data_old_last_date", "data_new_first_date"]


def clean_date(text):
    """Return the date as YYYY-MM-DD. Accepts 2023-12-14 or 14-12-2023 (day first). Empty stays empty."""
    text = text.strip().split(" ")[0]       # Excel can add a time part
    if text == "":
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        return text
    parsed = pd.to_datetime(text, dayfirst=True, errors="coerce")
    if pd.isna(parsed):
        return text                          # leave it, the later checks will report it
    return parsed.strftime("%Y-%m-%d")


def read_review(path):
    """A review file as text. Empty table if the file does not exist yet."""
    if not os.path.exists(path):
        return pd.DataFrame()
    df = pd.read_csv(path, dtype=str).fillna("")
    for col in df.columns:
        df[col] = df[col].str.strip()
    for col in DATE_COLUMNS:
        if col in df.columns:
            df[col] = df[col].apply(clean_date)
    return df


def load_company_names():
    """ticker -> company name, from the symbol change file and the NIFTY 500 list."""
    names = {}
    if os.path.exists(SYMBOL_CHANGE_FILE) or not os.path.exists(NIFTY_FILE):
        ensure_symbol_changes_file()
        sc = read_symbol_changes()
        for _, r in sc.iterrows():
            names[r["new_ticker"]] = r["company_name"]
            names.setdefault(r["old_ticker"], r["company_name"])
    ensure_nifty500_file()
    if os.path.exists(NIFTY_FILE):
        nifty = pd.read_csv(NIFTY_FILE, dtype=str)
        nifty.columns = nifty.columns.str.strip()
        for _, r in nifty.iterrows():
            names[r["Symbol"].strip()] = r["Company Name"].strip()
    return names


def load_universe(pairs):
    """Candidate tickers, plus any ticker linked to them by a rename (pairs = old, new)."""
    universe = set()
    if os.path.exists(CANDIDATES_FILE):
        with open(CANDIDATES_FILE) as f:
            universe = set(line.strip() for line in f if line.strip())
    changed = True
    while changed:
        changed = False
        for old, new in pairs:
            if (old in universe) != (new in universe):
                universe.add(old)
                universe.add(new)
                changed = True
    return universe