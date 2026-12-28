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