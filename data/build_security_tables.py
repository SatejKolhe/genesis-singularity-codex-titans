import os

import pandas as pd

import identity_utils as u

MAX_GAP_DAYS = 10     # a verified date may be at most this far from what the data shows

problems = []         # (log name, text): must be fixed, the script stops
notes = []            # (log name, text): information, the script goes on


def read_ticker_events(review):
    """VERIFIED rows of ticker_change_review.csv, checked for completeness."""
    events = []
    if len(review) == 0:
        return events
    for _, r in review.iterrows():
        if r["verification_status"].upper() != "VERIFIED":
            continue
        label = r["old_ticker"] + " -> " + r["new_ticker"]
        needed = ["old_ticker", "new_ticker", "verified_effective_date", "circular_reference", "circular_url"]
        missing = [c for c in needed if r[c] == ""]
        if missing:
            problems.append(("ticker", label + ": marked VERIFIED but these are empty: " + ", ".join(missing)))
            continue
        date = pd.to_datetime(r["verified_effective_date"], errors="coerce")
        source_date = pd.to_datetime(r["source_effective_date"], errors="coerce")
        if pd.isna(date):
            problems.append(("ticker", label + ": verified_effective_date is not a valid date"))
            continue
        if date != source_date and r["notes"] == "":
            problems.append(("ticker", label + ": verified date differs from the NSE file date, explain it in notes"))
            continue
        events.append({"label": label, "old": r["old_ticker"], "new": r["new_ticker"], "date": date})
    return events


def read_isin_events(review):
    """VERIFIED rows of isin_change_review.csv, split into SAME_SECURITY and NEW_SECURITY."""
    same, new = [], []
    if len(review) == 0:
        return same, new
    for _, r in review.iterrows():
        if r["verification_status"].upper() != "VERIFIED":
            continue
        label = r["ticker"] + ": " + r["old_isin"] + " -> " + r["new_isin"]
        needed = ["ticker", "old_isin", "new_isin", "effective_date", "circular_reference", "circular_url"]
        missing = [c for c in needed if r[c] == ""]
        if missing:
            problems.append(("isin", label + ": marked VERIFIED but these are empty: " + ", ".join(missing)))
            continue
        status = r["continuity_status"].upper()
        if status not in ("SAME_SECURITY", "NEW_SECURITY"):
            problems.append(("isin", label + ": VERIFIED needs continuity_status SAME_SECURITY or NEW_SECURITY"))
            continue
        date = pd.to_datetime(r["effective_date"], errors="coerce")
        if pd.isna(date):
            problems.append(("isin", label + ": effective_date is not a valid date"))
            continue
        event = {"label": label, "ticker": r["ticker"], "old_isin": r["old_isin"],
                 "new_isin": r["new_isin"], "date": date}
        if status == "SAME_SECURITY":
            same.append(event)
        else:
            new.append(event)
    return same, new


def write_logs_and_stop_if_needed():
    for name, path in [("ticker", u.TICKER_LOG), ("isin", u.ISIN_LOG), ("security", u.SECURITY_LOG)]:
        lines = ["PROBLEM: " + t for n, t in problems if n == name]
        lines += ["NOTE: " + t for n, t in notes if n == name]
        if lines:
            with open(path, "w") as f:
                f.write("\n".join(lines) + "\n")
    if problems:
        print()
        print("STOPPED. Fix these in the review files, then run again:")
        for name, text in problems:
            print("  [" + name + "]", text)
        raise SystemExit(1)


