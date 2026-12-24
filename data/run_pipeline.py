import argparse
import json
import os
import sqlite3
import time
from datetime import datetime

import pandas as pd

import adjust_prices
import assign_security_id
import bhavcopy_download
import build_corporate_actions
import build_isin_change_review
import build_security_tables
import build_ticker_change_review
import daily_update
import export_prices
import extract_bhavcopy
import filter_universe
import identity_utils as u
import parse_bhavcopy
import sanity_checks
import select_universe
import store_database
import verify_second_source

STAGES = ["download", "extract", "parse", "identity", "universe", "actions", "verify", "store"]
REPORT_FILE = os.path.join(u.LOG_DIR, "pipeline_verification_report.json")


def _check(condition, message, details=None):
    return {"passed": bool(condition), "message": message, "details": details}


def verify_download():
    raw_dir = bhavcopy_download.RAW_DIR
    zips = sorted(f for f in os.listdir(raw_dir) if f.endswith(".zip")) if os.path.exists(raw_dir) else []
    old_cnt = sum(1 for f in zips if not f.startswith("BhavCopy_NSE_CM"))
    udiff_cnt = sum(1 for f in zips if f.startswith("BhavCopy_NSE_CM"))
    part_files = [f for f in os.listdir(raw_dir) if f.endswith(".part")] if os.path.exists(raw_dir) else []
    checks = [
        _check(len(zips) >= 1000, f"Raw ZIP count >= 1000 (found {len(zips)})", {"total": len(zips), "old": old_cnt, "udiff": udiff_cnt}),
        _check(old_cnt > 0 and udiff_cnt > 0, f"Both old ({old_cnt}) and UDiFF ({udiff_cnt}) formats present"),
        _check(len(part_files) == 0, f"No leftover .part files (found {len(part_files)})"),
    ]
    return checks


def verify_extract():
    raw_zips = [f for f in os.listdir(bhavcopy_download.RAW_DIR) if f.endswith(".zip")]
    ext_csvs = [f for f in os.listdir(extract_bhavcopy.OUT_DIR) if f.endswith(".csv")] if os.path.exists(extract_bhavcopy.OUT_DIR) else []
    prob_exists = os.path.exists(extract_bhavcopy.EXTRACT_LOG) and os.path.getsize(extract_bhavcopy.EXTRACT_LOG) > 0
    checks = [
        _check(len(ext_csvs) >= len(raw_zips), f"Extracted CSVs ({len(ext_csvs)}) >= raw ZIPs ({len(raw_zips)})"),
        _check(not prob_exists, "No extract_problems.txt errors"),
    ]
    return checks


def verify_parse():
    path = parse_bhavcopy.OUT_FILE
    if not os.path.exists(path):
        return [_check(False, f"Missing {path}")]
    df = pd.read_csv(path, dtype=str)
    expected_cols = ["date", "ticker", "isin", "open", "high", "low", "close", "volume"]
    has_cols = list(df.columns) == expected_cols
    no_nulls = not df.isna().any().any()
    iso_ok = df["date"].str.match(r"^\d{4}-\d{2}-\d{2}$").all()
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = pd.to_numeric(df[c])
    pos_prices = bool((df[["open", "high", "low", "close"]] > 0).all().all())
    non_neg_vol = bool((df["volume"] >= 0).all())
    return [
        _check(has_cols, f"Exact columns {expected_cols}"),
        _check(len(df) > 100000, f"Row count > 100k (found {len(df)})", {"rows": len(df), "dates": int(df["date"].nunique())}),
        _check(no_nulls, "Zero null/NaN values"),
        _check(iso_ok, "All dates in ISO YYYY-MM-DD format"),
        _check(pos_prices and non_neg_vol, "All prices > 0 and volume >= 0"),
    ]


def verify_identity():
    checks = [
        _check(os.path.exists(u.MASTER_FILE), "security_master.csv exists"),
        _check(os.path.exists(u.IDENTIFIER_FILE), "security_identifiers.csv exists"),
        _check(os.path.exists(u.PRICES_ID_FILE), "prices_with_security_id.csv exists"),
        _check(not os.path.exists(u.ASSIGN_LOG), "No security_assignment_problems.txt"),
    ]
    if os.path.exists(u.PRICES_ID_FILE):
        sids = pd.read_csv(u.PRICES_ID_FILE, usecols=["date", "security_id"], dtype=str).fillna("")
        unassigned = int((sids["security_id"] == "").sum())
        dups = int(sids.duplicated(["date", "security_id"]).sum())
        checks.append(_check(unassigned == 0, f"All rows have security_id (unassigned={unassigned})"))
        checks.append(_check(dups == 0, f"No duplicate (date, security_id) rows (dups={dups})"))
    return checks


