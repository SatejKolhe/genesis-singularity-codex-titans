"""Core daily backtesting engine with strict look-ahead prevention."""

from __future__ import annotations

from dataclasses import dataclass, field
import pandas as pd

from .data_loader import MarketData
from .strategy import Strategy


@dataclass(frozen=True)
class BacktestConfig:
    """Configuration for a backtest run."""

    starting_cash: float = 100_000.0
    fee_rate: float = 0.001
    slippage_bps: float = 0.0
    allow_short: bool = False
    initial_targets: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.starting_cash <= 0:
            raise ValueError("starting_cash must be > 0")
        if self.fee_rate < 0:
            raise ValueError("fee_rate must be >= 0")
        if self.slippage_bps < 0:
            raise ValueError("slippage_bps must be >= 0")


@dataclass(frozen=True)
class Fill:
    """Executed trade fill at a day's open."""

    date: pd.Timestamp
    ticker: str
    qty: int  # positive = buy, negative = sell
    fill_price: float
    fee: float
    realized_pnl: float


@dataclass(frozen=True)
class PortfolioSnapshot:
    """Read-only portfolio state passed to strategies at each close."""

    date: pd.Timestamp
    cash: float
    positions: dict[str, int]
    equity: float


@dataclass
class BacktestResult:
    """Complete record of a backtest run."""

    config: BacktestConfig
    ledger: pd.DataFrame
    fills: list[Fill]
    skipped_orders: list[dict[str, object]]


