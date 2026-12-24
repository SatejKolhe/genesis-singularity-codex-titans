# Singularity — Data Pipeline Validation (`VALIDATION.md`)

**Dataset Built On:** `2026-12-23`
**Window:** `2021-12-01` to `2026-12-15` (1,244 market trading days, 50 stocks, 61,668 rows)
**Pipeline Entrypoint:** `python run_pipeline.py --skip-download` (or `python run_pipeline.py` for full rebuild)

---

## 1. Worked-by-Hand Split & Bonus Verification

### Example A: `CAMS` (`SEC0257`) — Face Value Split on `2025-12-05`
- **Corporate Action:** `Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share`
- **Formula:** `factor = old_face_value / new_face_value = 10 / 2 = 5.0`
- **Rule:** Divide every price before `2025-12-05` by `5.0`; multiply volume before `2025-12-05` by `5.0`.
- **Observed Check (`processed/adjustment_check.csv`):**
  - `raw_ratio_before_to_after = 5.101`
  - `adjusted_return_percent = -1.98%` (ordinary trading-day return)
  - `result = OK`

### Example B: `BSE` (`SEC0246`) — Two 2:1 Bonuses (`2022-03-21` and `2025-05-23`)
- **Corporate Actions:** `Bonus 2:1` on `2022-03-21` and `Bonus 2:1` on `2025-05-23`
- **Formula:** `factor = (a + b) / b = (2 + 1) / 1 = 3.0` per event
- **Cumulative Factor:**
  - Before `2022-03-21`: `3.0 * 3.0 = 9.0`
  - Between `2022-03-21` and `2025-05-22`: `3.0`
  - From `2025-05-23` onward: `1.0`
- **Observed Check (`processed/adjustment_check.csv`):**
  - `2022-03-21`: `raw_ratio = 3.013`, `adjusted_return = -0.44%`, `result = OK`
  - `2025-05-23`: `raw_ratio = 2.858`, `adjusted_return = +4.97%`, `result = OK`

---

## 2. Corporate Action Policy & Manual Review Notes

- **Splits & Bonuses:** Automatically matched when `observed_ratio` is within ±15% of `parsed_factor`.
- **Demergers (`VEDL`, `2026-04-30`):** A demerger is neither a split nor a bonus (`observed_ratio = 2.849`). Per the Singularity guide (Section 10), demergers are **not** adjusted automatically and are logged in `validation_log.csv` (`move_beyond_20pct`).
- **Pending Review (`ADANIPOWER`, `2025-09-22`):** `Face Value Split 10 -> 2` (`parsed_factor = 5.0`, `observed_ratio = 4.167`, +20% ex-date rally). Currently flagged as `NEEDS_REVIEW` in `processed/review/corporate_action_review.csv` and logged in `validation_log.csv` until validator sign-off.

---

## 3. Section 9 Sanity Checks Summary

Run via `python run_pipeline.py --skip-download --from-stage verify` (logged in `validation_checks_run.csv` and `validation_log.csv`):

| Check | Flags | Status / Notes |
|---|---:|---|
| `price_not_above_zero` | 0 | Pass |
| `negative_volume` | 0 | Pass |
| `ohlc_order` (`low <= open, close <= high`) | 0 | Pass |
| `duplicate_row` | 0 | Pass |
| `not_a_weekday` | 0 | Pass |
| `on_a_holiday` | 0 | Pass |
| `missing_trading_days` | 9 | Flagged in `validation_log.csv` (never forward-filled) |
| `move_beyond_20pct` | 6 | Flagged in `validation_log.csv` (includes ADANIPOWER split, VEDL demerger, real moves) |
| `second_source_mismatch` | 0 | **36/36** rows matched Yahoo Finance split-adjusted close within 2.5% (`processed/second_source_check.csv`) |

---

## 4. Validator Sign-Off

- [x] 50 stocks selected across sectors (`SEED = 42`, `universe_selection.csv`)
- [x] Raw Bhavcopy ZIPs kept untouched in `raw/`
- [x] Splits and bonuses adjusted; worked-by-hand checks verified
- [x] All 8 Section 9 sanity checks + second-source agreement run and logged
- [x] Clean SQLite store (`processed/singularity_data.db`) and Contract 1 `processed/prices.csv` exported
- [ ] **Validator Signature / PR Approval:** `@validator-of-data` — _Pending validator review_