def verify_universe():
    checks = [
        _check(os.path.exists(filter_universe.UNIVERSE_FILE), "universe_selection.csv exists"),
        _check(os.path.exists(filter_universe.SUMMARY_FILE), "universe_securities.csv exists"),
        _check(os.path.exists(filter_universe.OUT_FILE), "prices_universe.csv exists"),
    ]
    if os.path.exists(filter_universe.SUMMARY_FILE):
        sec = pd.read_csv(filter_universe.SUMMARY_FILE, dtype=str)
        checks.append(_check(len(sec) >= 50, f"At least 50 stocks in universe (found {len(sec)})"))
    if os.path.exists(filter_universe.OUT_FILE):
        df = pd.read_csv(filter_universe.OUT_FILE, usecols=["date", "security_id", "current_ticker"], dtype=str)
        checks.append(_check(not df.isna().any().any(), f"prices_universe.csv has 0 nulls ({len(df)} rows)"))
    return checks


def verify_actions():
    checks = [
        _check(os.path.exists(adjust_prices.ACTIONS_FILE), "corporate_actions.csv exists"),
        _check(os.path.exists(adjust_prices.CHECK_FILE), "adjustment_check.csv exists"),
        _check(os.path.exists(adjust_prices.OUT_FILE), "prices_adjusted.csv exists"),
    ]
    if os.path.exists(adjust_prices.CHECK_FILE):
        chk_df = pd.read_csv(adjust_prices.CHECK_FILE, dtype=str)
        bad = int((chk_df["result"] != "OK").sum()) if len(chk_df) > 0 else 0
        checks.append(_check(bad == 0, f"All corporate action ex-date returns OK (flagged={bad})"))
    if os.path.exists(adjust_prices.OUT_FILE):
        adj = pd.read_csv(adjust_prices.OUT_FILE, dtype=str)
        has_raw = all(c in adj.columns for c in ["raw_open", "raw_high", "raw_low", "raw_close", "raw_volume", "cumulative_factor"])
        checks.append(_check(has_raw, "Raw prices and cumulative_factor preserved alongside adjusted prices"))
    return checks


def verify_verify():
    checks = [
        _check(os.path.exists(sanity_checks.SUMMARY_FILE), "validation_checks_run.csv exists"),
        _check(os.path.exists(sanity_checks.LOG_FILE), "validation_log.csv exists"),
        _check(os.path.exists(verify_second_source.OUT_FILE), "second_source_check.csv exists"),
    ]
    if os.path.exists(sanity_checks.SUMMARY_FILE):
        s = pd.read_csv(sanity_checks.SUMMARY_FILE)
        critical = ["price_not_above_zero", "negative_volume", "ohlc_order", "duplicate_row"]
        crit_flags = int(s[s["check"].isin(critical)]["flags"].sum())
        checks.append(_check(len(s) >= 9, f"All sanity check categories executed ({len(s)} checks)"))
        checks.append(_check(crit_flags == 0, f"Zero critical data integrity flags (found {crit_flags})"))
    return checks


def verify_store():
    checks = [
        _check(os.path.exists(store_database.DB_FILE), "singularity_data.db exists"),
        _check(os.path.exists(export_prices.OUT_FILE), "prices.csv exists"),
    ]
    if os.path.exists(store_database.DB_FILE) and os.path.exists(adjust_prices.OUT_FILE):
        adj_rows = sum(1 for _ in open(adjust_prices.OUT_FILE, encoding="utf-8")) - 1
        with sqlite3.connect(store_database.DB_FILE) as conn:
            db_rows = conn.execute("SELECT COUNT(*) FROM prices_adjusted").fetchone()[0]
            c1_rows = conn.execute("SELECT COUNT(*) FROM prices_contract1").fetchone()[0]
        checks.append(_check(db_rows == adj_rows and c1_rows == adj_rows,
                             f"SQLite row count matches CSV ({db_rows} == {adj_rows})"))
    if os.path.exists(export_prices.OUT_FILE):
        out = pd.read_csv(export_prices.OUT_FILE, dtype=str)
        expected = ["date", "ticker", "open", "high", "low", "close", "volume"]
        for c in ["open", "high", "low", "close", "volume"]:
            out[c] = pd.to_numeric(out[c])
        checks.extend([
            _check(list(out.columns) == expected, f"Contract 1 columns exact match: {expected}"),
            _check(out["ticker"].nunique() >= 50, f"At least 50 tickers in prices.csv (found {out['ticker'].nunique()})"),
            _check(not out.isna().any().any(), "Zero NaN values in prices.csv"),
            _check(not out.duplicated(["date", "ticker"]).any(), "Zero duplicate (date, ticker) rows in prices.csv"),
            _check(bool((out[["open", "high", "low", "close"]] > 0).all().all()), "All prices > 0 in prices.csv"),
            _check(bool((out["volume"] >= 0).all()), "All volumes >= 0 in prices.csv"),
        ])
    return checks


