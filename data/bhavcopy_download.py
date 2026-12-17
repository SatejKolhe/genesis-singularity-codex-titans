import os
import time
import zipfile
from datetime import date, timedelta

import requests

# folders are created next to this script, i.e. inside data/
THIS_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(THIS_DIR, "raw")
LOG_DIR = os.path.join(THIS_DIR, "logs")
NO_FILE_LOG = os.path.join(LOG_DIR, "no_file.txt")   # holidays (404)
FAILED_LOG = os.path.join(LOG_DIR, "failed.txt")     # real errors

BASE = "https://nsearchives.nseindia.com"

START = date(2021, 12, 1)
END = date.today()
UDIFF_START = date(2024, 7, 8)   # old format stops, UDiFF starts

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://www.nseindia.com/all-reports",
}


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
        return set(line.strip() for line in f if line.strip())


def append_line(path, text):
    with open(path, "a") as f:
        f.write(text + "\n")


def download_one(session, d):
    """Returns 'ok', 'missing' or 'failed'."""
    name, url = get_name_and_url(d)
    save_path = os.path.join(RAW_DIR, name)

    for attempt in range(3):
        try:
            r = session.get(url, timeout=30)
        except requests.RequestException as e:
            print("   error:", e)
            time.sleep(5)
            continue

        if r.status_code == 404:
            return "missing"          # holiday / no trading that day

        if r.status_code == 200:
            tmp_path = save_path + ".part"
            with open(tmp_path, "wb") as f:
                f.write(r.content)
            if zipfile.is_zipfile(tmp_path):
                os.replace(tmp_path, save_path)
                return "ok"
            os.remove(tmp_path)       # not a real zip (probably an error page)
            print("   got a file that is not a zip")
        else:
            print("   status code", r.status_code)

        time.sleep(1.5)

    return "failed"


def main():
    os.makedirs(RAW_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)
    print("Saving raw files to:", RAW_DIR)

    no_file_dates = read_lines(NO_FILE_LOG)
    session = requests.Session()
    session.headers.update(HEADERS)
    session.get("https://www.nseindia.com", timeout=30)   # pick up cookies

    counts = {"ok": 0, "missing": 0, "failed": 0, "skipped": 0}
    fails_in_a_row = 0

    d = START
    while d <= END:
        if d.weekday() >= 5:          # Saturday / Sunday
            d += timedelta(days=1)
            continue

        name, _ = get_name_and_url(d)
        iso = d.isoformat()

        if os.path.exists(os.path.join(RAW_DIR, name)) or iso in no_file_dates:
            counts["skipped"] += 1
            d += timedelta(days=1)
            continue

        print(iso, name)
        result = download_one(session, d)
        counts[result] += 1

        if result == "missing":
            append_line(NO_FILE_LOG, iso)
            fails_in_a_row = 0
        elif result == "failed":
            append_line(FAILED_LOG, iso)
            fails_in_a_row += 1
        else:
            fails_in_a_row = 0

        if fails_in_a_row >= 10:
            print("10 failures in a row, stopping. NSE may have blocked us.")
            break

        time.sleep(1.5)               # be polite, one request at a time
        d += timedelta(days=1)

    print("Done:", counts)


if __name__ == "__main__":
    main()