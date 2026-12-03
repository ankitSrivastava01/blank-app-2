"""Price recovery metrics derived from comparable adjusted closing prices."""

from datetime import date
from statistics import mean

import pandas as pd


TARGETS = {"1w": pd.DateOffset(weeks=1), "1m": pd.DateOffset(months=1), "6m": pd.DateOffset(months=6),
           "1y": pd.DateOffset(years=1), "2y": pd.DateOffset(years=2)}


def price_patterns(listing, today, *, cached_close=False):
    session_day = listing.get("session") or (listing.get("as_of") or "")[:10]
    if not session_day or (not listing.get("adjustment") and not cached_close):
        return None
    session = pd.Timestamp(session_day)
    if ((today - session.date()).days not in range(15 if cached_close else 8) or listing.get("demo")
            or listing.get("reported_suspended") or listing.get("market_status") in ("Open", "Pre-open", "Halted")):
        return None
    series = listing.get("recent_adjusted_closes", {})
    latest = listing.get("adjusted_price") or series.get(session_day)
    if latest is None or latest <= 0:
        return None
    closes = sorted((day, close) for day, close in series.items() if day < session_day)
    anchors = listing.get("adjusted_return_anchors", {})
    returns = {}
    for period, offset in TARGETS.items():
        target = (session - offset).date()
        candidate = anchors.get(period)
        if not candidate:
            point = next(((day, close) for day, close in reversed(closes) if day <= target.isoformat()), None)
            candidate = {"date": point[0], "close": point[1]} if point else None
        if candidate and 0 <= (target - date.fromisoformat(candidate["date"])).days <= 7:
            returns[period] = 100 * (latest / candidate["close"] - 1)
    previous = anchors.get("1d")
    if not previous and cached_close and closes:
        previous = {"date": closes[-1][0], "close": closes[-1][1]}
    if previous and (session.date() - date.fromisoformat(previous["date"])).days <= 7:
        returns["1d"] = 100 * (latest / previous["close"] - 1)

    daily = [*closes, (session_day, latest)]
    recent = [close for day, close in daily if (session.date() - date.fromisoformat(day)).days <= 35]
    average = mean(recent[-20:]) if len(recent) >= 20 else None
    if not returns and average is None:
        return None
    weeks = [recent[-15:-10], recent[-10:-5], recent[-5:]]
    gradual = len(recent) >= 15 and all(min(later) > min(earlier) and max(later) > max(earlier)
                                        for earlier, later in zip(weeks, weeks[1:]))
    previous_range = closes[-20:]
    volumes = listing.get("recent_volume", {})
    volume = volumes.get(session_day, listing.get("volume"))
    former_volumes = [volumes.get(day) for day, _ in previous_range]
    volume_ratio = None
    if volume is not None and len(recent) >= 21 and all(value is not None for value in former_volumes):
        average_volume = mean(former_volumes)
        if average_volume:
            volume_ratio = volume / average_volume
    breakout = False
    if volume_ratio is not None and volume_ratio >= 1.5:
        prior = [close for _, close in previous_range]
        breakout = latest > max(prior) and max(prior) <= 1.12 * min(prior)
    return {"session": session_day, "returns": returns, "sma20": average, "above_sma20": average is not None and latest > average,
            "gradual": gradual, "breakout": breakout, "volume": volume, "volume_ratio": volume_ratio,
            "closes": dict(daily[-90:])}


def matches_recovery(row, six_month_ceiling, one_month_floor, above_average, confirm_all):
    returns = row["returns"]
    return (returns.get("6m", 0) < six_month_ceiling and returns.get("1m", 0) > one_month_floor
            and (not above_average or row["above_sma20"])
            and (not confirm_all or (returns.get("1y", 0) < 0 and returns.get("1w", 0) > 0
                                     and returns.get("1d", 0) > 0)))