VERIFIERS = {
    "download": verify_download,
    "extract": verify_extract,
    "parse": verify_parse,
    "identity": verify_identity,
    "universe": verify_universe,
    "actions": verify_actions,
    "verify": verify_verify,
    "store": verify_store,
}


def run_stage(stage, skip_download=False, reselect_universe=False):
    if stage == "download":
        if skip_download:
            print("[download] Skipped (--skip-download); verifying existing raw ZIPs...")
        else:
            bhavcopy_download.main()
    elif stage == "extract":
        extract_bhavcopy.main()
    elif stage == "parse":
        parse_bhavcopy.main()
    elif stage == "identity":
        build_ticker_change_review.main()
        build_isin_change_review.main()
        build_security_tables.main()
        assign_security_id.main()
    elif stage == "universe":
        if reselect_universe or not os.path.exists(filter_universe.UNIVERSE_FILE):
            select_universe.main()
        filter_universe.main()
    elif stage == "actions":
        build_corporate_actions.main()
        adjust_prices.main()
    elif stage == "verify":
        verify_second_source.main()
        sanity_checks.main()
    elif stage == "store":
        store_database.main()
        export_prices.main()


def main():
    parser = argparse.ArgumentParser(description="Unified Singularity NSE Data Pipeline with Stage Verification")
    parser.add_argument("--skip-download", action="store_true", help="Skip downloading new Bhavcopy ZIPs")
    parser.add_argument("--reselect-universe", action="store_true", help="Re-run select_universe.py (only if intentional)")
    parser.add_argument("--from-stage", choices=STAGES, default="download", help="Start from this stage")
    parser.add_argument("--to-stage", choices=STAGES, default="store", help="Stop after this stage")
    parser.add_argument("--verify-only", action="store_true", help="Only run verification gates without executing stages")
    parser.add_argument("--update", action="store_true", help="Run incremental daily update ('add today')")
    parser.add_argument("--date", type=str, default=None, help="Target date YYYY-MM-DD for --update")
    args = parser.parse_args()

    u.make_folders()

    if args.update:
        target = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else datetime.today().date()
        daily_update.add_single_day(target, skip_download=args.skip_download)
        print("\nRunning post-update verification on verify & store stages...")
        for st in ["verify", "store"]:
            checks = VERIFIERS[st]()
            for c in checks:
                mark = "PASS" if c["passed"] else "FAIL"
                print(f"  [{mark}] ({st}) {c['message']}")
            if not all(c["passed"] for c in checks):
                raise SystemExit(1)
        return

    start_idx = STAGES.index(args.from_stage)
    end_idx = STAGES.index(args.to_stage)
    selected_stages = STAGES[start_idx:end_idx + 1]

    report = {
        "run_timestamp": datetime.now().isoformat(timespec="seconds"),
        "mode": "verify_only" if args.verify_only else "run",
        "stages": {},
    }

    all_passed = True
    for stage in selected_stages:
        print(f"\n==================== STAGE: {stage.upper()} ====================")
        t0 = time.monotonic()
        if not args.verify_only:
            run_stage(stage, skip_download=args.skip_download, reselect_universe=args.reselect_universe)
        elapsed = round(time.monotonic() - t0, 2)

        checks = VERIFIERS[stage]()
        stage_ok = all(c["passed"] for c in checks)
        report["stages"][stage] = {
            "passed": stage_ok,
            "elapsed_sec": elapsed,
            "checks": checks,
        }

        print(f"--- Verification Gate [{stage}] ---")
        for c in checks:
            mark = "PASS" if c["passed"] else "FAIL"
            print(f"  [{mark}] {c['message']}")

        if not stage_ok:
            all_passed = False
            with open(REPORT_FILE, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2)
            print(f"\nPIPELINE STOPPED: Stage '{stage}' failed verification. Report: {REPORT_FILE}")
            raise SystemExit(1)

    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print("\n==================== PIPELINE SUMMARY ====================")
    for stage in selected_stages:
        st_info = report["stages"][stage]
        print(f"  {stage:10s} : PASS ({st_info['elapsed_sec']}s, {len(st_info['checks'])} checks)")
    print(f"Verification report saved to: {REPORT_FILE}")
    if not all_passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
