# Singularity — NSE Daily Data Pipeline

**Genesis 2.0 · Fintech Track: Singularity**

This project builds a reproducible, audit-ready **5-year daily NSE equity dataset (`2021-12-01` onward)** for **50 stratified-sampled NIFTY 500 stocks**. It downloads official NSE Bhavcopy archives, standardizes pre-UDiFF and UDiFF formats, resolves company ticker renames and ISIN changes into stable `security_id`s, adjusts prices and volumes for splits and bonuses, verifies data integrity with 8 sanity checks plus an independent Yahoo Finance comparison, stores the clean dataset in SQLite, and exports the final Contract 1 `processed/prices.csv`.

---

## 1. End-to-End Pipeline Flow

```mermaid
flowchart LR
    A["1. Download<br/>NSE Bhavcopy ZIPs"] --> B["2. Extract<br/>Raw ZIPs to CSVs"]
    B --> C["3. Parse<br/>Old + UDiFF -> 1 Schema"]
    C --> D["4. Identity<br/>Ticker/ISIN -> security_id"]
    D --> E["5. Universe<br/>50 Stocks (SEED=42)"]
    E --> F["6. Corporate Actions<br/>Splits & Bonuses"]
    F --> G["7. Verify<br/>8 Sanity Checks + Yahoo"]
    G --> H["8. Store & Export<br/>SQLite + prices.csv"]
```

Every stage is orchestrated by **`run_pipeline.py`** and guarded by an **automated verification gate**. If any stage fails its schema, null, duplicate, or invariant checks, the pipeline stops immediately before bad data can propagate downstream.

---

## 2. Step-by-Step Walkthrough (How the Pipeline Works)

### Stage 1: Download Raw Bhavcopy (`bhavcopy_download.py`)
- **What it does:** Sequentially downloads daily NSE Cash Market Bhavcopy `.zip` files from `2021-12-01` to today into `raw/` with a polite **1.5-second** minimum interval between HTTP requests.
- **Why it matters:** Raw `.zip` files are never modified after download. Existing `.zip` files are validated with `zipfile.ZipFile.testzip()` (CRC check) and skipped; market holidays (`404`) are recorded in `logs/no_file.txt`; network/HTML/corrupt errors are logged with reasons in `logs/failed.txt`.
- **Verification Gate:** Confirms `>= 1,000` raw ZIPs, presence of both pre-UDiFF and UDiFF formats, and zero leftover `.part` files.

### Stage 2: Extract Archives (`extract_bhavcopy.py`)
- **What it does:** Extracts the single `.csv` inside each `raw/*.zip` into `extracted/`, verifying extracted byte size matches the ZIP header (skipping already-extracted files).
- **Verification Gate:** Confirms `extracted/` CSV count `>=` `raw/` ZIP count and no errors in `logs/extract_problems.txt`.

### Stage 3: Parse into Common Schema (`parse_bhavcopy.py`)
- **What it does:** NSE changed its Bhavcopy format to **UDiFF** on `2024-07-08`. This stage detects each file's format from its column headers, filters to **`SERIES == "EQ"`** (normal equity shares only), converts dates to ISO `YYYY-MM-DD`, prices to floats, and volume to `int64`, and verifies the date inside the file matches its filename.
- **Output:** `processed/prices_with_isin.csv` (`date, ticker, isin, open, high, low, close, volume`).
- **Verification Gate:** Checks exact 8 columns, `> 100k` rows, zero NaNs, ISO date format, positive prices, and non-negative volumes.

### Stage 4: Resolve Company Identity (`build_ticker_change_review.py`, `build_isin_change_review.py`, `build_security_tables.py`, `assign_security_id.py`)
- **What it does:** Companies rename tickers (e.g., `AMARAJABAT` → `ARE&M`) and sometimes receive new ISINs after splits (e.g., `CAMS`, `MCX`, `NAUKRI`, `ADANIPOWER`).
  - Auto-downloads `raw/nse_symbol_changes.csv` if missing.
  - Flags candidate ticker and ISIN changes in `processed/review/ticker_change_review.csv` and `processed/review/isin_change_review.csv` for human verification (`VERIFIED` + circular reference).
  - Links verified chains into one stable `security_id` (`SEC0001`, `SEC0002`, ...) in `processed/master/security_master.csv` and `security_identifiers.csv`, then tags every price row in `processed/prices_with_security_id.csv`.
