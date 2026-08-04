# Crypto Sentinel — 链上情报哨兵 + 期权交易助手

A lightweight, **dependency-free** crypto market intelligence pipeline: monitor on-chain whale flows, stablecoin depegs, DeFi TVL, prediction-market signals and BTC options volatility — then act with a disciplined, rules-based options-selling playbook.

> Designed to be driven by an LLM agent loop: the scanner stays **silent when nothing crosses threshold** and emits structured alerts when something does. Pure Python stdlib — no pip installs, no API keys required for the public signals.

## Why this exists

Most retail traders react to noise. This pipeline is built for the opposite — a three-stage agent loop:

```
┌─────────────┐    raw data     ┌─────────────┐   scenario report   ┌─────────────┐
│  SENTRY     │ ──────────────▶ │  ANALYST    │ ──────────────────▶ │  DECIDER    │
│  collect    │  threshold-gated│  actuarial  │  probabilities, CI  │  execute    │
│  (scanner)  │  🔴/🟡 alerts   │  risk model │  sensitivity        │  (playbook) │
└─────────────┘                 └─────────────┘                     └─────────────┘
   every N hours                   human/LLM                          rules-based
```

Most of the value is in the discipline: **collect without emotion → analyze with probabilities → execute with fixed rules**.

## Components

### `sentry/scanner.py` — on-chain & macro scan (runs in ~30s, stdlib only)

| Signal | Source | Threshold / behavior |
|---|---|---|
| BTC / ETH price | CoinGecko | baseline |
| Stablecoin peg deviation | CoinGecko | ≥±3% depeg alert |
| Aave TVL | DeFiLlama | trend watch |
| Polymarket key markets | Gamma API | watchlist |
| BTC options DVOL (vol regime) | Deribit public | vol regime alert |
| BTC whale transfers | mempool.space | ≥100 BTC 🔴 / ≥500 BTC 🔴 mega |
| Exchange-internal flows | embedded hot/cold wallet list | **silenced** (not news) |
| Exchange withdrawals / deposits | same list | 🟡 graded |

Key behaviors:

- **Incremental stateful scan** — only processes new blocks since the last run (`state.json`).
- **Anti-noise classification** — exchange-internal transfers are the majority of big BTC flows; they are classified and silenced. Only market-moving flows (unknown whale moves, withdrawals) alert.
- **Silent-by-default** — quiet scan = empty stdout (watchdog-friendly); triggered scan = structured alert text.
- **Optional local log** — append per-week markdown log via `SENTRY_LOG_DIR`.

### `deribit/client.py` — Deribit trading assistant (stdlib only)

```
python3 client.py account BTC           # account summary (private)
python3 client.py positions             # open positions (private)
python3 client.py orderbook SOL_USDC-PERPETUAL
python3 client.py ticker BTC-PERPETUAL
python3 client.py funding BTC           # funding rate
python3 client.py simulate '{"symbol":"SOL_USDC-PERPETUAL","side":"sell","amount":100}'
python3 client.py place_order '{"instrument_name":"BTC-PERPETUAL","amount":10,"type":"limit","price":60000}'
python3 client.py cancel_all
```

- **`simulate` is the star**: computes margin, fees, funding cost and ±10% P&L scenarios **without placing any order** — check the math before you commit capital.
- Credentials come from environment variables — **never hardcoded** (see `.env.example`).

## Quick start

```bash
git clone <repo-url> && cd crypto-sentinel

# 1. On-chain scan — no credentials needed
python3 sentry/scanner.py

# 2. Deribit public data — no credentials needed
python3 deribit/client.py ticker BTC-PERPETUAL
python3 deribit/client.py simulate '{"symbol":"SOL_USDC-PERPETUAL","side":"sell","amount":100}'

# 3. Deribit private calls — set env vars (see .env.example)
export DERIBIT_CLIENT_ID=... DERIBIT_CLIENT_SECRET=...
python3 deribit/client.py account BTC
```

Requires Python 3.8+ (stdlib only; `certifi` optional for TLS).

## Design notes

- **Dependency-free**: `urllib` + `json` + stdlib. Runs anywhere.
- **Risk-first**: `simulate` before `place_order`; the options playbook is rules-based, not discretionary.
- **Anti-noise**: silent by default; alerts only when the market actually does something.
- **Stateful**: remembers the last scanned block — restart-safe.

## Playbook & templates

- `deribit/sell_put_rent.md` — selling puts as a rent-yield strategy: entry rules, sizing, exit triggers, tail-risk handling.
- `analysis/report_template.md` — the actuarial report format used by the ANALYST stage: completeness level, scenario table, uncertainty declaration.

## License

MIT — use it, fork it, learn from it. **Not financial advice.**
