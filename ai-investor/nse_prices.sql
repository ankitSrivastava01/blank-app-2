-- Run once with the role that will own the price data, outside exposed API schemas.
CREATE SCHEMA IF NOT EXISTS investo_prices;
REVOKE ALL ON SCHEMA investo_prices FROM PUBLIC;
CREATE TABLE IF NOT EXISTS investo_prices.nse_daily_prices (
    session text NOT NULL, isin text NOT NULL, series text NOT NULL,
    symbol text NOT NULL, name text NOT NULL,
    open double precision, high double precision, low double precision,
    close double precision NOT NULL CHECK (close > 0), previous_close double precision,
    volume bigint NOT NULL CHECK (volume >= 0), traded_value double precision,
    PRIMARY KEY (session, isin, series)
);
CREATE INDEX IF NOT EXISTS nse_price_history ON investo_prices.nse_daily_prices(isin, session);
