# InvestoAI — Growth stocks by price

Run `python stock-scout/server.py` from the repository root to read .cache/investoai/screen.csv if present or preview fictional examples at http://127.0.0.1:8510. Verify with `python -m unittest discover -s stock-scout`. Only the public assets and a derived response are served. The browser stores saved symbols on the device.

## Render

Use the root Blueprint for the existing InvestoAI service or `stock-scout/render.yaml` for a separate service. Run this as a Python web service, not a static site. The build installs `stock-scout/requirements.txt` and the start command is `gunicorn --chdir stock-scout --bind 0.0.0.0:$PORT --threads 4 server:app`.

Set `PRICE_SOURCE=bharatstock` and enter `BHARATSTOCK_API_KEY` only in the Render service's secret environment settings. No other services or database are required. Use a paid subscription appropriate for the intended public use and confirm the [BharatStock terms](https://bharatstockapi.com/terms) apply to the product. Disable public access if permissions lapse. Render never falls back to examples.

The server reads the [screener endpoint](https://bharatstockapi.com/reference) for up to 200 NSE companies ordered by market capitalisation. It excludes stale records and ranks a single session after 17:00 IST, accepting a provider date up to seven calendar days old. At least 10 companies and 75% of the response must share the eligible trading date. Companies with a positive price and both growth figures form the comparison set. The score averages revenue and profit growth percentiles. Only positive year-over-year growth on both metrics qualifies. Eight price ranges are shown, with three matches per category by default. The app reads a private CSV from data/investoai/screen.csv on Render, using the disk in the root Blueprint. Set INVESTO_CSV_DIR to override the parent of investoai/. A service without a persistent disk loses the CSV on redeploy. Set PRICE_SOURCE=csv to disable downloads.

The first visit starts the updater. While the service runs, it checks every five minutes for the weekday session due at 18:30 IST. A missed run is caught up on startup. Each update requests the main screen and a penny supplement, with no per-company calls. A failed or missing session can get one additional attempt after 05:35 IST the next day. Attempt files prevent duplicate downloads across restarts. The updater validates the temporary CSV before replacing the previous session. The UI labels older results with their date. Only derived rankings reach the browser.

The penny toggle selects the first three price brackets below ?50. The dropdown uses industries when present and otherwise provides sector filters.
