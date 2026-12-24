import argparse
import os
from datetime import date, datetime

import pandas as pd
import requests

import bhavcopy_download as dl
import export_prices as exp
import extract_bhavcopy as ext
import identity_utils as u
import parse_bhavcopy as prs
import sanity_checks as chk
import store_database as db

UNIVERSE_PRICES_FILE = os.path.join(u.PROCESSED_DIR, "prices_universe.csv")
UNIVERSE_SEC_FILE = os.path.join(u.PROCESSED_DIR, "universe_securities.csv")
ADJUSTED_FILE = os.path.join(u.PROCESSED_DIR, "prices_adjusted.csv")


def add_single_day(target_date, skip_download=False):
    """Incrementally download, extract, parse, verify, and append a single trading day."""
    u.make_folders()
    iso = target_date.isoformat()
    print(f"=== Daily Update: {iso} ===")

    if target_date.weekday() >= 5:
        print(f"Skipping {iso}: weekend ({target_date.strftime('%A')}).")
        return {"status": "weekend", "date": iso, "rows_added": 0}

    # Check if already in prices_adjusted.csv
    if os.path.exists(ADJUSTED_FILE):
        existing_dates = set(pd.read_csv(ADJUSTED_FILE, usecols=["date"], dtype=str)["date"])
        if iso in existing_dates:
            print(f"{iso} is already present in {ADJUSTED_FILE}. Nothing to append.")
            return {"status": "already_present", "date": iso, "rows_added": 0}

    zip_name, _ = dl.get_name_and_url(target_date)
    zip_path = os.path.join(dl.RAW_DIR, zip_name)

    # 1. Download single day if needed
    if not os.path.exists(zip_path) or not dl.is_valid_zip(zip_path):
        if skip_download:
            print(f"Missing raw ZIP {zip_path} and --skip-download is set.")
            return {"status": "missing_raw", "date": iso, "rows_added": 0}
        session = requests.Session()
        session.headers.update(dl.HEADERS)
        try:
            dl.polite_get(session, "https://www.nseindia.com", timeout=30)
        except requests.RequestException:
            pass
        res, reason = dl.download_one(session, target_date)
        if res == "missing":
            print(f"No Bhavcopy published for {iso} (holiday/404).")
            return {"status": "holiday", "date": iso, "rows_added": 0}
        if res == "failed":
            raise RuntimeError(f"Failed to download {iso}: {reason}")

    # 2. Extract single ZIP
    ext_res = ext.extract_one(zip_name)
    if ext_res == "problem":
        raise RuntimeError(f"Failed to extract {zip_name}")

    # 3. Parse single CSV
    csv_name = zip_name[:-4] if zip_name.endswith(".zip") else zip_name
    day_df = prs.parse_one(csv_name)
    if day_df is None or len(day_df) == 0:
        raise RuntimeError(f"Failed to parse {csv_name}")
    day_df["date"] = day_df["date"].dt.strftime("%Y-%m-%d")

    # 4. Map security_id & filter to our universe
    ids = pd.read_csv(u.IDENTIFIER_FILE, dtype=str).fillna("")
    master = pd.read_csv(u.MASTER_FILE, dtype=str).fillna("")
    univ_sec = pd.read_csv(UNIVERSE_SEC_FILE, dtype=str).fillna("")
    universe_sids = set(univ_sec["security_id"])

    # Active identifier mappings (valid_to == "")
    active_ids = ids[ids["valid_to"] == ""].copy()
    merged = day_df.merge(active_ids[["ticker", "isin", "security_id"]], on=["ticker", "isin"], how="left")

    # Fallback by ISIN for universe securities in case a ticker rename happened today
    missing_mask = merged["security_id"].isna()
    if missing_mask.any():
        isin_map = active_ids[active_ids["security_id"].isin(universe_sids)].set_index("isin")["security_id"]
        merged.loc[missing_mask, "security_id"] = merged.loc[missing_mask, "isin"].map(isin_map)

    univ_day = merged[merged["security_id"].isin(universe_sids)].copy()
    univ_day = univ_day.merge(master[["security_id", "current_ticker"]], on="security_id", how="left")

    if len(univ_day) == 0:
        raise RuntimeError(f"0 universe rows matched for {iso}!")

    # Check for missing universe stocks on this day
    missing_sids = universe_sids - set(univ_day["security_id"])
    if missing_sids:
        print(f"WARNING: {len(missing_sids)} universe securities missing on {iso}: {sorted(missing_sids)}")

    # 5. Append to prices_universe.csv
    univ_cols = ["date", "ticker", "isin", "security_id", "open", "high", "low", "close", "volume", "current_ticker"]
    univ_day[univ_cols].to_csv(UNIVERSE_PRICES_FILE, mode="a", header=False, index=False)

    # 6. Build adjusted rows (for today, cumulative_factor = 1.0, raw = adjusted)
    adj_new = pd.DataFrame({
        "date": univ_day["date"],
        "current_ticker": univ_day["current_ticker"],
        "historical_ticker": univ_day["ticker"],
        "isin": univ_day["isin"],
        "security_id": univ_day["security_id"],
        "open": univ_day["open"],
        "high": univ_day["high"],
        "low": univ_day["low"],
        "close": univ_day["close"],
        "volume": univ_day["volume"],
        "raw_open": univ_day["open"],
        "raw_high": univ_day["high"],
        "raw_low": univ_day["low"],
        "raw_close": univ_day["close"],
        "raw_volume": univ_day["volume"],
        "cumulative_factor": 1.0,
    }).sort_values(["date", "security_id"])

    adj_new.to_csv(ADJUSTED_FILE, mode="a", header=False, index=False, float_format="%.6f")
    print(f"Appended {len(adj_new)} rows for {iso} to {ADJUSTED_FILE}.")

    # 7. Store to SQLite, run sanity checks, export Contract 1 prices.csv
    db.store_to_sqlite()
    chk.main()
    exp.export_prices()

    return {"status": "updated", "date": iso, "rows_added": len(adj_new)}


def main():
    parser = argparse.ArgumentParser(description="Incremental daily update ('add today') for Singularity data pipeline.")
    parser.add_argument("--date", type=str, default=None, help="Target date in YYYY-MM-DD (default: today)")
    parser.add_argument("--skip-download", action="store_true", help="Use existing raw ZIP without downloading")
    args = parser.parse_args()

    target = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else date.today()
    add_single_day(target, skip_download=args.skip_download)


if __name__ == "__main__":
    main()
