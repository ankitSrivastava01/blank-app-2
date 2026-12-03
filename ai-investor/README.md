# InvestoAI stock research

Search India and US equity listings by company name or symbol. The dashboard also includes Indian price and business screens and a separate US market-movers view.

## Run

```sh
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

Open the home page or `/india` to use the dashboard.

Stock research is open to everyone. Watchlist entries and screener preferences stay available during the current app session. SQLite stores shared listing directories, company fundamentals, and financial statements. The app refreshes each research snapshot on the first request at least 12 days after its last successful fetch. Prices and news continue to refresh more frequently. Set `INVESTO_DB_PATH` to a persistent disk path when hosting the app.

**US Stock Search** uses the SEC EDGAR company and exchange directory. Search by ticker or company name and open a TradingView chart, recent company news, or SEC filings. **US Top Stocks** shows TradingView’s embedded US gainers, losers and most-active lists. Widget coverage and quote delays follow TradingView’s feed. [SEC directory documentation](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) · [TradingView widgets](https://www.tradingview.com/widget/).

Stock search includes NSE Mainboard, NSE SME and BSE equities by default. Use the exchange filter to narrow the directory. Price and daily move filters use the NSE closing report and the configured BSE market feed. Listings without usable prices remain searchable when those filters are clear.

**Top Stocks** has one dropdown for saved price and business screens. Select a result row for supporting data and the session watchlist. The price dropdown includes six-month, one-year and two-year declines, one-month and one-day gains, the 20-session average, and recent recovery. Business growth uses reported NIFTY 50 financials.

**Latest recovery** requires negative adjusted returns over one year and six months and positive adjusted returns over one month, one week and one trading session. Results are ordered by one-month return, then one-day return. Select a result to see recent company headlines. This screen checks final closing data from the configured feed against the expected weekday session, using 17:00 India time as the daily cutoff. Weekday holidays and special trading sessions can leave the screen empty until the next regular session. Coverage refers to listings supplied by the feed.

Top Stocks price screens have sector and inclusive minimum and maximum closing-price filters. The minimum defaults to ₹0 and the maximum defaults to no limit. Both price dropdowns accept multiples of ₹5. Sector labels use the configured feed where available and the official NIFTY 500 industry list by ISIN otherwise. Unclassified listings remain visible under All sectors and can be selected under Sector unavailable.

For local personal research, download the `prices_adjusted` yearly Parquet files covering the session and comparison dates for each exchange from [TejHQ](https://huggingface.co/datasets/tejhq/indian-markets). Run `python ai-investor/market_research.py <folder> <session-YYYY-MM-DD>` from the repository root. The importer checks each available NSE EQ/BE/BZ and BSE A/B/T listing with an issuer ISIN. It requires a trade on the exact previous session for the daily return and allows up to seven calendar days before each longer comparison date. It counts dual listings by exchange. The snapshot is visible only on a loopback Streamlit server outside Render and only for the expected session. This research dataset does not grant redistribution rights.

Buy and sell research candidates use recent headline tone with reported growth or weakness. Additional views track year-over-year revenue growth, profit improvement with stable or rising operating margins, losses narrowing or turning into profit, and operating cash flow improving to at least the level of positive net profit. The price screens cover the licensed feed’s NSE and BSE listings. **Recent price recovery** defaults to a six-month return below −12%, a one-month return above +5%, and a close above the 20-session moving average. The stricter recovery filter also requires a negative year and a positive week and trading day.

Gradual recovery compares highs and lows of adjusted closes across three successive five-session blocks. A breakout requires a close above the preceding 20-session range, a range no wider than 12% of its low, and volume at least 1.5 times its prior 20-session average. The price results show source coverage, volume, charts, recent results and noteworthy company news where available.

Top Stocks reads precomputed ranking order and evidence from SQLite. From the repository root, run `python ai-investor/precompute_top_stocks.py` to update the snapshot. An approved `licensed` feed supplies adjusted prices, financial statements and news. The localhost preview can use previously saved daily closes and labels their source and historical dates. Missing comparison periods remain unavailable. Pass `--cached-only` to use saved data explicitly. The optional `--watch` process repeats the calculation every 24 hours, or at the positive whole-hour interval in `INVESTO_TOP_REFRESH_HOURS`. Run the collector with the app’s `INVESTO_DB_PATH` so both use the same database. [Licensed feed setup](../PENNY_STOCKS.md#configure-a-feed).

**Why it moved** compares the latest completed daily close with the previous session, the same-session NIFTY 50 move and recent volume. The evidence window ends at the close, so later headlines do not appear as possible drivers.

**Company news** shows a seven-day brief with links to press coverage and NSE announcements. You can generate an Ollama summary of the latest items together or select one. **Financial reports** explains available quarterly or annual statement figures and links to NSE filings. **AI guidance** supports company questions, a fundamentals comparison, a screener that previews interpreted filters before applying them to tracked NSE stocks, and RBI, FII/DII and sector context. These local AI tools use Ollama with `qwen3:4b-instruct` by default.
