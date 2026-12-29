"""Backtesting engine for Genesis 2.0 Singularity."""

from .data_loader import MarketData, load_contract1_csv
from .engine import BacktestConfig, BacktestEngine, BacktestResult, Fill, PortfolioSnapshot
from .metrics import PerformanceMetrics, compute_metrics
from .strategy import (
    BuyAndHoldStrategy,
    EqualWeightMomentumStrategy,
    FixedScheduleStrategy,
    MovingAverageCrossStrategy,
    Strategy,
)

__all__ = [
    "BacktestConfig",
    "BacktestEngine",
    "BacktestResult",
    "BuyAndHoldStrategy",
    "EqualWeightMomentumStrategy",
    "Fill",
    "FixedScheduleStrategy",
    "MarketData",
    "MovingAverageCrossStrategy",
    "PerformanceMetrics",
    "PortfolioSnapshot",
    "Strategy",
    "compute_metrics",
    "load_contract1_csv",
]
