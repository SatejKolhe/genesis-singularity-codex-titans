import os
import zipfile

# all folders are next to this script, i.e. inside data/
THIS_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(THIS_DIR, "raw")
OUT_DIR = os.path.join(THIS_DIR, "extracted")
LOG_DIR = os.path.join(THIS_DIR, "logs")
EXTRACT_LOG = os.path.join(LOG_DIR, "extract_problems.txt")


def log_problem(text):
    print("   PROBLEM:", text)
    with open(EXTRACT_LOG, "a") as f:
        f.write(text + "\n")


def extract_one(zip_name):
    """Returns 'ok', 'skipped' or 'problem'."""
    zip_path = os.path.join(RAW_DIR, zip_name)

    # the zip is only opened for reading, never changed
    try:
        z = zipfile.ZipFile(zip_path, "r")
    except zipfile.BadZipFile:
        log_problem(zip_name + ": not a valid zip")
        return "problem"

    with z:
        csv_files = [n for n in z.namelist() if n.lower().endswith(".csv")]

        if len(csv_files) != 1:
            log_problem(zip_name + ": expected 1 csv inside, found " + str(len(csv_files)))
            return "problem"

        inside_name = csv_files[0]
        out_name = os.path.basename(inside_name)      # ignore any folder inside the zip
        out_path = os.path.join(OUT_DIR, out_name)

        info = z.getinfo(inside_name)

        # already extracted with the right size -> skip
        if os.path.exists(out_path) and os.path.getsize(out_path) == info.file_size:
            return "skipped"

        tmp_path = out_path + ".part"
        with z.open(inside_name) as src, open(tmp_path, "wb") as dst:
            dst.write(src.read())

        if os.path.getsize(tmp_path) != info.file_size:
            os.remove(tmp_path)
            log_problem(zip_name + ": extracted size does not match")
            return "problem"

        os.replace(tmp_path, out_path)
        return "ok"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)
    print("Reading zips from:", RAW_DIR)
    print("Writing csvs to  :", OUT_DIR)

    zip_names = sorted(f for f in os.listdir(RAW_DIR) if f.endswith(".zip"))
    counts = {"ok": 0, "skipped": 0, "problem": 0}

    for i, name in enumerate(zip_names, start=1):
        result = extract_one(name)
        counts[result] += 1
        if i % 100 == 0:
            print(i, "of", len(zip_names), "done")

    print("Zips found:", len(zip_names))
    print("Done:", counts)


if __name__ == "__main__":
    main()