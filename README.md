# PingAI Trading Agent

**English** · [简体中文](README.zh-CN.md)

Research markets in plain language, test ideas against historical data, and manage strategies built from backtested rules. **Yahoo Finance** provides market data and news out of the box. Trading is disabled by default and limited to **Hyperliquid Testnet**.

[Quick start](#quick-start) · [Configuration](#configuration) · [Features](#features) · [Architecture](#architecture) · [Local development](#local-development)

## Quick start

Install Git, Docker with Compose v2 or later, Python 3, and Make. Docker installs the application dependencies during the build. The first build also downloads a 120 MB model for local semantic search.

**1. Clone the repository and create your configuration**

```sh
git clone https://github.com/gongye19/pingai-trading-agent.git
cd pingai-trading-agent
make setup
```

**2. Choose what to enable**

For charts and news, skip to step 3. For AI chat, set `LLM_API_KEY` in the root `.env` file. See [Configuration](#configuration) for other options.

**3. Start the services with Docker Compose**

```sh
make up
make ps
```

Once the database, API, and web service are ready, open the [workspace](http://localhost:3000/#overview). The `migrate` container exits after applying database migrations. To check the API, run the following command and look for `"api":"ready"` in the response.

```sh
curl -fsS -H 'X-PingAI: workspace' http://localhost:3000/api/status
```

Use `make logs` to troubleshoot startup and `make down` to stop the services while keeping the data volume. The [setup and maintenance guide](docs/guide.md#部署与维护) covers running without Make, changing ports, and backing up data.

## Configuration

`make setup` creates `.env` in the repository root from [`.env.example`](.env.example) and preserves existing values. Run `make up` again after editing the file.

| Feature | Where to configure it | Default behavior |
| --- | --- | --- |
| Prices, symbol search, and news | No API key required | Yahoo Finance |
| AI chat and research | `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | Zhipu GLM preset. AI stays offline without a key. |
| Alpha Vantage | `ALPHA_VANTAGE_API_KEY` and the options below | Optional earnings, prices, and news |
| Treg | `TREG_TOKEN` and optionally `TREG_ORG` | Optional web search for research |
| Testnet account | Settings → Connections | Optional. Enter your main account’s public address for read-only access. |
| Web port | `WEB_PORT` | Local access only at `127.0.0.1:3000` |

**AI model**

The default model only needs an API key. If you change the endpoint or model, check that it supports streaming, tool calls, and the GLM request parameters used by PingAI.

```dotenv
LLM_API_KEY=
LLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4
LLM_MODEL=glm-4.7-flash
```

**Optional data sources**

Uncomment the relevant lines in `.env` and supply your own credentials. When Alpha Vantage pricing is enabled, PingAI tries it first for supported public symbols. It falls back to Yahoo Finance on timeouts, rate limits, or gaps in the requested date range. Model and data providers may charge for requests.

```dotenv
# Basic Alpha Vantage access
ALPHA_VANTAGE_API_KEY=
ALPHA_VANTAGE_PRICES=1
ALPHA_VANTAGE_EARNINGS_ONLY=1

# For intraday prices and news with an eligible subscription,
# set ALPHA_VANTAGE_EARNINGS_ONLY above to 0 and uncomment the next line.
# ALPHA_VANTAGE_PREMIUM=1

# Treg web search
TREG_TOKEN=
# TREG_ORG=
```

**Wallets and secrets**

Research and backtesting work without a wallet. To trade on Testnet, [authorize an API Wallet](docs/modules/execution.md#浏览器钱包授权) and review the proposed action. Immediate orders require individual approval. Once approved, conditional orders and strategies can execute automatically under their rules.

Keep `.env` out of Git. Never enter a private key or recovery phrase in the web app or chat. Back up the generated `POSTGRES_PASSWORD` and `PINGAI_AGENT_KEY` securely with your data. The first protects database access. The second encrypts Testnet agent keys.

## Features

| Workspace | What you can do |
| --- | --- |
| Overview | Add companies or tickers to your watchlist, switch chart ranges, and read news with source links. |
| AI Workspace | Ask questions in plain language and follow streamed answers, tool progress, and citations. |
| Signals / Tracking | Schedule research, set price alerts, and manage one-time conditional orders that can trigger after approval. |
| Experiments / Strategies | Test hypotheses, compare backtest returns and drawdowns, and review strategies and run history. |
| Trading Account | Check balances, positions, and orders. Review proposed Testnet trades. |

With AI enabled, try asking [AI Workspace](http://localhost:3000/#ai) “Did BTC outperform ETH over the past 90 days?” Open Experiments to inspect the result and its data sources.

## Architecture

The browser reaches FastAPI through a same-origin Next.js proxy. The API stores jobs in PostgreSQL. A background worker runs alerts and experiments and reconciles orders. PingAI uses pgvector to retrieve workspace memories.

```text
pingai-trading-agent/
├── frontend/               Next.js · TypeScript
│   ├── app/                Pages and same-origin API proxy
│   ├── components/         Workspace UI and interactions
│   └── lib/                HTTP clients, types, and shared logic
├── backend/                Python · uv
│   ├── app/
│   │   ├── main.py         FastAPI entry point
│   │   ├── worker.py       Background worker entry point
│   │   ├── api/            HTTP routes
│   │   ├── conversation/   Chat, tool calls, and approvals
│   │   ├── market/         Market data and symbol lookup
│   │   ├── automation/     Research, alerts, and strategy scheduling
│   │   ├── experiments/    Hypothesis testing and historical backtests
│   │   ├── execution/      Testnet authorization, risk checks, and orders
│   │   └── knowledge/      Memory and semantic search
│   ├── migrations/         Database migrations
│   └── tests/              Backend tests
├── docker/                 Application Dockerfiles
├── docker-compose.yml      Local service configuration
├── scripts/                Environment setup and smoke tests
└── docs/                   User guides and design notes
```

## Local development

To run the application outside containers, install Node.js 24, npm, Python 3.13, uv, Docker, Make, and curl. These steps assume a fresh clone. The development database uses a separate volume from the Compose stack.

```sh
make install     # Run uv sync --locked for the backend and npm ci for the frontend
make db          # Start PostgreSQL 17 with pgvector, apply migrations, and install E5
```

If the Compose stack is running, use `make down` to free its ports and keep its data. Open three terminals in the repository root and run one command in each.

```sh
make api         # Terminal 1 · http://127.0.0.1:8000/docs
make worker      # Terminal 2 · background jobs
make web         # Terminal 3 · http://localhost:3000
```

Stop the development web server before running the checks.

```sh
make check       # Static checks, default tests, and frontend build
make smoke       # Smoke tests
```

**Further reading in Chinese**

[User guide](docs/guide.md) · [Data sources and fallbacks](docs/modules/sources/README.md#选源与回退) · [Architecture](docs/design/architecture.md) · [Documentation and branch history](docs/README.md) · [Changelog](CHANGELOG.md)
