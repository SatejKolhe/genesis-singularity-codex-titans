# Validation Log

Every component checkpoint and bug fix is independently verified and signed off here by the component's validator.

## Entry Template
- **Date:** YYYY-MM-DD
- **Component:** `data/` | `backtester/` | `exchange/` | `bots/` | `research/`
- **PR / Issue:** #
- **Validator:** @username
- **Checks Performed:**
- **Notes / Known Issues:**

---

## `data/` — Data Pipeline Sign-Off

- **Date:** 2026-12-28
- **Component:** `data/`
- **PR / Issue:** `data/pipeline` PR (merged at `52053d4`)
- **Validator:** `@SatejKolhe`
- **Checks Performed:**
  - **Independent Contract 1 & Section 9 script (`data/processed/prices.csv`):** Standalone Python `csv` verification (outside pipeline code) passed across all **61,918 rows** and **50 tickers** (`2021-12-01` to `2026-12-22`): exact header (`date,ticker,open,high,low,close,volume`), zero `.NS` suffixes, zero blanks, zero duplicate `(date, ticker)` rows, all OHLC `> 0`, all integer volumes `>= 0`, and valid OHLC ordering (`low <= min(open, close)`, `high >= max(open, close)`).
  - **Worked-by-hand split check (`ADANIPOWER`, `SEC0033`, ex-date `2025-09-22`):** Face Value ₹10 → ₹2 split (`factor = 10 / 2 = 5.0`). Pre-ex-date raw close `709.40` (`2025-09-19`) adjusted to `709.40 / 5.0 = 141.88`. Verified directly in `data/processed/prices.csv`: `2025-09-19` (`O=135.2, H=144.6, L=133.07, C=141.88, V=431620030`) → `2025-09-22` (`O=148.2, H=170.25, L=147.3, C=170.25, V=134757185`), giving `(170.25 - 141.88) / 141.88 = +20.00%` (removing the unadjusted `-76.0%` cliff).
  - **Adjustment & second-source logs:** `data/processed/adjustment_check.csv` covers 9 applied split/bonus events (`ADANIPOWER`, `BSE` ×2, `CAMS`, `HDFCAMC`, `HINDPETRO`, `MCX`, `NAUKRI`, `POWERGRID`). Verified `data/processed/second_source_check.csv` shows **38/38 `MATCH`** against Yahoo Finance split-adjusted closes (20 random samples + 18 pre/on ex-date rows, including `ADANIPOWER` on `2025-09-19` and `2025-09-22`).
  - **Sanity flag log (`data/validation_log.csv`):** Verified all **15 logged flags** have non-empty `action` resolutions (`ADANIPOWER` split applied, `VEDL` demerger and `ASTERDM` special dividend kept unadjusted per policy, `BHEL` `2024-06-04` election-day move verified real, `GALLANTT`/`GRAVITA` post-gap moves documented, and 9 `missing_trading_days` gaps logged as `SERIES == "EQ"` exclusions).
  - **Repo hygiene & docs:** Verified `data/README.md` documents the `SEED = 42` stratified NIFTY 500 selection, survivorship bias, and NSE Corporate Actions download instructions, with starter template lines and stale `data/VALIDATION.md` removed. `data/processed/singularity_data.db` was refreshed alongside `prices.csv` in the merged PR.
- **Notes / Known Issues:**
  - **Survivorship bias:** Universe sampled from today's NIFTY 500 with `REQUIRE_FULL_WINDOW = True` (documented in `data/README.md`).
  - **Unadjusted corporate events:** Dividends (e.g., `ASTERDM`, `2024-04-23`) and demergers (`VEDL`, `2026-04-30`) are intentionally kept unadjusted and logged.
  - **Surveillance gaps:** Multi-month gaps when tickers shift out of `SERIES == "EQ"` (e.g., `BE`/ASM periods for `GALLANTT`, `ADANIPOWER`, `FLUOROCHEM`, `GRAVITA`, `JWL`) are kept unfilled rather than forward-filled.
  - **Initial commit note:** Original `data/pipeline` commit (`df94a3f`) landed as a single commit; subsequent review fixes (`e6d4250`–`1214a78`) were pushed as separate incremental commits.
  - **Status:** **APPROVED** — `@SatejKolhe` (`2026-12-28`)

---