def main():
    u.make_folders()
    for path in [u.TICKER_LOG, u.ISIN_LOG, u.SECURITY_LOG]:
        if os.path.exists(path):
            os.remove(path)

    combos, data_start, data_end = u.load_combos()
    names = u.load_company_names()

    ticker_review = u.read_review(u.TICKER_REVIEW_FILE)
    isin_review = u.read_review(u.ISIN_REVIEW_FILE)
    ticker_events = read_ticker_events(ticker_review)
    same_events, new_events = read_isin_events(isin_review)
    write_logs_and_stop_if_needed()

    # ---------- 1. join segments, only where verified evidence says so ----------
    edges = {}          # earlier segment -> (later segment, effective date)
    has_incoming = {}   # later segment -> earlier segment

    def add_edge(a, b, date, label, log_name):
        last_a = combos.at[a, "last_date"]
        first_b = combos.at[b, "first_date"]
        if a in edges or b in has_incoming:
            problems.append((log_name, label + ": conflicts with another verified event on the same record"))
        elif not (last_a < date <= first_b):
            problems.append((log_name, label + ": verified date " + str(date.date()) + " does not fit the data (old ends "
                             + str(last_a.date()) + ", new starts " + str(first_b.date()) + ")"))
        elif (date - last_a).days > MAX_GAP_DAYS or (first_b - date).days > MAX_GAP_DAYS:
            problems.append((log_name, label + ": verified date is more than " + str(MAX_GAP_DAYS) + " days from the data"))
        else:
            edges[a] = (b, date)
            has_incoming[b] = a

    used_isin_events = set()

    for e in ticker_events:
        a = u.find_old_side(combos, e["old"], e["date"])
        b = u.find_new_side(combos, e["new"], e["date"])
        if a is None or b is None:
            notes.append(("ticker", e["label"] + ": no data on one side of " + str(e["date"].date()) + ", nothing to join"))
            continue
        if a["isin"] == b["isin"]:
            add_edge(a.name, b.name, e["date"], e["label"], "ticker")
            continue
        # ticker and ISIN both changed: needs a verified SAME_SECURITY ISIN row with the same date
        match = [i for i, x in enumerate(same_events)
                 if x["old_isin"] == a["isin"] and x["new_isin"] == b["isin"] and x["date"] == e["date"]]
        if match:
            add_edge(a.name, b.name, e["date"], e["label"], "ticker")
            used_isin_events.add(match[0])
        else:
            notes.append(("ticker", e["label"] + ": the ISIN also changed (" + a["isin"] + " -> " + b["isin"]
                          + ") and there is no verified SAME_SECURITY ISIN row with the same date. NOT joined."))

    for i, x in enumerate(same_events):
        if i in used_isin_events:
            continue
        a = u.find_old_side(combos, x["ticker"], x["date"], x["old_isin"])
        b = u.find_new_side(combos, x["ticker"], x["date"], x["new_isin"])
        if a is None or b is None:
            notes.append(("isin", x["label"] + ": not found in the data around " + str(x["date"].date()) + ", nothing to join"))
            continue
        add_edge(a.name, b.name, x["date"], x["label"], "isin")

    write_logs_and_stop_if_needed()

    # ---------- 2. build the chains (one chain = one security) ----------
    chains = []
    for start in combos.index:
        if start in has_incoming:
            continue
        chain = [start]
        while chain[-1] in edges:
            chain.append(edges[chain[-1]][0])
        chains.append(chain)
    chains.sort(key=lambda c: (combos.at[c[0], "first_date"], combos.at[c[0], "ticker"], combos.at[c[0], "isin"]))

    # ---------- 3. give each chain a security_id (reuse old ids so they stay stable) ----------
    existing = {}
    if os.path.exists(u.IDENTIFIER_FILE):
        old_ids = pd.read_csv(u.IDENTIFIER_FILE, dtype=str)
        for _, r in old_ids.iterrows():
            existing[(r["ticker"], r["isin"])] = r["security_id"]
    next_number = 1
    if existing:
        next_number = max(int(s[3:]) for s in existing.values()) + 1

    verified_new = set((x["ticker"], x["new_isin"]) for x in new_events)
    master_rows = []
    identifier_rows = []
    assigned = set()

    for chain in chains:
        keys = [(combos.at[i, "ticker"], combos.at[i, "isin"]) for i in chain]
        old_found = sorted(set(existing[k] for k in keys if k in existing))
        security_id = old_found[0] if old_found else None
        if security_id is None or security_id in assigned:
            security_id = "SEC%04d" % next_number
            next_number += 1
        if len(old_found) > 1:
            notes.append(("security", "ids " + ", ".join(old_found) + " were merged into " + security_id
                          + " because of newly verified events"))
        assigned.add(security_id)

        last_seg = chain[-1]
        if len(chain) > 1 or keys[0] in verified_new:
            status = "VERIFIED"
        else:
            status = "OBSERVED"      # seen in the Bhavcopy, no verified event involves it
        master_rows.append({
            "security_id": security_id,
            "company_name": names.get(combos.at[last_seg, "ticker"], ""),
            "identity_status": status,
            "current_ticker": combos.at[last_seg, "ticker"],
            "current_isin": combos.at[last_seg, "isin"],
        })

        for pos, i in enumerate(chain):
            if pos == 0:
                valid_from = combos.at[i, "first_date"]
            else:
                valid_from = edges[chain[pos - 1]][1]
            if pos == len(chain) - 1:
                last_date = combos.at[i, "last_date"]
                valid_to = None if last_date == data_end else last_date
            else:
                valid_to = edges[i][1] - pd.Timedelta(days=1)
            identifier_rows.append({
                "security_id": security_id,
                "ticker": combos.at[i, "ticker"],
                "isin": combos.at[i, "isin"],
                "valid_from": valid_from,
                "valid_to": valid_to,
            })

    master = pd.DataFrame(master_rows)
    identifiers = pd.DataFrame(identifier_rows)

    # ---------- 4. validate ----------
    if len(identifiers) != len(combos):
        problems.append(("security", "identifier rows (" + str(len(identifiers)) + ") do not match ticker/ISIN combinations ("
                         + str(len(combos)) + ")"))
    for security_id, g in identifiers.groupby("security_id"):
        g = g.sort_values("valid_from").reset_index(drop=True)
        for i in range(len(g)):
            if pd.notna(g.at[i, "valid_to"]) and g.at[i, "valid_from"] > g.at[i, "valid_to"]:
                problems.append(("security", security_id + ": valid_from is after valid_to"))
            if i > 0:
                previous_to = g.at[i - 1, "valid_to"]
                if pd.isna(previous_to) or previous_to >= g.at[i, "valid_from"]:
                    problems.append(("security", security_id + ": validity periods overlap"))
    if master["security_id"].duplicated().any():
        problems.append(("security", "duplicate security_id in security_master"))
    write_logs_and_stop_if_needed()

    # ---------- 5. save ----------
    master.to_csv(u.MASTER_FILE, index=False)
    identifiers.to_csv(u.IDENTIFIER_FILE, index=False, date_format="%Y-%m-%d")
    write_logs_and_stop_if_needed()    # writes the notes to the log files

    # ---------- 6. summary ----------
    print("Securities               :", len(master))
    print("   VERIFIED              :", (master["identity_status"] == "VERIFIED").sum())
    print("   OBSERVED              :", (master["identity_status"] == "OBSERVED").sum())
    print("Ticker/ISIN records      :", len(identifiers))
    print()
    print("Joined securities (history under more than one ticker or ISIN):")
    for chain in chains:
        if len(chain) > 1:
            sid = identifiers[(identifiers["ticker"] == combos.at[chain[0], "ticker"]) &
                              (identifiers["isin"] == combos.at[chain[0], "isin"])]["security_id"].iloc[0]
            path = " -> ".join(combos.at[i, "ticker"] + " (" + combos.at[i, "isin"] + ")" for i in chain)
            print("  ", sid, path)
    print()
    t_left = ticker_review[ticker_review["verification_status"].str.upper() != "VERIFIED"] if len(ticker_review) else ticker_review
    i_left = isin_review[isin_review["verification_status"].str.upper() != "VERIFIED"] if len(isin_review) else isin_review
    t_universe = (t_left["in_universe"] == "Y").sum() if len(t_left) else 0
    i_universe = (i_left["in_universe"] == "Y").sum() if len(i_left) else 0
    print("Still UNVERIFIED         : ticker rows", len(t_left), "(universe:", t_universe, ")",
          ", ISIN rows", len(i_left), "(universe:", i_universe, ")")
    print("Notes written to         :", u.LOG_DIR)


if __name__ == "__main__":
    main()