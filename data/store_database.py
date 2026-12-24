import os
import sqlite3

import pandas as pd

import identity_utils as u

DB_FILE = os.path.join(u.PROCESSED_DIR, "singularity_data.db")
ADJUSTED_FILE = os.path.join(u.PROCESSED_DIR, "prices_adjusted.csv")
ACTIONS_FILE = os.path.join(u.MASTER_DIR, "corporate_actions.csv")
LOG_FILE = os.path.join(u.THIS_DIR, "validation_log.csv")


def store_to_sqlite(db_path=DB_FILE):
    """Store clean adjusted prices and reference tables into SQLite with indexes."""
    prices = pd.read_csv(ADJUSTED_FILE, dtype=str).fillna("")
    num_cols = [
        "open", "high", "low", "close", "volume",
        "raw_open", "raw_high", "raw_low", "raw_close", "raw_volume", "cumulative_factor",
    ]
    for col in num_cols:
        prices[col] = pd.to_numeric(prices[col])
    prices["volume"] = prices["volume"].round().astype("int64")
    prices["raw_volume"] = prices["raw_volume"].round().astype("int64")

    tmp_db = db_path + ".part"
    if os.path.exists(tmp_db):
        os.remove(tmp_db)

    conn = sqlite3.connect(tmp_db)
    try:
        with conn:
            prices.to_sql("prices_adjusted", conn, if_exists="replace", index=False)

            conn.execute("CREATE INDEX IF NOT EXISTS idx_prices_date_ticker ON prices_adjusted (date, current_ticker)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_prices_sid_date ON prices_adjusted (security_id, date)")

            # Contract 1 view directly inside SQLite
            conn.execute("DROP VIEW IF EXISTS prices_contract1")
            conn.execute(
                """
                CREATE VIEW prices_contract1 AS
                SELECT
                    date,
                    current_ticker AS ticker,
                    ROUND(open, 4) AS open,
                    ROUND(high, 4) AS high,
                    ROUND(low, 4) AS low,
                    ROUND(close, 4) AS close,
                    CAST(ROUND(volume) AS INTEGER) AS volume
                FROM prices_adjusted
                ORDER BY date, current_ticker
                """
            )

            if os.path.exists(u.MASTER_FILE):
                pd.read_csv(u.MASTER_FILE, dtype=str).fillna("").to_sql(
                    "security_master", conn, if_exists="replace", index=False
                )
            if os.path.exists(ACTIONS_FILE):
                pd.read_csv(ACTIONS_FILE, dtype=str).fillna("").to_sql(
                    "corporate_actions", conn, if_exists="replace", index=False
                )
            if os.path.exists(LOG_FILE):
                pd.read_csv(LOG_FILE, dtype=str).fillna("").to_sql(
                    "validation_log", conn, if_exists="replace", index=False
                )

            # Metadata table recording build timestamp (Section 10: record the date dataset was built)
            meta = pd.DataFrame([
                {"key": "built_on", "value": str(pd.Timestamp.today().date())},
                {"key": "rows", "value": str(len(prices))},
                {"key": "tickers", "value": str(prices["current_ticker"].nunique())},
                {"key": "date_min", "value": str(prices["date"].min())},
                {"key": "date_max", "value": str(prices["date"].max())},
            ])
            meta.to_sql("pipeline_metadata", conn, if_exists="replace", index=False)
    finally:
        conn.close()

    os.replace(tmp_db, db_path)
    size_mb = os.path.getsize(db_path) / (1024 * 1024)
    print(f"SQLite DB saved : {db_path} ({size_mb:.2f} MB)")
    print(f"Rows stored     : {len(prices)}")
    print(f"Tickers         : {prices['current_ticker'].nunique()}")
    return db_path


def main():
    store_to_sqlite()


if __name__ == "__main__":
    main()
