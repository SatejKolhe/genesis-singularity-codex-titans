"""Comprehensive test suite for the Singularity backtesting engine."""

from __future__ import annotations

import unittest
import numpy as np
import pandas as pd

from backtester import (
    BacktestConfig,
    BacktestEngine,
    BuyAndHoldStrategy,
    EqualWeightMomentumStrategy,
    FixedScheduleStrategy,
    MovingAverageCrossStrategy,
    compute_metrics,
)
from backtester.data_loader import validate_contract1_dataframe


def make_lab_df() -> pd.DataFrame:
    """5-day made-up dataset from Backtesting 101 / Week 1 Guide 01."""
    return pd.DataFrame(
        [
            {"date": "2026-01-05", "ticker": "LAB", "open": 98.0, "high": 101.0, "low": 97.0, "close": 100.0, "volume": 1000},
            {"date": "2026-01-06", "ticker": "LAB", "open": 102.0, "high": 111.0, "low": 101.0, "close": 110.0, "volume": 1200},
            {"date": "2026-01-07", "ticker": "LAB", "open": 109.0, "high": 110.0, "low": 98.0, "close": 99.0, "volume": 1100},
            {"date": "2026-01-08", "ticker": "LAB", "open": 101.0, "high": 109.5, "low": 100.0, "close": 108.90, "volume": 1300},
            {"date": "2026-01-09", "ticker": "LAB", "open": 110.0, "high": 111.0, "low": 108.0, "close": 108.90, "volume": 1400},
        ]
    )


