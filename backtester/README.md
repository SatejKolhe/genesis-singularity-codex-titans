# Backtester

Python historical backtesting engine, performance metrics, and strategy evaluation.

## How to Run

### Prerequisites
- Python 3.10+ with `pandas` and `numpy`.

### Run Unit Tests
```powershell
python -m unittest discover -s backtester/tests -v
```

### Quick Example
```python
from backtester import (
    BacktestConfig,
    BacktestEngine,
    EqualWeightMomentumStrategy,
    compute_metrics,
    load_contract1_csv,
)

data = load_contract1_csv("data/processed/prices.csv")
engine = BacktestEngine(
    BacktestConfig(starting_cash=100_000.0, fee_rate=0.001, slippage_bps=5.0)
)
result = engine.run(data, EqualWeightMomentumStrategy(lookback=20, top_k=5))
metrics = compute_metrics(result)
print(metrics.to_dict())
```

## Architecture
| File | Responsibility |
| :--- | :--- |
| [`__init__.py`](./__init__.py) | Public package exports |
| [`data_loader.py`](./data_loader.py) | Contract 1 (`date, ticker, open, high, low, close, volume`) validation and `MarketData` with date-bounded `slice_up_to(date)` |
| [`strategy.py`](./strategy.py) | `Strategy` base class plus `FixedScheduleStrategy`, `BuyAndHoldStrategy`, `MovingAverageCrossStrategy`, and `EqualWeightMomentumStrategy` |
| [`engine.py`](./engine.py) | `BacktestEngine`, `BacktestConfig`, `Fill`, `PortfolioSnapshot`, `BacktestResult`, and `run_walk_forward` |
| [`metrics.py`](./metrics.py) | `compute_metrics` and `PerformanceMetrics` (total return, max drawdown, fees, CAGR, volatility, Sharpe ratio + 95% bootstrap CI, win rate, turnover) |
| [`tests/test_backtester.py`](./tests/test_backtester.py) | Unit tests for Rule A & B accounting, look-ahead bias traps, fee/slippage sensitivity, data validation, and multi-stock execution |

## Design & Anti-Look-Ahead Guarantees
1. **Strict Timeline (`t` close -> `t + 1` open):** `strategy.decide_targets(date, day_index, history, portfolio)` is called at day `t` close using only `market_data.slice_up_to(date)` (`<= t`). Orders execute at day `t + 1` open.
2. **Deterministic Order Execution:** Sells execute before buys to free cash, followed by buys in sorted ticker order.
3. **No Negative Cash:** Unaffordable buy orders are skipped and recorded in `result.skipped_orders` rather than allowing cash below zero.
4. **Costs & Fills:** Default fee rate is `0.001` (`0.1%` per side on notional `|qty| * fill_price`), with configurable `slippage_bps` (`0.0` default).
5. **Input Validation (Contract 1):** Rejects missing columns, invalid `YYYY-MM-DD` dates, non-positive or non-finite prices, negative volume, inconsistent OHLC (`low > open/close` or `open/close > high`), and duplicate `(date, ticker)` rows.

## Verification

### 1. Automated Unit Tests
```powershell
python -m unittest discover -s backtester/tests -v
```
Verifies Rule A & B exact accounting, look-ahead bias immunity on future-price mutation, fee/slippage sensitivity, Contract 1 validation errors, sell-before-buy ordering, and multi-stock metrics.

### 2. End-to-End Smoke Test on Real NSE Data (`prices.csv`)
Once `data/processed/prices.csv` is available in your working tree:
```powershell
python -c "
from backtester import (
    BacktestConfig, BacktestEngine, BuyAndHoldStrategy,
    EqualWeightMomentumStrategy, compute_metrics, load_contract1_csv
)

data = load_contract1_csv('data/processed/prices.csv')
print(f'Loaded {len(data.df)} rows, {len(data.tickers)} tickers, {len(data.dates)} days')

engine = BacktestEngine(BacktestConfig(starting_cash=100_000.0, fee_rate=0.001, slippage_bps=5.0))
mom_res = engine.run(data, EqualWeightMomentumStrategy(lookback=20, top_k=5, rebalance_every=5))
bh_res = engine.run(data, BuyAndHoldStrategy())

print('Momentum:', compute_metrics(mom_res).to_dict())
print('Buy&Hold:', compute_metrics(bh_res).to_dict())
print('Min cash:', mom_res.ledger['cash'].min(), 'Skipped orders:', len(mom_res.skipped_orders))
"
```

### 3. Validator Sanity Checks
- `(result.ledger["cash"] >= 0).all()` is `True` (no negative cash).
- Every fill in `result.fills` executes at day `t + 1` open from targets decided at day `t` close.
- Any skipped orders in `result.skipped_orders` have a clear reason (`insufficient_cash` or `missing_bar_on_execution_date`).
- `metrics.cagr` is `None` for `< 252` trading days and populated for `>= 252` days; `metrics.sharpe_ci_95` reports the 95% bootstrap confidence interval.

## Ownership
- **Builder:** `@tirthmungalpara232`
- **Validator:** `@SatejKolhe`
