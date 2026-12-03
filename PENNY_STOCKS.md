# Indian market data configuration

InvestoAI uses this feed for Indian Top Stocks and for BSE prices and company details in Stock search. Each listing identifies its exchange because the same company can trade on both.

## Configure a feed

Set these variables in the Streamlit server environment. On Render, set the feed token as a secret. Use `INVESTO_DB_PATH` on the persistent disk for shared market snapshots.

| Variable | Value |
| --- | --- |
| `INVESTO_PENNY_PROVIDER` | `exchange` for delayed cash-equity bhavcopies or `licensed` for an HTTPS service that supplies both exchanges in the format below. |
| `INVESTO_PENNY_DISPLAY_RIGHTS` | Reference to the data agreement or other permission covering this deployment’s NSE and BSE display and caching. The screener leaves market data unavailable while this setting is empty. |
| `INVESTO_PENNY_FEED_URL` | HTTPS base URL of the licensed service, without query parameters or credentials. |
| `INVESTO_PENNY_FEED_NAME` | Provider name shown in the app for a licensed feed. |
| `INVESTO_PENNY_FEED_TOKEN` | Optional bearer token sent only from the server. |
| `INVESTO_PENNY_YAHOO_APPROVED` | Optional permission reference for Yahoo Finance adjusted history in exchange mode. Enable only if the deployment has the applicable rights. |