class TestBacktester(unittest.TestCase):
    def test_rule_a_exact_accounting(self) -> None:
        data = validate_contract1_dataframe(make_lab_df())
        strategy = FixedScheduleStrategy({1: {"LAB": 5}, 4: {"LAB": 0}})
        engine = BacktestEngine(BacktestConfig(starting_cash=1000.0, fee_rate=0.001))
        result = engine.run(data, strategy)
        metrics = compute_metrics(result)

        self.assertAlmostEqual(metrics.final_equity, 1038.94, places=2)
        self.assertAlmostEqual(metrics.fees_paid, 1.06, places=2)
        self.assertAlmostEqual(metrics.total_return, 0.03894, places=5)
        self.assertAlmostEqual(metrics.max_drawdown, 55.0 / 1039.49, places=5)
        self.assertAlmostEqual(metrics.win_rate or 0.0, 1.0, places=4)
        self.assertEqual(metrics.num_round_trips, 1)

    def test_rule_b_moving_average_exact(self) -> None:
        data = validate_contract1_dataframe(make_lab_df())
        strategy = MovingAverageCrossStrategy(ticker="LAB", window=3, shares=5)
        engine = BacktestEngine(BacktestConfig(starting_cash=1000.0, fee_rate=0.001))
        result = engine.run(data, strategy)
        metrics = compute_metrics(result)

        # Backtesting 101 Section 4: Rule B ends at 993.95
        self.assertAlmostEqual(metrics.final_equity, 993.95, places=2)
        self.assertAlmostEqual(metrics.fees_paid, 0.55, places=2)

    def test_no_lookahead_bias_on_future_mutation(self) -> None:
        df_orig = make_lab_df()
        df_mut = df_orig.copy()
        df_mut.loc[4, "open"] = 90.0
        df_mut.loc[4, "low"] = 89.0

        data_orig = validate_contract1_dataframe(df_orig)
        data_mut = validate_contract1_dataframe(df_mut)

        strat_orig = MovingAverageCrossStrategy(ticker="LAB", window=3, shares=5)
        strat_mut = MovingAverageCrossStrategy(ticker="LAB", window=3, shares=5)
        engine = BacktestEngine(BacktestConfig(starting_cash=1000.0, fee_rate=0.001))

        res_orig = engine.run(data_orig, strat_orig)
        res_mut = engine.run(data_mut, strat_mut)

        # Days 1-4 must be bit-for-bit identical
        pd.testing.assert_frame_equal(
            res_orig.ledger.iloc[:4],
            res_mut.ledger.iloc[:4],
        )

    def test_fee_and_flat_price_sensitivity(self) -> None:
        df = make_lab_df()
        data = validate_contract1_dataframe(df)
        strategy = FixedScheduleStrategy({1: {"LAB": 5}, 4: {"LAB": 0}})

        # Zero fee -> 1040.00
        res_zero = BacktestEngine(BacktestConfig(starting_cash=1000.0, fee_rate=0.0)).run(data, strategy)
        self.assertAlmostEqual(float(res_zero.ledger["equity"].iloc[-1]), 1040.00, places=2)

        # Double fee -> 1037.88
        res_dbl = BacktestEngine(BacktestConfig(starting_cash=1000.0, fee_rate=0.002)).run(data, strategy)
        self.assertAlmostEqual(float(res_dbl.ledger["equity"].iloc[-1]), 1037.88, places=2)

        # Flat 100 prices -> 999.00
        flat_df = df.copy()
        for col in ("open", "high", "low", "close"):
            flat_df[col] = 100.0
        flat_data = validate_contract1_dataframe(flat_df)
        res_flat = BacktestEngine(BacktestConfig(starting_cash=1000.0, fee_rate=0.001)).run(flat_data, strategy)
        self.assertAlmostEqual(float(res_flat.ledger["equity"].iloc[-1]), 999.00, places=2)

    def test_data_validation_rejects_bad_inputs(self) -> None:
        df = make_lab_df()

        # Zero close price
        bad_price = df.copy()
        bad_price.loc[2, "close"] = 0.0
        with self.assertRaises(ValueError):
            validate_contract1_dataframe(bad_price)

        # Inconsistent OHLC (low > high)
        bad_ohlc = df.copy()
        bad_ohlc.loc[1, "low"] = 200.0
        with self.assertRaises(ValueError):
            validate_contract1_dataframe(bad_ohlc)

        # Duplicate (date, ticker)
        dup_df = pd.concat([df, df.iloc[[1]]], ignore_index=True)
        with self.assertRaises(ValueError):
            validate_contract1_dataframe(dup_df)

    def test_unaffordable_buy_is_skipped_and_sells_run_first(self) -> None:
        df = pd.DataFrame(
            [
                {"date": "2026-01-05", "ticker": "AAA", "open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0, "volume": 1000},
                {"date": "2026-01-05", "ticker": "BBB", "open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0, "volume": 1000},
                {"date": "2026-01-06", "ticker": "AAA", "open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0, "volume": 1000},
                {"date": "2026-01-06", "ticker": "BBB", "open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0, "volume": 1000},
                {"date": "2026-01-07", "ticker": "AAA", "open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0, "volume": 1000},
                {"date": "2026-01-07", "ticker": "BBB", "open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0, "volume": 1000},
            ]
        )
        data = validate_contract1_dataframe(df)
        # Day 1 close: buy 9 AAA (costs ~900.90). Day 2 close: sell AAA, buy 9 BBB (needs sell cash first).
        # Also test day 1 close trying to buy 50 BBB (unaffordable -> skipped).
        strat = FixedScheduleStrategy({1: {"AAA": 9, "BBB": 50}, 2: {"AAA": 0, "BBB": 8}})
        engine = BacktestEngine(BacktestConfig(starting_cash=1000.0, fee_rate=0.001))
        result = engine.run(data, strat)

        self.assertTrue(any(s["ticker"] == "BBB" and s["reason"] == "insufficient_cash" for s in result.skipped_orders))
        self.assertTrue((result.ledger["cash"] >= 0).all())
        # On day 3 open, AAA was sold first, freeing cash for 8 BBB
        self.assertEqual(result.fills[-1].ticker, "BBB")
        self.assertEqual(result.fills[-1].qty, 8)

    def test_multi_stock_momentum_and_metrics(self) -> None:
        dates = pd.bdate_range("2025-01-01", periods=30)
        rows = []
        rng = np.random.default_rng(7)
        for ticker, drift in [("FAST", 0.004), ("SLOW", 0.001), ("DOWN", -0.002)]:
            price = 100.0
            for d in dates:
                ret = drift + rng.normal(0, 0.005)
                o = price
                c = max(1.0, o * (1.0 + ret))
                h = max(o, c) * 1.005
                l = min(o, c) * 0.995
                rows.append(
                    {
                        "date": d.strftime("%Y-%m-%d"),
                        "ticker": ticker,
                        "open": o,
                        "high": h,
                        "low": l,
                        "close": c,
                        "volume": 5000,
                    }
                )
                price = c

        data = validate_contract1_dataframe(pd.DataFrame(rows))
        engine = BacktestEngine(BacktestConfig(starting_cash=100_000.0, fee_rate=0.001, slippage_bps=5.0))
        strat = EqualWeightMomentumStrategy(lookback=5, top_k=2, rebalance_every=5)
        result = engine.run(data, strat)
        metrics = compute_metrics(result)

        self.assertEqual(metrics.trading_days, 30)
        self.assertIsNotNone(metrics.sharpe_ratio)
        self.assertIsNotNone(metrics.sharpe_ci_95)
        self.assertGreater(metrics.turnover, 0.0)


if __name__ == "__main__":
    unittest.main()
