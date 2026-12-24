import glob
import os
import re

import pandas as pd

import identity_utils as u

SOURCE_DIR = os.path.join(u.RAW_DIR, "corporate_action_sources")
UNIVERSE_PRICES = os.path.join(u.PROCESSED_DIR, "prices_universe.csv")
REVIEW_FILE = os.path.join(u.REVIEW_DIR, "corporate_action_review.csv")
IGNORED_FILE = os.path.join(u.REVIEW_DIR, "corporate_actions_ignored.csv")
UNEXPLAINED_FILE = os.path.join(u.REVIEW_DIR, "unexplained_big_moves.csv")
ACTIONS_FILE = os.path.join(u.MASTER_DIR, "corporate_actions.csv")

TOLERANCE = 0.15     # the price ratio in our data may differ this much from the parsed factor
BIG_MOVE = 0.20      # daily moves above 20 percent are checked against the corporate actions
NUMBER = r"([0-9]+(?:\.[0-9]+)?)"

ADJUSTING = ["SPLIT", "BONUS", "CONSOLIDATION", "SPLIT+BONUS", "DEMERGER_OR_SCHEME"]
REVIEW_COLUMNS = ["security_id", "symbol", "current_ticker", "company_name", "ex_date", "purpose",
                  "category", "parsed_factor", "observed_ratio", "data_check", "auto_status",
                  "auto_note", "source_file", "decision", "final_factor", "notes"]


def to_date(text):
    text = text.strip()
    if text in ("", "-"):
        return pd.NaT
    date = pd.to_datetime(text, format="%d-%b-%Y", errors="coerce")
    if pd.isna(date):
        date = pd.to_datetime(text, dayfirst=True, errors="coerce")
    return date


def read_sources():
    files = sorted(glob.glob(os.path.join(SOURCE_DIR, "*.csv")))
    if len(files) == 0:
        print("No csv file found in", SOURCE_DIR)
        raise SystemExit(1)

    tables = []
    for path in files:
        df = pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")
        df.columns = [re.sub(r"[^A-Z0-9]+", "_", c.upper()).strip("_") for c in df.columns]
        df["source_file"] = os.path.basename(path)
        tables.append(df)
    data = pd.concat(tables, ignore_index=True).fillna("")

    wanted = {"symbol": ["SYMBOL"],
              "purpose": ["PURPOSE", "SUBJECT"],
              "ex_date": ["EX_DATE", "EXDATE"],
              "company_name": ["COMPANY_NAME", "COMPANY", "NAME_OF_THE_COMPANY"]}
    rename = {}
    for new_name, options in wanted.items():
        found = [c for c in options if c in data.columns]
        if found:
            rename[found[0]] = new_name
        elif new_name != "company_name":
            print("Cannot find the", new_name, "column. Columns in the file:", list(data.columns))
            raise SystemExit(1)
    data = data.rename(columns=rename)
    if "company_name" not in data.columns:
        data["company_name"] = ""

    for col in ["symbol", "purpose", "ex_date", "company_name"]:
        data[col] = data[col].str.strip()
    data["ex_date"] = pd.to_datetime(data["ex_date"].apply(to_date))
    return data


# ---------- reading the purpose text ----------
def split_factor(text):
    """'From Rs 10/- To Re 1/-' -> 10. Old face value divided by new face value."""
    m = re.search(r"from\s*(?:rs|re|inr)?\.?\s*" + NUMBER, text, re.I)
    if not m:
        return None
    n = re.search(r"\bto\s*(?:rs|re|inr)?\.?\s*" + NUMBER, text[m.end():], re.I)
    if not n:
        return None
    old, new = float(m.group(1)), float(n.group(1))
    if new == 0:
        return None
    return old / new


def bonus_factor(text):
    """'Bonus 1:1' -> 2.  a new shares for every b held -> (a + b) / b."""
    m = re.search(r"(\d+)\s*:\s*(\d+)", text)
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    if b == 0:
        return None
    return (a + b) / b