Exchange mode reads the NSE and BSE final cash-equity reports, uses the existing exchange directory integrations for names, and shows actual closing prices, daily changes, volume, and traded value. The report date identifies the trading session and the app shows its own fetch time separately. Market cap, fundamentals, promoter holdings and pledges, circuit limits, suspension and surveillance require a licensed feed with those fields. A listing absent from a daily trading report has no inferred suspension or surveillance status. [NSE reports](https://www.nseindia.com/all-reports) · [BSE market data](https://marketdata.bseindia.com/) · [NSE data usage policy](https://betanseapi.nseindia.com/static/market-data/nse-data-policy)

## Licensed feed contract

Verify coverage and display rights for both NSE and BSE with the provider. The provider or your backend should return a complete exchange batch so the app can apply filters without issuing a quote request per listing.

- `GET /listings?exchange=NSE` or `BSE` returns an object with `exchange` and a `rows` array. Each row carries `exchange`, `id`, `symbol`, `name`, and `as_of`. Use the NSE symbol as `id`, and the six-digit BSE scrip code as `id`. Use ISO 8601 timestamps with an offset, or an ISO date for end-of-day data.
- Quotes use `price`, `market_cap`, and `traded_value` in INR, `volume` in shares, and `change_pct` in percentage points. Provide the previous-quote comparison on the same exchange. Use JSON `null` for unknown fields.
- Financial rows can include `pe`, `roe_pct`, `roce_pct`, `debt_to_equity` as a multiple, `revenue_growth_pct`, `profit_growth_pct`, and `net_profit` in INR for the latest annual period. Supply `fundamentals_as_of` and `fundamentals_source`. Ownership uses `promoter_pct` as percent of outstanding shares and `pledged_pct` as percent of promoter holdings, with `ownership_as_of` and `ownership_source`.
- Status uses `lower_circuit` and `upper_circuit` in INR, a boolean or null `suspended`, and a string or null `surveillance` such as a documented ASM or GSM stage. Include `status_as_of` and `status_source` for the corresponding notice or official report. [NSE surveillance reports](https://betanseapi.nseindia.com/static/market-data/price-bands-surveillance-actions) · [BSE surveillance circular](https://www.bseindia.com/markets/MarketInfo/DownloadAttach.aspx?attachedId=9ce6001b-bcb5-4d63-a08f-26ab83e2051a&id=20250430-59)
- `GET /history?exchange=BSE&id=...&period=1y` returns `exchange`, `id`, `adjustment` (`splits` or `total_return`), and `rows` with ISO `date` and `adjusted_close` in INR. Include `as_of` when available. The chart uses only adjusted closes. Performance comparisons require a common adjustment basis and shared dates.
- Set `demo: true` for demo data and `stale: true` when you know the feed is stale. Quotes and history default to delayed. Set `delayed: false` only for feeds with current data and the associated display rights. These flags may be set at the exchange-response level, or on listing rows when unset on the response.
- The Top Stocks recovery collector uses finalized daily listings for each exchange. Supply `adjusted_price`, the adjustment basis, at least 21 daily `recent_adjusted_closes` for trend and volume checks, and `recent_volume` as a matching map of dates to traded shares. In `adjusted_return_anchors`, use `1d`, `1w`, `1m`, `6m`, `1y` and `2y` mapped to objects with `date` and `close`. Use the previous trading session for `1d` and the close on or immediately before each calendar reference date for the other periods. All price points must use the same adjustment basis as the latest close. An absent adjusted return stays unavailable.

The app caches listing batches for 15 minutes and requested history for one hour across users. On provider failure it can display an available SQLite snapshot from the past three days with a stale label. Quotes dated four or more calendar days ago are also labeled stale. The app keeps unknown values as N/A and makes no replacement requests for missing fields.

## Company research

Stock search supports NSE and BSE listings without a price cutoff. Search by name or symbol, then select a listing. BSE company profiles and price history use the configured feed where available. On a loopback server, the app can also use saved BSE price histories and financials with source and freshness labels.

For populated company pages, the licensed provider supports `GET /company?exchange=BSE&id=...`. The response must identify the same `exchange` and `id` as the request. The listing batch supplies share price and market cap. The company endpoint can supply the following additional sections.

| Section | Fields |
| --- | --- |
| `profile` | `description`, `sector`, `website` (HTTPS), and arrays of names or descriptions in `products_services`, `management`, and `promoters`. Supply `source`, `as_of` and `updated_at`. For ownership, supply `promoter_pct`, `public_pct`, `institutional_pct`, and `pledged_pct` as a percentage of promoter holdings, with `ownership_source`, `ownership_as_of` and `ownership_updated_at`. |
| `statements.annual`, `statements.quarterly` | Arrays of rows with `period_end` as a date, ISO `currency`, accounting `basis` such as Consolidated, `source`, `updated_at` and optional original filing `url`. Monetary values use the currency’s major units. Fields include `revenue`, `net_profit`, `operating_profit`, `operating_margin_pct`, `operating_cash_flow`, `total_debt`, `roe_pct` and `roce_pct`. Quarterly rows must describe single quarters. Use a consistent basis across frequencies and supply six comparable annual periods when available for five-year comparisons. |
| `media`, `disclosures` | Separate arrays with `title`, `publisher`, ISO `published` and the original HTTPS `url`. Disclosures can include a short rights-cleared factual `summary`, a `topic`, and `stage` such as Announced, In progress, Completed, Reported or Withdrawn. Include a stage only when stated in the underlying source. |

Disclosure topics are Results, Orders and order book, Expansion, Acquisition, Products and services, Management changes, Debt, Promoter pledge, Auditor qualification, and Regulatory. Market data approval does not by itself grant rights to copy publisher or filing content. Enable media metadata or company summaries only when the provider grants the applicable rights. The media section links to the publisher and does not fetch full articles. Direct exchange and media-search links are available alongside the feeds.

Deployments with permission to display exchange filing metadata can set `INVESTO_PENNY_EXCHANGE_FILINGS_RIGHTS` to the permission reference. This also enables the app’s existing NSE and BSE filing fetchers, which show titles, dates and original links. [NSE corporate disclosures](https://www.nseindia.com/companies-listing/corporate-filings-announcements) · [NSE shareholding filings](https://www.nseindia.com/companies-listing/corporate-filings-shareholding-pattern) · [BSE corporate disclosures](https://www.bseindia.com/corporates/ann.html)

Year-over-year growth uses the matching quarter or fiscal year within the same currency and accounting basis. CAGR needs comparable annual endpoints with positive values. A change from loss to profit displays as **Turnaround**. The growth table shows reporting periods, sources and update dates, and the price chart is separate. Unavailable fields show as **N/A**.
