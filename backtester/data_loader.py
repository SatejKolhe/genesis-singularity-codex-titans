"""Contract 1 market data loader and strict validation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import pandas as pd

REQUIRED_COLUMNS = ("date", "ticker", "open", "high", "low", "close", "volume")


@dataclass(frozen=True)
class MarketData:
    """Validated, chronologically ordered OHLCV market data.

    Provides date-bounded history access so strategies can never peek at
    future bars (preventing look-ahead bias by construction).
    """

    df: pd.DataFrame
    dates: tuple[pd.Timestamp, ...]
    tickers: tuple[str, ...]

    def slice_up_to(self, end_date: pd.Timestamp) -> pd.DataFrame:
        """Return a copy of all rows with date <= end_date."""
        return self.df[self.df["date"] <= end_date].copy()

    def bars_on(self, date: pd.Timestamp) -> pd.DataFrame:
        """Return all ticker bars for a single trading date, indexed by ticker."""
        day_df = self.df[self.df["date"] == date]
        return day_df.set_index("ticker")

    def ticker_history(self, ticker: str, end_date: pd.Timestamp) -> pd.DataFrame:
        """Return chronological history for one ticker up to end_date (inclusive)."""
        mask = (self.df["ticker"] == ticker) & (self.df["date"] <= end_date)
        return self.df.loc[mask].copy()


def validate_contract1_dataframe(df: pd.DataFrame) -> MarketData:
    """Validate a Contract 1 OHLCV DataFrame and return a MarketData container."""
    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"Missing required Contract 1 columns: {missing}")

    if df.empty:
        raise ValueError("Market data is empty")

    clean = df.loc[:, list(REQUIRED_COLUMNS)].copy()
    clean["ticker"] = clean["ticker"].astype(str).str.strip()
    if (clean["ticker"] == "").any():
        raise ValueError("Found empty ticker symbol")

    try:
        clean["date"] = pd.to_datetime(clean["date"], format="%Y-%m-%d", errors="raise")
    except Exception as exc:
        raise ValueError("Invalid date format; expected YYYY-MM-DD") from exc

    for col in ("open", "high", "low", "close", "volume"):
        clean[col] = pd.to_numeric(clean[col], errors="raise")

    # Check finite and positive prices, non-negative volume
    price_cols = ["open", "high", "low", "close"]
    if not clean[price_cols].apply(lambda s: s.map(pd.notna) & (s > 0)).all().all():
        bad = clean[~(clean[price_cols] > 0).all(axis=1)].iloc[0]
        raise ValueError(f"Bad price on {bad['date'].strftime('%Y-%m-%d')} for {bad['ticker']}")

    if (clean["volume"] < 0).any() or clean["volume"].isna().any():
        bad = clean[(clean["volume"] < 0) | clean["volume"].isna()].iloc[0]
        raise ValueError(f"Bad volume on {bad['date'].strftime('%Y-%m-%d')} for {bad['ticker']}")

    # Check OHLC consistency: low <= open, close <= high
    bad_ohlc = clean[
        (clean["low"] > clean["open"])
        | (clean["low"] > clean["close"])
        | (clean["open"] > clean["high"])
        | (clean["close"] > clean["high"])
    ]
    if not bad_ohlc.empty:
        row = bad_ohlc.iloc[0]
        raise ValueError(
            f"Inconsistent OHLC on {row['date'].strftime('%Y-%m-%d')} for {row['ticker']}"
        )

    # Check duplicates
    dupes = clean.duplicated(subset=["date", "ticker"], keep=False)
    if dupes.any():
        row = clean[dupes].iloc[0]
        raise ValueError(
            f"Duplicate (date, ticker) row: {row['date'].strftime('%Y-%m-%d')} {row['ticker']}"
        )

    clean = clean.sort_values(["date", "ticker"], kind="mergesort").reset_index(drop=True)
    dates = tuple(pd.DatetimeIndex(clean["date"].unique()).sort_values())
    tickers = tuple(sorted(clean["ticker"].unique().tolist()))

    return MarketData(df=clean, dates=dates, tickers=tickers)


def load_contract1_csv(path: str | Path) -> MarketData:
    """Load and validate a Contract 1 CSV file."""
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Price file not found: {csv_path}")
    df = pd.read_csv(csv_path)
    return validate_contract1_dataframe(df)