def read_purpose(text):
    """Returns (category, factor). Factor is None when it cannot be read."""
    t = text.lower()
    has_split = re.search(r"split|sub[- ]?division", t) is not None
    has_bonus = "bonus" in t

    if re.search(r"\b(demerger|de-merger|merger|amalgamation|spin[- ]?off)\b|scheme of arrangement|capital reduction|reduction of capital", t):
        return "DEMERGER_OR_SCHEME", None
    if "consolidation" in t or "reverse" in t:
        return "CONSOLIDATION", split_factor(text)
    if has_split and has_bonus:
        s, b = split_factor(text), bonus_factor(text)
        return "SPLIT+BONUS", (s * b if s and b else None)
    if has_split:
        return "SPLIT", split_factor(text)
    if has_bonus:
        return "BONUS", bonus_factor(text)
    if "rights" in t:
        return "RIGHTS", None
    if "buyback" in t or "buy back" in t or "buy-back" in t:
        return "BUYBACK", None
    if "dividend" in t or "distribution" in t:
        return "DIVIDEND", None
    return "OTHER", None


def observed_ratio(series, ex_date):
    """Close before the ex-date divided by the close on the ex-date (or the next trading day)."""
    before = series[series["date"] < ex_date]
    after = series[series["date"] >= ex_date]
    if len(before) == 0 or len(after) == 0:
        return None
    first_after = after.iloc[0]
    if (first_after["date"] - ex_date).days > 5:
        return None
    return before.iloc[-1]["close"] / first_after["close"]


