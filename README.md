# genesis-singularity-codex-titans
Genesis 2.0 Singularity FinTech Track - Team Codex Titans

End-to-end quantitative trading system: NSE daily data pipeline and backtester (Python) plus limit order book exchange simulation and market-making bots (C++).

## Repository Structure
| Folder | Stack | Description |
| :--- | :--- | :--- |
| `data/` | Python | NSE scraping, cleaning, split/bonus adjustments, validation, and storage |
| `backtester/` | Python | Historical backtesting engine and strategy evaluation |
| `exchange/` | C++ | Limit order book and simulated matching engine |
| `bots/` | C++ | Market-making and trading bots |
| `research/` | Python / C++ / Docs | Exploratory analysis, strategy research, C++ prototypes, and paper notes |

See [`VALIDATION.md`](./VALIDATION.md) for component sign-offs and audit logs.

## Team Sheet
| Name | GitHub Handle | Builder Components | Validator Components |
| :--- | :--- | :--- | :--- |
| Tirth Mungalpara | @tirthmungalpara232 | `data/`, `backtester/`, `research/` | `exchange/`, `bots/` |

| Satej Kolhe | @SatejKolhe | `exchange/`, `bots/` | `data/`, `backtester/`, `research/` |
<!-- Add your row via a Pull Request -->