## `backtester/` — Historical Backtester Sign-Off
- **Date:** 2026-12-29
- **Component:** `backtester/`
- **PR / Issue:** `backtester` PR
- **Validator:** @SatejKolhe
- **Checks Performed:**
  - Unit test suite (`py -m unittest discover -s backtester/tests -v`): 7/7 tests passed (`test_data_validation_rejects_bad_inputs`, `test_fee_and_flat_price_sensitivity`, `test_multi_stock_momentum_and_metrics`, `test_no_lookahead_bias_on_future_mutation`, `test_rule_a_exact_accounting`, `test_rule_b_moving_average_exact`, `test_unaffordable_buy_is_skipped_and_sells_run_first`).
  - Independent 5-day hand-calculated accounting check (100 shares bought at Day 2 open = 100.0, sold at Day 4 open = 120.0, `starting_cash = 100,000.0`, `fee_rate = 0.001`, `slippage_bps = 0.0`): Exact formula `100000 + 100*(120 - 100) - 0.001*100*(100 + 120) = 101,978.00`; engine returned `101,978.00` with 2 fills.
  - End-to-end integration test on `data/processed/prices.csv` (`EqualWeightMomentumStrategy(lookback=20, top_k=5)`, `starting_cash = 100,000.0`, `fee_rate = 0.001`, `slippage_bps = 5.0`): Completed across all 1,249 trading days (`final_equity = 417,467.93`, `total_return = 317.47%`, `cagr = 33.42%`, `max_drawdown = 28.87%`, `sharpe_ratio = 1.26`, `num_fills = 1,542`, `num_round_trips = 852`, `fees_paid = 51,433.68`).
  - Code audit (`backtester/engine.py`): Verified zero look-ahead (day `t - 1` close signals via `slice_up_to(date)` execute at day `t` open), sells run before buys to free cash, adverse slippage applied, unaffordable buys skipped cleanly, and halted/missing bars valued at last known close `<= date`.
- **Notes / Known Issues:**
  - Sticky omitted tickers: `pending_targets.get(ticker, cur_qty)` preserves existing holdings if a ticker is omitted; strategies must explicitly emit `0` to exit.
  - Short-selling edge case (`allow_short=True`): Covering a short (`prev_qty < 0, delta > 0`) leaves `realized_pnl = 0.0` and does not pop `0` from `positions` (non-blocking; `allow_short=False` by default).
  - Submission portal CLI: Currently a Python library; a CLI wrapper (`--prices --weights --cash --cost --out`) matching `docs/backtester spec v1.md` is needed for the automated grader.
  - Status: APPROVED — @SatejKolhe (2026-12-29)


  ---

## `exchange/` — Limit Order Book & Matching Engine Sign-Off

- **Date:** 2026-12-29
- **Component:** `exchange/`
- **PR / Issue:** `exchange` PR
- **Validator:** `@tirthmungalpara232`
- **Checks Performed:**
  - **Line-by-line code audit (`exchange/include/order_book.hpp`, `exchange/src/order_book.cpp`, `exchange/src/main.cpp`):**
    - Verified price-time priority: `bids_` (`std::map<..., std::greater<int64_t>>`) and `asks_` (`std::map<...>`) with FIFO `std::list<Order>` per price level; partial fills leave resting orders at `queue.front()` and trades execute at `resting.price`.
    - Verified $O(1)$ average cancel lookup via `index_` (`std::unordered_map<std::string, OrderLoc>` storing `std::list<Order>::iterator`), immediate cleanup of empty price levels, and `seen_ids_` preventing ID reuse on both `L`/`M` and `X`.
    - Verified `main.cpp` strict input parsing (`parse_int64` checks full-token consumption, `qty > 0`, `L` requires `price > 0`, `M` requires `price == 0`), `OPEN` sorting by monotonic `seq`, and `book.assert_invariants()` called after every `L`, `M`, and `X` event.
  - **Test suite & spec audit (all 8 cases: `exchange/orders.txt` + `tests/{empty,no_cross,fifo,levels,cancel,sweep,my_test}`):**
    - Verified all 8 `orders.txt` / `expected.txt` pairs against the matching rules: 10-order main case (`17` shares filled, `C:2` cancelled, `F:2` expired, `X D` rejected, `OPEN G B 99 1`), `empty` (`EXPIRE J 3`), `no_cross` (uncrossed `103` ask / `102` bid rest), `fifo` (`Z` fills before `A` across partial fill), `levels` (`C` fills `1` at `100` and rests `2` at `99`), `cancel` (`K` cancelled once, duplicate `X K`, unknown `X Q`, and reused `L K` all rejected), `sweep` (`1` at `100`, `2` at `103`, `1` expired), and `my_test` (`L S1 S 105 4` + `M S2 S 0 3` → `EXPIRE S2 3`, `OPEN S1 S 105 4`).
  - **Documentation audit (`exchange/DESIGN.md`, `exchange/README.md`):**
    - Confirmed `DESIGN.md` accurately documents container choices, $O(1)$ cancel mechanics, tie-breaking, and Week 2 Contract 2 extensions.
- **Notes / Known Issues:**
  - **C++17 compiler requirement:** `order_book.cpp` uses C++17 structured bindings (`for (const auto& [price, queue] : bids_)` / `asks_` at lines 125, 128, 140, 149), which fail to compile on legacy MinGW GCC 6.3.0; requires GCC 7+, Clang 5+, or MSVC with `-std=c++17` (binary execution pending on a C++17 toolchain).
  - **Release build invariants:** `assert_invariants()` relies on `<cassert>`, which compiles out if `-DNDEBUG` is set.
  - **Week 1 scope (expected):** Single symbol, whole-rupee `int64_t` prices, no account/affordability checks, and text-file I/O (Week 2 will separate Contract 2 JSON-over-TCP networking from the matching core).
  - **Status:** **APPROVED** *(pending C++17 binary run if not already verified in CI)* — `@tirthmungalpara232` (`2026-12-29`)