def main():
    u.make_folders()
    actions = read_sources()
    print("Rows in the source files :", len(actions))
    print("Ex-dates in the files    :", actions["ex_date"].min().date(), "to", actions["ex_date"].max().date())

    # ---------- the universe: prices, identity tables ----------
    prices = pd.read_csv(UNIVERSE_PRICES, usecols=["date", "security_id", "current_ticker", "close"], dtype=str)
    prices["date"] = pd.to_datetime(prices["date"])
    prices["close"] = prices["close"].astype(float)
    series = {sid: g.sort_values("date").reset_index(drop=True) for sid, g in prices.groupby("security_id")}
    current_ticker = prices.drop_duplicates("security_id").set_index("security_id")["current_ticker"]
    data_start, data_end = prices["date"].min(), prices["date"].max()
    if actions["ex_date"].min() > data_start + pd.Timedelta(days=30) or actions["ex_date"].max() < data_end - pd.Timedelta(days=30):
        print("WARNING: the source files do not cover the whole data window", data_start.date(), "to", data_end.date())

    ids = pd.read_csv(u.IDENTIFIER_FILE, dtype=str)
    ids = ids[ids["security_id"].isin(list(series))].copy()
    ids["valid_from"] = pd.to_datetime(ids["valid_from"])
    ids["valid_to"] = pd.to_datetime(ids["valid_to"], errors="coerce")

    # ---------- keep only actions of our securities ----------
    skipped = {"symbol not in the universe": 0, "no ex-date": 0, "ex-date outside the data of that security": 0}
    ambiguous = []
    rows = []
    ignored = []

    mine = actions[actions["symbol"].isin(ids["ticker"])]
    skipped["symbol not in the universe"] = len(actions) - len(mine)

    for _, a in mine.iterrows():
        ex = a["ex_date"]
        if pd.isna(ex):
            skipped["no ex-date"] += 1
            continue

        candidates = ids[ids["ticker"] == a["symbol"]]
        valid = candidates[(candidates["valid_from"] <= ex) & (candidates["valid_to"].isna() | (candidates["valid_to"] >= ex))]
        sids = valid["security_id"].unique()
        note = ""
        if len(sids) != 1:
            sids = candidates["security_id"].unique()
            note = "symbol was not valid on the ex-date, matched by symbol only"
        if len(sids) != 1:
            ambiguous.append(a["symbol"] + " " + str(ex.date()))
            continue
        sid = sids[0]

        if ex < series[sid]["date"].min() or ex > series[sid]["date"].max():
            skipped["ex-date outside the data of that security"] += 1
            continue

        category, factor = read_purpose(a["purpose"])
        row = {"security_id": sid, "symbol": a["symbol"], "current_ticker": current_ticker[sid],
               "company_name": a["company_name"], "ex_date": ex.strftime("%Y-%m-%d"), "purpose": a["purpose"],
               "category": category, "parsed_factor": factor, "source_file": a["source_file"], "note": note}
        if category in ADJUSTING:
            rows.append(row)
        else:
            ignored.append(row)

    review = pd.DataFrame(rows)
    if len(review) == 0:
        review = pd.DataFrame(columns=REVIEW_COLUMNS + ["note"])

    # the same event can appear twice (several files or series): keep one
    review = review.drop_duplicates(subset=["security_id", "ex_date", "category", "parsed_factor"]).reset_index(drop=True)
    review["parsed_factor"] = pd.to_numeric(review["parsed_factor"]).round(6)

    # ---------- check every row against our own prices ----------
    ratios, checks, statuses, auto_notes = [], [], [], []
    for _, r in review.iterrows():
        ex = pd.Timestamp(r["ex_date"])
        ratio = observed_ratio(series[r["security_id"]], ex)
        notes = [r["note"]] if r["note"] else []

        same_day = review[(review["security_id"] == r["security_id"]) & (review["ex_date"] == r["ex_date"])]
        same_event = same_day[same_day["category"] == r["category"]]
        adjusting_day = same_day[same_day["category"] != "DEMERGER_OR_SCHEME"]

        if r["category"] == "DEMERGER_OR_SCHEME":
            check = "n/a"
            notes.append("demerger, merger or scheme: no simple factor, decide by hand")
        elif pd.isna(r["parsed_factor"]):
            check = "n/a"
            notes.append("could not read the ratio from the purpose text")
        elif r["category"] == "SPLIT+BONUS":
            check = "n/a"
            notes.append("split and bonus in one row, confirm by hand")
        elif len(same_event) > 1:
            check = "n/a"
            notes.append("two different factors for the same event")
        elif ratio is None:
            check = "NO_DATA"
            notes.append("no price before or within 5 days after the ex-date")
        elif adjusting_day["parsed_factor"].isna().any():
            check = "n/a"
            notes.append("another action on the same day could not be read")
        else:
            expected = adjusting_day["parsed_factor"].prod()
            if abs(ratio / expected - 1) <= TOLERANCE:
                check = "MATCH"
            else:
                check = "MISMATCH"
                notes.append("price ratio in the data is " + str(round(ratio, 3)) + ", expected about " + str(round(expected, 3)))

        ratios.append(None if ratio is None else round(ratio, 3))
        checks.append(check)
        statuses.append("ACCEPTED_AUTO" if check == "MATCH" and not notes else "NEEDS_REVIEW")
        auto_notes.append("; ".join(notes))

    review["observed_ratio"] = ratios
    review["data_check"] = checks
    review["auto_status"] = statuses
    review["auto_note"] = auto_notes

    # ---------- keep the manual decisions from earlier runs ----------
    for col in ["decision", "final_factor", "notes"]:
        review[col] = ""
    old = u.read_review(REVIEW_FILE)
    if len(old) > 0:
        old["key"] = old["security_id"] + "|" + old["ex_date"] + "|" + old["purpose"]
        old = old.drop_duplicates("key").set_index("key")
        review["key"] = review["security_id"] + "|" + review["ex_date"] + "|" + review["purpose"]
        for col in ["decision", "final_factor", "notes"]:
            review[col] = review["key"].map(old[col]).fillna("")
        review = review.drop(columns=["key"])

    review = review.sort_values(["auto_status", "security_id", "ex_date"], ascending=[False, True, True])
    review[REVIEW_COLUMNS].to_csv(REVIEW_FILE, index=False)
    pd.DataFrame(ignored).to_csv(IGNORED_FILE, index=False)

    # ---------- build corporate_actions.csv from accepted rows ----------
    accepted, pending, problems = [], 0, []
    for _, r in review.iterrows():
        decision = r["decision"].upper()
        label = r["current_ticker"] + " " + r["ex_date"]
        if decision not in ("", "ACCEPT", "REJECT"):
            problems.append(label + ": decision must be ACCEPT or REJECT")
            continue
        if decision == "REJECT":
            continue
        if r["auto_status"] == "ACCEPTED_AUTO" or decision == "ACCEPT":
            text = r["final_factor"] if r["final_factor"] != "" else r["parsed_factor"]
            factor = pd.to_numeric(text, errors="coerce")
            if pd.isna(factor) or factor <= 0:
                problems.append(label + ": no usable factor, fill final_factor")
                continue
            source = "NSE corporate actions file " + r["source_file"] + ": " + r["purpose"]
            if decision == "ACCEPT":
                source += " | accepted after manual review"
            accepted.append({"security_id": r["security_id"], "action_type": r["category"],
                             "ex_date": r["ex_date"], "adjustment_factor": round(float(factor), 6),
                             "source_reference": source})
        else:
            pending += 1

    if problems:
        print("STOPPED. Fix these rows in", REVIEW_FILE)
        for p in problems:
            print("  ", p)
        raise SystemExit(1)

    pd.DataFrame(accepted, columns=["security_id", "action_type", "ex_date", "adjustment_factor",
                                    "source_reference"]).to_csv(ACTIONS_FILE, index=False)

    # ---------- price moves that no corporate action explains ----------
    unexplained = []
    for sid, g in series.items():
        g = g.copy()
        g["prev_date"] = g["date"].shift(1)
        g["prev_close"] = g["close"].shift(1)
        g["change"] = g["close"] / g["prev_close"] - 1
        event_dates = [pd.Timestamp(d) for d in review[review["security_id"] == sid]["ex_date"]]
        for _, m in g[g["change"].abs() > BIG_MOVE].iterrows():
            if not any(ex <= m["date"] <= ex + pd.Timedelta(days=5) for ex in event_dates):
                unexplained.append({"security_id": sid, "current_ticker": current_ticker[sid],
                                    "prev_date": m["prev_date"].strftime("%Y-%m-%d"),
                                    "date": m["date"].strftime("%Y-%m-%d"),
                                    "prev_close": m["prev_close"], "close": m["close"],
                                    "change_percent": round(m["change"] * 100, 1),
                                    "ratio_prev_to_now": round(m["prev_close"] / m["close"], 3)})
    pd.DataFrame(unexplained).to_csv(UNEXPLAINED_FILE, index=False)

    # ---------- summary ----------
    print()
    print("Skipped rows:")
    for reason, count in skipped.items():
        print("   ", reason, ":", count)
    if ambiguous:
        print("    symbol matches several securities (look at these by hand):", ambiguous)
    print()
    print("Actions of our 50 securities")
    print("   splits, bonuses, consolidations, demergers/schemes:", len(review))
    print("   accepted automatically (data confirms the factor) :", (review["auto_status"] == "ACCEPTED_AUTO").sum())
    print("   need your decision                                :", (review["auto_status"] == "NEEDS_REVIEW").sum())
    print("   still undecided                                   :", pending)
    print("   ignored (dividends, rights, buybacks, other)      :", len(ignored))
    if len(ignored) > 0:
        print(pd.DataFrame(ignored)["category"].value_counts().to_string())
    print()
    print("Written to corporate_actions.csv :", len(accepted), "rows")
    print("Big moves with no action nearby   :", len(unexplained))
    print("Files:", REVIEW_FILE, UNEXPLAINED_FILE, ACTIONS_FILE, sep="\n   ")


if __name__ == "__main__":
    main()