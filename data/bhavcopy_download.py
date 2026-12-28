import os
import time
import zipfile
from datetime import date, datetime, timedelta

import requests

# folders are created next to this script, i.e. inside data/
THIS_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(THIS_DIR, "raw")
LOG_DIR = os.path.join(THIS_DIR, "logs")
NO_FILE_LOG = os.path.join(LOG_DIR, "no_file.txt")   # holidays / unavailable dates (404)
FAILED_LOG = os.path.join(LOG_DIR, "failed.txt")     # real errors with reasons

BASE = "https://nsearchives.nseindia.com"

START = date(2021, 12, 1)
END = date.today()
UDIFF_START = date(2024, 7, 8)   # old format stops, UDiFF starts
MIN_REQUEST_INTERVAL = 1.5       # seconds between consecutive HTTP request start times

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://www.nseindia.com/all-reports",
}

_last_request_time = 0.0


def polite_get(session, url, timeout=30, stream=False):
    """Centralized HTTP GET that enforces at least MIN_REQUEST_INTERVAL between requests."""
    global _last_request_time
    elapsed = time.monotonic() - _last_request_time
    if _last_request_time > 0 and elapsed < MIN_REQUEST_INTERVAL:
        time.sleep(MIN_REQUEST_INTERVAL - elapsed)
    _last_request_time = time.monotonic()
    return session.get(url, timeout=timeout, stream=stream)


def is_valid_zip(path):
    """Verify both ZIP structure and CRC integrity of every member inside the archive."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    try:
        with zipfile.ZipFile(path, "r") as zf:
            return zf.testzip() is None
    except (zipfile.BadZipFile, OSError):
        return False


def get_name_and_url(d):
    if d >= UDIFF_START:
        name = "BhavCopy_NSE_CM_0_0_0_" + d.strftime("%Y%m%d") + "_F_0000.csv.zip"
        url = BASE + "/content/cm/" + name
    else:
        mon = d.strftime("%b").upper()
        name = "cm" + d.strftime("%d") + mon + str(d.year) + "bhav.csv.zip"
        url = BASE + "/content/historical/EQUITIES/" + str(d.year) + "/" + mon + "/" + name
    return name, url


def read_lines(path):
    if not os.path.exists(path):
        return set()
    with open(path) as f:
        return set(line.strip().split()[0] for line in f if line.strip())


def append_line(path, text):
    with open(path, "a") as f:
        f.write(text + "\n")


def rewrite_lines(path, lines):
    with open(path, "w") as f:
        for line in sorted(lines):
            f.write(line + "\n")


def download_one(session, d):
    """Returns ('ok', ''), ('missing', reason), or ('failed', reason)."""
    name, url = get_name_and_url(d)
    save_path = os.path.join(RAW_DIR, name)
    last_reason = "unknown_error"

    for attempt in range(3):
        try:
            r = polite_get(session, url, timeout=30, stream=True)
        except requests.RequestException as e:
            last_reason = f"network_error: {type(e).__name__}: {e}"
            print("  ", last_reason)
            continue

        if r.status_code == 404:
            r.close()
            return "missing", "http_404_not_found"

        if r.status_code == 200:
            tmp_path = save_path + ".part"
            try:
                with open(tmp_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
            finally:
                r.close()

            if is_valid_zip(tmp_path):
                os.replace(tmp_path, save_path)
                return "ok", ""

            # Distinguish HTML error page from corrupt ZIP
            with open(tmp_path, "rb") as f:
                head = f.read(64).lstrip()
            os.remove(tmp_path)
            if head.startswith(b"<") or b"html" in head.lower():
                last_reason = "not_a_zip: received HTML/text error page instead of ZIP"
            else:
                last_reason = "corrupt_zip: failed CRC/testzip validation"
            print("  ", last_reason)
        else:
            r.close()
            last_reason = f"http_error: status {r.status_code}"
            print("  ", last_reason)

    return "failed", last_reason


def download_range(start_date=START, end_date=END, recheck_no_file=False):
    os.makedirs(RAW_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)
    print("Saving raw files to:", RAW_DIR)

    no_file_dates = read_lines(NO_FILE_LOG)
    session = requests.Session()
    session.headers.update(HEADERS)
    try:
        polite_get(session, "https://www.nseindia.com", timeout=30)   # pick up cookies
    except requests.RequestException as e:
        print("WARNING: could not reach NSE homepage for cookies:", e)

    counts = {"ok": 0, "missing": 0, "failed": 0, "skipped": 0, "redownloaded_corrupt": 0}
    fails_in_a_row = 0
    failed_records = []

    d = start_date
    while d <= end_date:
        if d.weekday() >= 5:          # Saturday / Sunday
            d += timedelta(days=1)
            continue

        name, _ = get_name_and_url(d)
        iso = d.isoformat()
        save_path = os.path.join(RAW_DIR, name)

        if os.path.exists(save_path):
            if is_valid_zip(save_path):
                counts["skipped"] += 1
                d += timedelta(days=1)
                continue
            else:
                print(f"{iso} {name} exists but failed CRC check; re-downloading")
                os.remove(save_path)
                counts["redownloaded_corrupt"] += 1

        if (not recheck_no_file) and (iso in no_file_dates):
            counts["skipped"] += 1
            d += timedelta(days=1)
            continue

        print(iso, name)
        result, reason = download_one(session, d)
        counts[result] += 1

        if result == "missing":
            if iso not in no_file_dates:
                no_file_dates.add(iso)
                append_line(NO_FILE_LOG, iso)
            fails_in_a_row = 0
        elif result == "failed":
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            failed_records.append(f"{iso}\t{ts}\t{reason}")
            append_line(FAILED_LOG, f"{iso}\t{ts}\t{reason}")
            fails_in_a_row += 1
        else:
            no_file_dates.discard(iso)
            fails_in_a_row = 0

        if fails_in_a_row >= 10:
            print("10 failures in a row, stopping. NSE may have blocked us.")
            break

        d += timedelta(days=1)

    if recheck_no_file:
        rewrite_lines(NO_FILE_LOG, no_file_dates)

    print("Done:", counts)
    return counts


def main():
    download_range(START, END, recheck_no_file=False)


if __name__ == "__main__":
    main()
