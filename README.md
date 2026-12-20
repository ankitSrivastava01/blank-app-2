# InvestoAI

InvestoAI screens Indian equities for price recoveries and business growth. All Stocks uses a dated NSE and BSE directory. Each screen shows its own data date.

## Run locally

From the repository root, start the built-in server with Python 3.11 or later.

```sh
python investoai/server.py
```

Open [the local app](http://127.0.0.1:8510). Without a saved market CSV, local development defaults to fictional ranking examples. Set `PRICE_SOURCE=csv` to use saved rankings without downloading data, or `PRICE_SOURCE=bharatstock` to enable updates. Growth updates also require the server-side `BHARATSTOCK_API_KEY`.

## Project layout

- [investoai/](investoai/) contains the application, tests, browser assets and public data snapshots.
- [render.yaml](render.yaml) and [Procfile](Procfile) start the Gunicorn service.
- [streamlit_app.py](streamlit_app.py) and [ai-investor/](ai-investor/) support existing Streamlit deployments. Both launch the same application.

Private reports, API credentials and local caches stay outside version control. See the [data and deployment guide](investoai/README.md) for the refresh schedule and storage settings.

## Public site

See the [publishing checklist](investoai/PUBLISHING.md) for the learning guides, calculator tests, public routes, owner disclosures and optional consent-gated advertising.

## Verify

```sh
python -m unittest discover -s investoai
node --check investoai/public/app.mjs
node --check investoai/public/embed.mjs
```
