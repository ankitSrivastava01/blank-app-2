# InvestoAI — Growth stocks by price

Run `python stock-scout/server.py` from the repository root to preview fictional examples at http://127.0.0.1:8510. Verify with `python -m unittest discover -s stock-scout`. Only the public assets and a derived response are served. The browser stores saved symbols on the device.

## Render

Use the root Blueprint for the existing InvestoAI service or `stock-scout/render.yaml` for a separate service. Run this as a Python web service, not a static site. The build installs `stock-scout/requirements.txt` and the start command is `gunicorn --chdir stock-scout --bind 0.0.0.0:$PORT --threads 4 server:app`.

Set `PRICE_SOURCE=bharatstock` and enter `BHARATSTOCK_API_KEY` only in the Render service's secret environment settings. No other services or database are required. Use a paid subscription appropriate for the intended public use and confirm the [BharatStock terms](https://bharatstockapi.com/terms) apply to the product. Disable public access if permissions lapse. Render never falls back to examples.

The server reads the [screener endpoint](https://bharatstockapi.com/reference) for up to 200 NSE companies ordered by market capitalisation. It excludes stale records and ranks a single session after 17:00 IST, accepting a provider date up to seven calendar days old. At least 10 companies and 75% of the response must share the eligible trading date. Companies with a positive price and both growth figures form the comparison set. The score averages revenue and profit growth percentiles. Only positive year-over-year growth on both metrics qualifies. Eight price ranges are shown, with three matches per category by default. Derived screens are cached in memory for 30 minutes. Failed refreshes pause for five minutes. The public formula dialog documents the scoring and labels. The API has no news activity field in the screener.

The Penny stocks toggle selects shares below ?50 across three brackets with boundaries at ?10 and ?25. The server requests up to 200 additional companies using the price.lt.50 filter and removes overlap with the primary screen. If the provider rejects or ignores that filter, the UI indicates limited coverage. Scores use the combined comparison set and stay fixed while filtering.

The industry dropdown also lists sectors when distinct. Missing industries are looked up from BharatStock company profiles in the background, at most one request per second. Each newly qualifying symbol may need a separate request per server process. Successful lookups stay in memory until restart. The browser checks for updates once a minute. Search and filters work in both Discover and Watchlist.

The application does not serve the former raw-price viewer, CSV, database, or Streamlit dashboard. Deploy only this server and verify `/health` and `/api/screen` after activation.