- **Verification Gate:** Confirms `0` unassigned rows and `0` duplicate `(date, security_id)` pairs.

### Stage 5: Select & Filter the 50-Stock Universe (`select_universe.py`, `filter_universe.py`)
- **What it does:** Auto-downloads `ind_nifty500list.csv` if missing, selects **50 stocks** via **Stratified Random Sampling** (`SEED = 42`, see Section 5), and filters `prices_with_security_id.csv` down to those 50 companies (`processed/prices_universe.csv`).
- **Human-in-the-Loop Gate:** If any selected company has an unverified ticker/ISIN split across two `security_id`s, `filter_universe.py` stops and lists the exact symbols to verify in `processed/review/`.
- **Verification Gate:** Confirms `>= 50` stocks and zero nulls in `prices_universe.csv`.

### Stage 6: Corporate Actions & Price Adjustment (`build_corporate_actions.py`, `adjust_prices.py`)
- **What it does:** Parses free-text corporate action purposes from `raw/corporate_action_sources/corporate_actions.csv` into adjustment factors:
  - **Split** (`Rs 10` → `Rs 2`): `factor = 10 / 2 = 5.0`
  - **Bonus `a:b`** (`2:1`): `factor = (a + b) / b = 3.0`
  - Auto-accepts events whose pre/post ex-date price ratio matches within `±15%`; flags mismatches and demergers in `processed/review/corporate_action_review.csv`.
  - Divides all pre-`ex_date` prices by `cumulative_factor` and multiplies pre-`ex_date` volumes by `cumulative_factor`, keeping `raw_*` columns alongside adjusted ones in `processed/prices_adjusted.csv`.
- **Policy Decisions:** Dividends are **not** adjusted; demergers are **not** adjusted automatically (logged in `VALIDATION.md`); missing trading days are **never** forward-filled.
- **Verification Gate:** Confirms `raw_*` and `cumulative_factor` columns are preserved and all applied ex-date adjusted returns look like ordinary trading days (`< ±20%`).

### Stage 7: Sanity Checks & Second-Source Verification (`verify_second_source.py`, `sanity_checks.py`)
- **What it does:**
  1. Compares **20 reproducible random rows** + all split/bonus ex-date rows against **Yahoo Finance v8 split-adjusted close** (`quote[0].close`, not dividend-adjusted `adjclose`).
  2. Runs all **8 Section 9 sanity checks** (prices `> 0`, volume `>= 0`, `low <= open, close <= high`, no duplicate `(date, ticker)`, trading-day calendar check, missing trading days, `±20%` daily moves, second-source agreement, and expected row count).
- **Outputs:** `processed/second_source_check.csv`, `validation_checks_run.csv`, and `validation_log.csv`.
- **Verification Gate:** Confirms all 9 check categories ran and `0` critical integrity errors (`price_not_above_zero`, `negative_volume`, `ohlc_order`, `duplicate_row`).

### Stage 8: Store in SQLite & Export Contract 1 (`store_database.py`, `export_prices.py`)
- **What it does:** Writes clean tables (`prices_adjusted`, `prices_contract1` view, `security_master`, `corporate_actions`, `validation_log`, `pipeline_metadata`) into `processed/singularity_data.db` and exports Contract 1 `processed/prices.csv`.
- **Verification Gate:** Confirms SQLite row count matches `prices_adjusted.csv`, exact Contract 1 columns, `>= 50` tickers, `0` NaNs, `0` duplicates, positive prices, and non-negative volumes.

A full machine-readable audit of every stage is saved to `logs/pipeline_verification_report.json`.

---

## 3. How to Run & Reproduce

