# InvestoAI — Growth stocks by price

Run `python investoai/server.py` from the repository root to read .cache/investoai/screen.csv if present or preview fictional examples at http://127.0.0.1:8510. Verify with `python -m unittest discover -s investoai`. Only the public assets and a derived response are served. The browser stores saved symbols on the device.

## Render

Use the root Blueprint for the existing InvestoAI service or `investoai/render.yaml` for a separate service. Run this as a Python web service, not a static site. The build installs `investoai/requirements.txt` and the start command is `gunicorn --chdir investoai --bind 0.0.0.0:$PORT --threads 4 server:app`.

Set `PRICE_SOURCE=bharatstock` and enter `BHARATSTOCK_API_KEY` only in the Render service's secret environment settings. No other services or database are required. Use a paid subscription appropriate for the intended public use and confirm the [BharatStock terms](https://bharatstockapi.com/terms) apply to the product. Disable public access if permissions lapse. Render never falls back to examples.

The server reads the [screener endpoint](https://bharatstockapi.com/reference) for every available NSE and BSE page, ordered by market capitalisation. It excludes stale records and ranks a single session after 17:00 IST, accepting a provider date up to seven calendar days old. At least 10 companies and 75% of eligible recent listings must share the eligible trading date. Companies with a positive price and both growth figures form the comparison set. The score averages revenue and profit growth percentiles. Only positive year-over-year growth on both metrics qualifies. Top Stocks shows all matches in three scrollable rankings. The recovery and growth detail screens group all matches into eight price bands. The app reads a private CSV from data/investoai/screen.csv on Render, using the disk in the root Blueprint. Set INVESTO_CSV_DIR to override the parent of investoai/. A service without a persistent disk loses the CSV on redeploy. Set PRICE_SOURCE=csv to disable downloads.

## Automatic recovery screen

The first visit starts a background worker. It runs while the web process stays alive, checks every five minutes for the next weekday close at 18:30 IST and catches up after restart. The worker downloads official NSE and BSE final cash-market reports into the private bhavcopy folder. It validates the source, date and size, then matches directory listings to their own exchange and ISIN. Only traded equities with unadjusted closes at all six dates qualify for comparison. Corporate actions can affect the returns. The recovery screen requires negative one-year and six-month returns and positive one-month, one-week and one-day returns. It ranks by monthly return and then daily return.

Only a complete successful calculation replaces recovery.json. The worker retries failed exchange downloads hourly and reuses verified CSV files. On a cold start the bundled recovery.csv contains only derived results. The UI distinguishes saved Bhavcopy rankings from newly calculated results. The included company directory is a separate dated snapshot.

## Financial growth refresh

BharatStock is used independently for financial growth when the API key is present. While the service runs, it checks every five minutes for the weekday session due at 18:30 IST. A missed run is caught up on startup. Each refresh uses one request per page of up to 200 listings on each exchange. It verifies page counts and listing identities before publishing. Listings use exchange and symbol together, so one issuer may appear twice. At least a quarter of each exchange must have valid prices for the session. Older NSE-only growth samples remain labeled when full data is unavailable. A failed or missing session can get one additional attempt after 05:35 IST the next day. Attempt files prevent duplicate downloads across restarts. The updater validates the temporary CSV before replacing the previous session. The UI labels older results with their date. Only derived rankings reach the browser.

The penny toggle selects the first three price brackets below INR 50. The dropdown uses industries when present and otherwise provides sector filters.

## AI news

Install the dependencies with `python -m pip install -r investoai/requirements.txt`. The server reads English RSS headlines from Economic Times, Mint and Google News. A background task checks for updates every 30 minutes while the app is running. Set `NEWS_ENABLED=false` to pause ingestion. CSV-only mode also pauses network access.

The first run downloads the pinned Apache-2.0 [TinyLens financial sentiment model](https://huggingface.co/tinylens/financial-sentiment-small) and tokenizer, verifies SHA-256 hashes and runs inference locally on CPU. News requires no hosted AI API key. The private SQLite file `news.sqlite3` lives beside the saved market CSV. Keep that folder on a persistent volume to retain headlines across deployments. SQLite stores matched headlines, source links, publication times, the model revision and sentiment scores for 30 days.

News Leaders considers the last 72 hours. Exact normalized headlines count once. The model estimates overall headline tone and cannot reliably assign different sentiment to multiple companies in one headline. The matcher skips ambiguous matches it detects. Read the linked source to verify the context.
