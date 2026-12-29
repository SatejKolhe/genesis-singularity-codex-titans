"""Strategy interface and built-in reference strategies."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING
import pandas as pd

if TYPE_CHECKING:
    from .engine import PortfolioSnapshot


class Strategy(ABC):
    """Base class for daily close-to-next-open trading strategies.

    At the close of day ``t``, ``decide_targets`` receives only market data
    up to and including ``t``. Returned target share counts are queued for
    execution at day ``t + 1``'s open.
    """

    @abstractmethod
    def decide_targets(
        self,
        date: pd.Timestamp,
        day_index: int,
        history: pd.DataFrame,
        portfolio: PortfolioSnapshot,
    ) -> dict[str, int]:
        """Return target share counts ``{ticker: shares}`` for next open."""


class FixedScheduleStrategy(Strategy):
    """Executes pre-scheduled target share counts on specific 1-based day indices.

    Useful for deterministic accounting checks (e.g., Rule A from Backtesting 101:
    buy at day 2 open -> target set at day 1 close; sell at day 5 open -> target
    set at day 4 close).
    """

    def __init__(self, schedule_by_close_day: dict[int, dict[str, int]]) -> None:
        self.schedule = schedule_by_close_day

    def decide_targets(
        self,
        date: pd.Timestamp,
        day_index: int,
        history: pd.DataFrame,
        portfolio: PortfolioSnapshot,
    ) -> dict[str, int]:
        if day_index in self.schedule:
            return dict(self.schedule[day_index])
        return dict(portfolio.positions)


class BuyAndHoldStrategy(Strategy):
    """Benchmark strategy: allocate equal cash to specified tickers at earliest open."""

    def __init__(self, tickers: list[str] | None = None, shares_per_ticker: int | None = None) -> None:
        self.tickers = tickers
        self.shares_per_ticker = shares_per_ticker

    def decide_targets(
        self,
        date: pd.Timestamp,
        day_index: int,
        history: pd.DataFrame,
        portfolio: PortfolioSnapshot,
    ) -> dict[str, int]:
        if day_index > 1:
            return dict(portfolio.positions)

        day_rows = history[history["date"] == date]
        universe = self.tickers if self.tickers is not None else sorted(day_rows["ticker"].unique())
        if not universe:
            return {}

        if self.shares_per_ticker is not None:
            return {t: self.shares_per_ticker for t in universe}

        budget_per_ticker = portfolio.cash / len(universe)
        closes = day_rows.set_index("ticker")["close"].to_dict()
        targets: dict[str, int] = {}
        for ticker in universe:
            price = closes.get(ticker)
            if price and price > 0:
                targets[ticker] = int(budget_per_ticker // (price * 1.005))
        return targets


class MovingAverageCrossStrategy(Strategy):
    """Generalized Rule B: own ``shares`` when close > N-day simple moving average."""

    def __init__(self, ticker: str, window: int = 3, shares: int = 5) -> None:
        if window < 1:
            raise ValueError("window must be >= 1")
        if shares < 0:
            raise ValueError("shares must be >= 0")
        self.ticker = ticker
        self.window = window
        self.shares = shares

    def decide_targets(
        self,
        date: pd.Timestamp,
        day_index: int,
        history: pd.DataFrame,
        portfolio: PortfolioSnapshot,
    ) -> dict[str, int]:
        closes = history.loc[history["ticker"] == self.ticker, "close"]
        if len(closes) < self.window:
            return {self.ticker: 0}

        sma = float(closes.iloc[-self.window :].mean())
        latest_close = float(closes.iloc[-1])
        target = self.shares if latest_close > sma else 0
        return {self.ticker: target}


class EqualWeightMomentumStrategy(Strategy):
    """Multi-stock momentum strategy: hold top-K tickers by trailing return."""

    def __init__(
        self,
        lookback: int = 20,
        top_k: int = 5,
        rebalance_every: int = 5,
        cash_buffer: float = 0.02,
    ) -> None:
        if lookback < 1 or top_k < 1 or rebalance_every < 1:
            raise ValueError("lookback, top_k, and rebalance_every must be >= 1")
        self.lookback = lookback
        self.top_k = top_k
        self.rebalance_every = rebalance_every
        self.cash_buffer = cash_buffer

    def decide_targets(
        self,
        date: pd.Timestamp,
        day_index: int,
        history: pd.DataFrame,
        portfolio: PortfolioSnapshot,
    ) -> dict[str, int]:
        if day_index <= self.lookback or (day_index - 1) % self.rebalance_every != 0:
            return dict(portfolio.positions)

        pivot = history.pivot(index="date", columns="ticker", values="close").sort_index()
        if len(pivot) <= self.lookback:
            return dict(portfolio.positions)

        latest = pivot.iloc[-1]
        past = pivot.iloc[-1 - self.lookback]
        returns = ((latest / past) - 1.0).dropna().sort_values(ascending=False)
        winners = list(returns.head(self.top_k).index)
        if not winners:
            return {}

        investable_equity = portfolio.equity * (1.0 - self.cash_buffer)
        per_stock_budget = investable_equity / len(winners)

        targets: dict[str, int] = {t: 0 for t in portfolio.positions}
        for ticker in winners:
            price = float(latest[ticker])
            if price > 0:
                targets[ticker] = int(per_stock_budget // price)
        return targets
