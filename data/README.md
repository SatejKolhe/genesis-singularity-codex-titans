# Data Pipeline

Python pipeline for scraping, cleaning, adjusting (splits/bonuses), validating, and storing NSE daily market data.

## Storage Layout
- `data/raw/` — Raw downloaded NSE files (gitignored; never committed).
- `data/processed/` — Cleaned, adjusted datasets (e.g., `prices.csv`) consumed by `backtester/` and `research/`.

## How to Run
<!-- Add setup, scraping, cleaning, and storage commands once implemented -->