class BacktestEngine:
    """Daily event-loop backtester following Backtesting 101 timing rules.

    Timeline on each trading day ``t``:
      1. Open: execute pending target orders decided at day ``t - 1`` close
         (sells first to free cash, then buys in sorted ticker order).
      2. Close: mark all holdings to day ``t`` close, record daily ledger,
         then call ``strategy.decide_targets`` with data ``<= t`` only.
    """

    def __init__(self, config: BacktestConfig | None = None) -> None:
        self.config = config or BacktestConfig()

    def run(
        self,
        market_data: MarketData,
        strategy: Strategy,
        start_date: str | pd.Timestamp | None = None,
        end_date: str | pd.Timestamp | None = None,
    ) -> BacktestResult:
        """Run a backtest over ``market_data`` (optionally bounded by dates)."""
        dates = list(market_data.dates)
        if start_date is not None:
            s_ts = pd.Timestamp(start_date)
            dates = [d for d in dates if d >= s_ts]
        if end_date is not None:
            e_ts = pd.Timestamp(end_date)
            dates = [d for d in dates if d <= e_ts]

        if not dates:
            raise ValueError("No trading dates in the requested range")

        cash = float(self.config.starting_cash)
        positions: dict[str, int] = {}
        avg_cost: dict[str, float] = {}
        pending_targets: dict[str, int] = dict(self.config.initial_targets)

        fills: list[Fill] = []
        skipped_orders: list[dict[str, object]] = []
        ledger_rows: list[dict[str, object]] = []
        prev_equity: float | None = None

        for day_index, date in enumerate(dates, start=1):
            day_bars = market_data.bars_on(date)
            fees_today = 0.0
            trades_today = 0

            # 1. Execute pending orders at today's open (sells first, then buys).
            orders: list[tuple[str, int]] = []
            all_tickers = sorted(set(positions.keys()) | set(pending_targets.keys()))
            for ticker in all_tickers:
                cur_qty = positions.get(ticker, 0)
                tgt_qty = pending_targets.get(ticker, cur_qty)
                if not self.config.allow_short and tgt_qty < 0:
                    skipped_orders.append(
                        {
                            "date": date,
                            "ticker": ticker,
                            "target": tgt_qty,
                            "reason": "short_selling_disabled",
                        }
                    )
                    continue
                delta = tgt_qty - cur_qty
                if delta != 0:
                    orders.append((ticker, delta))

            # Process sells (delta < 0) before buys (delta > 0)
            orders.sort(key=lambda item: (0 if item[1] < 0 else 1, item[0]))

            for ticker, delta in orders:
                if ticker not in day_bars.index:
                    skipped_orders.append(
                        {
                            "date": date,
                            "ticker": ticker,
                            "qty": delta,
                            "reason": "missing_bar_on_execution_date",
                        }
                    )
                    continue

                raw_open = float(day_bars.loc[ticker, "open"])
                slip = self.config.slippage_bps / 10_000.0
                fill_price = raw_open * (1.0 + slip) if delta > 0 else raw_open * (1.0 - slip)
                fee = abs(delta) * fill_price * self.config.fee_rate
                cash_after = cash - (delta * fill_price) - fee

                if delta > 0 and cash_after < 0:
                    skipped_orders.append(
                        {
                            "date": date,
                            "ticker": ticker,
                            "qty": delta,
                            "reason": "insufficient_cash",
                            "required": delta * fill_price + fee,
                            "available_cash": cash,
                        }
                    )
                    continue

                realized_pnl = 0.0
                prev_qty = positions.get(ticker, 0)
                prev_cost = avg_cost.get(ticker, 0.0)

                if delta > 0:
                    new_qty = prev_qty + delta
                    if new_qty > 0:
                        avg_cost[ticker] = (
                            (prev_qty * prev_cost) + (delta * fill_price) + fee
                        ) / new_qty
                    positions[ticker] = new_qty
                else:
                    sold_qty = min(prev_qty, abs(delta)) if prev_qty > 0 else abs(delta)
                    realized_pnl = sold_qty * (fill_price - prev_cost) - fee
                    new_qty = prev_qty + delta
                    if new_qty == 0:
                        positions.pop(ticker, None)
                        avg_cost.pop(ticker, None)
                    else:
                        positions[ticker] = new_qty

                cash = cash_after
                fees_today += fee
                trades_today += 1
                fills.append(
                    Fill(
                        date=date,
                        ticker=ticker,
                        qty=delta,
                        fill_price=fill_price,
                        fee=fee,
                        realized_pnl=realized_pnl,
                    )
                )

            # 2. Value account at today's close.
            market_value = 0.0
            for ticker, qty in positions.items():
                if ticker in day_bars.index:
                    close_price = float(day_bars.loc[ticker, "close"])
                else:
                    # Fallback to last known close <= date if suspended/halted
                    hist = market_data.ticker_history(ticker, date)
                    close_price = float(hist.iloc[-1]["close"])
                market_value += qty * close_price

            equity = cash + market_value
            daily_return = (
                (equity / prev_equity) - 1.0 if prev_equity is not None else float("nan")
            )
            prev_equity = equity

            ledger_rows.append(
                {
                    "date": date,
                    "cash": cash,
                    "market_value": market_value,
                    "equity": equity,
                    "fees": fees_today,
                    "trades": trades_today,
                    "daily_return": daily_return,
                }
            )

            # 3. Decide targets for tomorrow's open using ONLY data <= date.
            history_slice = market_data.slice_up_to(date)
            snapshot = PortfolioSnapshot(
                date=date,
                cash=cash,
                positions=dict(positions),
                equity=equity,
            )
            pending_targets = strategy.decide_targets(date, day_index, history_slice, snapshot)

        ledger = pd.DataFrame(ledger_rows)
        return BacktestResult(
            config=self.config,
            ledger=ledger,
            fills=fills,
            skipped_orders=skipped_orders,
        )


def run_walk_forward(
    market_data: MarketData,
    strategy_factory: callable,
    windows: list[tuple[str, str]],
    config: BacktestConfig | None = None,
) -> list[tuple[tuple[str, str], BacktestResult]]:
    """Run out-of-sample walk-forward evaluation across ordered date windows."""
    engine = BacktestEngine(config=config)
    results: list[tuple[tuple[str, str], BacktestResult]] = []
    for start_date, end_date in windows:
        strategy = strategy_factory(start_date, end_date)
        res = engine.run(market_data, strategy, start_date=start_date, end_date=end_date)
        results.append(((start_date, end_date), res))
    return results
