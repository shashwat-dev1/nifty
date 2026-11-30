# Selected-day NIFTY market view

Both KP and SBC show the same `MarketDay` panel beneath their date/time controls. It displays provider daily open/close, the open-to-close index movement, the latest stored candle at or before the selected time, and a full-day candlestick chart. The selected time is marked on the chart. Changing time within a day reuses the cached daily response.

`GET /api/market-day?day=YYYY-MM-DD` reads the existing NIFTY daily and one-minute archive. Provider daily close remains distinct from a 15:15 candle close or the last stored minute. Current-day close is not presented as finalized. Valid close-only historical records can display a close without fabricating an open. Invalid OHLC values and future candles are excluded.

The chart uses actual candle-close timestamps and genuine 1/5/15-minute OHLC aggregation. Missing minute windows are not filled, and a daily candle is never expanded into an intraday price path. No forecasting endpoint or large Plotly bundle is needed for this panel. Exact market holidays/session completeness are not inferred from absent candles.

## Private missing-day recovery

The original archive lacked 2026-11-27. Upstox returned one daily and 375 minute candles for the verified `NSE_INDEX|Nifty 50` instrument. The recovered day has open 25,839.25, daily close 25,607.20, and 15:15 candle close 25,593.85.

The owner CLI `publish_market_day.py YYYY-MM-DD` retrieves completed historical days using the existing local credential, validates instrument, timezone, date and OHLC values, and stores source response hashes with a local private supplement. Originals are preserved under `archive/market-day-source`. It does not overwrite the production research database or run downloads from a tester's request.

`--publish` transfers that day to the private Firestore `research_market_days` collection using the existing server credential. `--use-saved --publish` publishes an already verified recovery. Client-side Firestore rules stay unchanged. Render reads missing-day supplements server-side, verifies the SHA-256, rejects date/instrument errors and duplicates, and caches the result. API access remains protected by the existing signed session and backend credential.

Source workbooks, raw responses, recovered prices and credentials are not committed to the public repository. No bulk archive snapshot, ML model or approval policy is changed.

## Verification

Tests cover daily-vs-minute-close distinction, missing-data states, current/future dates, close-only records, invalid OHLC, duplicate/wrong-instrument supplements and the recovered provider day. Browser checks on both pages verify the 2026-11-27 prices and selected time, graph interval switching, same-day caching, narrow viewports and no substituted chart on a missing date.