### Prerequisites
```bash
pip install pandas requests
```
Place `raw/corporate_action_sources/corporate_actions.csv` before running Stage 6 (`actions`):
1. Open [NSE Corporate Actions](https://www.nseindia.com/companies-listing/corporate-filings-actions) (Equities).
2. Set the date range to cover the full dataset window (`2021-12-01` to `2026-12-22`) and download/export the CSV.
3. Save it as `data/raw/corporate_action_sources/corporate_actions.csv`.

All Bhavcopy ZIPs, `ind_nifty500list.csv`, and `raw/nse_symbol_changes.csv` download automatically.

### Commands
- **Full end-to-end build (with stage verification):**
  ```bash
  python run_pipeline.py
  ```
- **Rebuild from existing `raw/` ZIPs (skip network downloads):**
  ```bash
  python run_pipeline.py --skip-download
  ```
- **Resume from a specific stage (e.g., after verifying `processed/review/` files):**
  ```bash
  python run_pipeline.py --skip-download --from-stage identity
  ```
- **Verify all 8 stages without modifying files:**
  ```bash
  python run_pipeline.py --verify-only
  ```
- **Incremental Daily Update ("Add Today" for Week 4+ paper trading):**
  ```bash
  python run_pipeline.py --update
  # or for a specific date:
  python run_pipeline.py --update --date 2026-12-23
  ```

---

## 4. Data Sources & Repository Layout

| Source / Artifact | Path | Committed to Git? |
|---|---|---|
| Pipeline orchestrator & stage gates | `run_pipeline.py` | Yes |
| Daily incremental updater | `daily_update.py` | Yes |
| Raw NSE Bhavcopy ZIPs & extracted CSVs | `raw/*.zip`, `extracted/*.csv` | No (`.gitignore`) |
| Large intermediate tables (`>100 MB`) | `processed/prices_with_isin.csv`, `prices_with_security_id.csv` | No (`.gitignore`) |
| Identity & corporate action reviews | `processed/review/*.csv`, `processed/master/*.csv` | Yes |
| Clean SQLite store & Contract 1 output | `processed/singularity_data.db`, `processed/prices.csv` | Yes |
| Sanity check & validation logs | `validation_log.csv`, `validation_checks_run.csv` (and root `../VALIDATION.md`) | Yes |

### Contract 1 Output Schema (`processed/prices.csv`)

```text
date,ticker,open,high,low,close,volume
```

- `date`: ISO-8601 (`YYYY-MM-DD`)
- `ticker`: Current NSE symbol (one company = one series)
- `open, high, low, close`: Split- and bonus-adjusted prices (4 decimal places)
- `volume`: Split- and bonus-adjusted integer volume

---

## 5. Universe Selection: Stratified Random Sampling

To avoid popularity or personal-preference bias while preserving sector diversity across large, mid, and small caps, the 50-stock universe is selected from the **NIFTY 500** using **Stratified Random Sampling** in [`select_universe.py`](select_universe.py). **No companies were manually replaced.**

> **Known Limitation — Survivorship Bias:** Because the universe is sampled from *today's* NIFTY 500 constituent list (`ind_nifty500list.csv`) with `REQUIRE_FULL_WINDOW = True` (excluding `105` companies that did not trade across the full `2021-12-01` to `2026-12-22` window), delisted, merged, or dropped companies are not represented. Per Section 10 of the Git + Data Guide, downstream backtests must note this survivorship bias when comparing against benchmarks.

### Methodology & Reproducibility
- **Random Seed:** `SEED = 42` (seeded per sector as `random.Random("42:" + sector)` after sorting by `symbol`, so every sector's draw is deterministic and reproducible).
- **Target Size:** `TARGET = 50` stocks.
- **Window Eligibility (`REQUIRE_FULL_WINDOW = True`):** A stock is eligible only if it traded within the first `20` and last `20` trading days of the `2021-12-01` to `2026-12-22` window (`105` recently listed or delisted stocks excluded).
- **Steps:**
  1. Load all `500` companies and their sectors from `ind_nifty500list.csv` (auto-downloaded if missing) and sort by `symbol`.
  2. Group companies by `sector`.
  3. Compute each sector's share (`companies / 500`) and allocate `50` slots proportionally using the **largest remainder method** (`exact_quota = companies / 500 * 50`).
  4. Shuffle each sector deterministically with `random.Random(f"42:{sector}")` and take the first `quota` eligible companies.
  5. Record the full 500-company audit trail in `universe_selection.csv`, the sector breakdown in `universe_sector_allocation.csv`, and the selected symbols in `universe_candidates.txt`.

To reproduce the exact same 50 companies:
```bash
python select_universe.py
```

### Sector Allocation (`universe_sector_allocation.csv`)

| Sector | NIFTY 500 | Share (%) | Exact Quota | Quota | Usable | Selected |
|---|---:|---:|---:|---:|---:|---:|
| Automobile and Auto Components | 40 | 8.0 | 4.00 | 4 | 32 | 4 |
| Capital Goods | 69 | 13.8 | 6.90 | 7 | 54 | 7 |
| Chemicals | 26 | 5.2 | 2.60 | 3 | 23 | 3 |
| Construction | 13 | 2.6 | 1.30 | 1 | 12 | 1 |
| Construction Materials | 11 | 2.2 | 1.10 | 1 | 10 | 1 |
| Consumer Durables | 16 | 3.2 | 1.60 | 2 | 15 | 2 |
| Consumer Services | 23 | 4.6 | 2.30 | 2 | 13 | 2 |
| Diversified | 1 | 0.2 | 0.10 | 0 | 1 | 0 |
| Fast Moving Consumer Goods | 28 | 5.6 | 2.80 | 3 | 24 | 3 |
| Financial Services | 98 | 19.6 | 9.80 | 10 | 79 | 10 |
| Healthcare | 44 | 8.8 | 4.40 | 4 | 33 | 4 |
| Information Technology | 25 | 5.0 | 2.50 | 3 | 19 | 3 |
| Media Entertainment & Publication | 4 | 0.8 | 0.40 | 0 | 4 | 0 |
| Metals & Mining | 20 | 4.0 | 2.00 | 2 | 15 | 2 |
| Oil Gas & Consumable Fuels | 19 | 3.8 | 1.90 | 2 | 15 | 2 |
| Power | 19 | 3.8 | 1.90 | 2 | 12 | 2 |
| Realty | 14 | 2.8 | 1.40 | 1 | 10 | 1 |
| Services | 14 | 2.8 | 1.40 | 1 | 10 | 1 |
| Telecommunication | 11 | 2.2 | 1.10 | 1 | 9 | 1 |
| Textiles | 5 | 1.0 | 0.50 | 1 | 5 | 1 |
| **Total** | **500** | **100.0** | **50.00** | **50** | **395** | **50** |

### Final 50-Company Selection (`SEED = 42`)

| Sector | Symbol | Company Name | ISIN |
|---|---|---|---|
| Automobile and Auto Components | `ARE&M` | Amara Raja Energy & Mobility Ltd. | `INE885A01032` |
| Automobile and Auto Components | `BHARATFORG` | Bharat Forge Ltd. | `INE465A01025` |
| Automobile and Auto Components | `HEROMOTOCO` | Hero MotoCorp Ltd. | `INE158A01026` |
| Automobile and Auto Components | `TIINDIA` | Tube Investments of India Ltd. | `INE974X01010` |
| Capital Goods | `BHEL` | Bharat Heavy Electricals Ltd. | `INE257A01026` |
| Capital Goods | `DATAPATTNS` | Data Patterns (India) Ltd. | `INE0IX101010` |
| Capital Goods | `FINCABLES` | Finolex Cables Ltd. | `INE235A01022` |
| Capital Goods | `GALLANTT` | Gallantt Ispat Ltd. | `INE297H01019` |
| Capital Goods | `GRSE` | Garden Reach Shipbuilders & Engineers Ltd. | `INE382Z01011` |
| Capital Goods | `JWL` | Jupiter Wagons Ltd. | `INE209L01016` |
| Capital Goods | `TIMKEN` | Timken India Ltd. | `INE325A01013` |
| Chemicals | `ATUL` | Atul Ltd. | `INE100A01010` |
| Chemicals | `DEEPAKFERT` | Deepak Fertilisers & Petrochemicals Corp. Ltd. | `INE501A01019` |
| Chemicals | `FLUOROCHEM` | Gujarat Fluorochemicals Ltd. | `INE09N301011` |
| Construction | `CEMPRO` | Cemindia Projects Ltd. | `INE686A01026` |
| Construction Materials | `ULTRACEMCO` | UltraTech Cement Ltd. | `INE481G01011` |
| Consumer Durables | `ASIANPAINT` | Asian Paints Ltd. | `INE021A01026` |
| Consumer Durables | `BATAINDIA` | Bata India Ltd. | `INE176A01028` |
| Consumer Services | `CARTRADE` | Cartrade Tech Ltd. | `INE290S01011` |
| Consumer Services | `NAUKRI` | Info Edge (India) Ltd. | `INE663F01032` |
| Fast Moving Consumer Goods | `GILLETTE` | Gillette India Ltd. | `INE322A01010` |
| Fast Moving Consumer Goods | `UBL` | United Breweries Ltd. | `INE686F01025` |
| Fast Moving Consumer Goods | `UNITDSPR` | United Spirits Ltd. | `INE854D01024` |
| Financial Services | `ABCAPITAL` | Aditya Birla Capital Ltd. | `INE674K01013` |
| Financial Services | `BAJAJHLDNG` | Bajaj Holdings & Investment Ltd. | `INE118A01012` |
| Financial Services | `BSE` | BSE Ltd. | `INE118H01025` |
| Financial Services | `CAMS` | Computer Age Management Services Ltd. | `INE596I01020` |
| Financial Services | `HDFCAMC` | HDFC Asset Management Company Ltd. | `INE127D01025` |
| Financial Services | `ICICILIFE` | ICICI Life Insurance Ltd. | `INE726G01019` |
| Financial Services | `M&MFIN` | Mahindra & Mahindra Financial Services Ltd. | `INE774D01024` |
| Financial Services | `MANAPPURAM` | Manappuram Finance Ltd. | `INE522D01027` |
| Financial Services | `MCX` | Multi Commodity Exchange of India Ltd. | `INE745G01043` |
| Financial Services | `UCOBANK` | UCO Bank | `INE691A01018` |
| Healthcare | `ASTERDM` | Aster DM Quality Care Ltd. | `INE914M01019` |
| Healthcare | `COHANCE` | Cohance Lifesciences Ltd. | `INE03QK01018` |
| Healthcare | `GRANULES` | Granules India Ltd. | `INE101D01020` |
| Healthcare | `NATCOPHARM` | NATCO Pharma Ltd. | `INE987B01026` |
| Information Technology | `HCLTECH` | HCL Technologies Ltd. | `INE860A01027` |
| Information Technology | `TATAELXSI` | Tata Elxsi Ltd. | `INE670A01012` |
| Information Technology | `ZENSARTECH` | Zensar Technolgies Ltd. | `INE520A01027` |
| Metals & Mining | `GRAVITA` | Gravita India Ltd. | `INE024L01027` |
| Metals & Mining | `VEDL` | Vedanta Ltd. | `INE205A01025` |
| Oil Gas & Consumable Fuels | `HINDPETRO` | Hindustan Petroleum Corporation Ltd. | `INE094A01015` |
| Oil Gas & Consumable Fuels | `MGL` | Mahanagar Gas Ltd. | `INE002S01010` |
| Power | `ADANIPOWER` | Adani Power Ltd. | `INE814H01029` |
| Power | `POWERGRID` | Power Grid Corporation of India Ltd. | `INE752E01010` |
| Realty | `OBEROIRLTY` | Oberoi Realty Ltd. | `INE093I01010` |
| Services | `INDIGO` | InterGlobe Aviation Ltd. | `INE646L01027` |
| Telecommunication | `TEJASNET` | Tejas Networks Ltd. | `INE010J01012` |
| Textiles | `PAGEIND` | Page Industries Ltd. | `INE761H01022` |