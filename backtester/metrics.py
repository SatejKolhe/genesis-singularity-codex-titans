"""Performance and risk metrics per Backtesting 101."""

from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np
import pandas as pd

from .engine import BacktestResult


@dataclass(frozen=True)
class PerformanceMetrics:
    """Summary statistics for a completed backtest."""

    trading_days: int
    starting_equity: float
    final_equity: float
    total_return: float
    max_drawdown: float
    fees_paid: float
    cagr: float | None
    volatility: float | None
    sharpe_ratio: float | None
    sharpe_ci_95: tuple[float, float] | None
    win_rate: float | None
    num_round_trips: int
    num_fills: int
    turnover: float

    def to_dict(self) -> dict[str, object]:
        return {
            "trading_days": self.trading_days,
            "starting_equity": self.starting_equity,
            "final_equity": self.final_equity,
            "total_return": self.total_return,
            "max_drawdown": self.max_drawdown,
            "fees_paid": self.fees_paid,
            "cagr": self.cagr,
            "volatility": self.volatility,
            "sharpe_ratio": self.sharpe_ratio,
            "sharpe_ci_95": self.sharpe_ci_95,
            "win_rate": self.win_rate,
            "num_round_trips": self.num_round_trips,
            "num_fills": self.num_fills,
            "turnover": self.turnover,
        }


def _bootstrap_sharpe_ci(
    daily_returns: np.ndarray,
    n_bootstrap: int = 1000,
    seed: int = 42,
) -> tuple[float, float] | None:
    if len(daily_returns) < 5:
        return None
    rng = np.random.default_rng(seed)
    sharpes: list[float] = []
    n = len(daily_returns)
    for _ in range(n_bootstrap):
        sample = rng.choice(daily_returns, size=n, replace=True)
        std = float(np.std(sample, ddof=1))
        if std > 0:
            sharpes.append((float(np.mean(sample)) / std) * math.sqrt(252.0))
    if not sharpes:
        return None
    low, high = np.percentile(sharpes, [2.5, 97.5])
    return (float(low), float(high))


def compute_metrics(
    result: BacktestResult,
    risk_free_annual: float = 0.0,
    bootstrap_samples: int = 1000,
) -> PerformanceMetrics:
    """Compute all Backtesting 101 metrics from a BacktestResult."""
    ledger = result.ledger
    if ledger.empty:
        raise ValueError("Cannot compute metrics on an empty ledger")

    starting_equity = float(result.config.starting_cash)
    final_equity = float(ledger["equity"].iloc[-1])
    total_return = (final_equity / starting_equity) - 1.0
    fees_paid = float(ledger["fees"].sum())

    # Max drawdown from running peak (including starting equity)
    equity_curve = pd.concat(
        [pd.Series([starting_equity]), ledger["equity"].reset_index(drop=True)],
        ignore_index=True,
    )
    running_peak = equity_curve.cummax()
    drawdowns = (running_peak - equity_curve) / running_peak
    max_drawdown = float(drawdowns.max())

    trading_days = len(ledger)
    # CAGR only meaningful for multi-year windows (>= 252 trading days)
    cagr: float | None = None
    if trading_days >= 252 and final_equity > 0:
        years = trading_days / 252.0
        cagr = (final_equity / starting_equity) ** (1.0 / years) - 1.0

    valid_returns = ledger["daily_return"].dropna().to_numpy(dtype=float)
    volatility: float | None = None
    sharpe_ratio: float | None = None
    sharpe_ci: tuple[float, float] | None = None

    if len(valid_returns) >= 2:
        daily_rf = (1.0 + risk_free_annual) ** (1.0 / 252.0) - 1.0
        excess = valid_returns - daily_rf
        std = float(np.std(excess, ddof=1))
        volatility = float(np.std(valid_returns, ddof=1)) * math.sqrt(252.0)
        if std > 0:
            sharpe_ratio = (float(np.mean(excess)) / std) * math.sqrt(252.0)
            sharpe_ci = _bootstrap_sharpe_ci(excess, n_bootstrap=bootstrap_samples)

    # Win rate over closing/reducing fills (sells with realized PnL)
    closing_fills = [f for f in result.fills if f.qty < 0]
    num_round_trips = len(closing_fills)
    win_rate: float | None = None
    if num_round_trips > 0:
        wins = sum(1 for f in closing_fills if f.realized_pnl > 0)
        win_rate = wins / num_round_trips

    notional_traded = sum(abs(f.qty) * f.fill_price for f in result.fills)
    avg_equity = float(ledger["equity"].mean())
    turnover = notional_traded / avg_equity if avg_equity > 0 else 0.0

    return PerformanceMetrics(
        trading_days=trading_days,
        starting_equity=starting_equity,
        final_equity=final_equity,
        total_return=total_return,
        max_drawdown=max_drawdown,
        fees_paid=fees_paid,
        cagr=cagr,
        volatility=volatility,
        sharpe_ratio=sharpe_ratio,
        sharpe_ci_95=sharpe_ci,
        win_rate=win_rate,
        num_round_trips=num_round_trips,
        num_fills=len(result.fills),
        turnover=turnover,
    )
