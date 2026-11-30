# SBC workspace

The existing KP workspace remains at `/`. The separate SBC workspace is at `/SBC`, behind the same cloud login. The KP header links to it.

## Method

`sbc_engine.py` ports the supplied workbooks' formulas. Swiss Ephemeris uses Lahiri sidereal longitudes, **true nodes**, Ketu opposite Rahu, and four-decimal longitude rounding before the workbook's 27-equal-nakshatra and pada formulas. The supplied 28-entry grid supplies the three Vedha targets; Abhijit remains a grid target, not an additional equal longitude division. No self hits. A source hits a reference once for each matching front/diagonal target, plus a shared-nakshatra hit. Score = sign × direct/retrograde weight × hits. Nodes are displayed Direct, matching VBA. Saturn's retrograde weight is 2.5. Threshold boundaries are copied exactly, including neutral `score > -1`.

Select any subset of reference grahas. By default **all nine sources affect those references**, preserving the workbook's per-reference scores. An explicit alternate mode restricts source grahas to the selected subset. The selected-reference average divides the sum by the selected reference count, never by nine unless all nine are selected.

Exact mode requires every selected graha to match every checked field. Partial mode requires at least the chosen number of selected grahas to match every checked field. Available fields: nakshatra, net score, motion, angular longitude tolerance. Longitude distance wraps through 360°. No hidden relaxation, probability, or market-price inference is applied.

## Coverage and validation

Initial private archive: 23,482 observations, two per calendar day (09:15 / 15:15 IST), 1995-01-01 through 2027-02-22. Generated 2026-11-30. **Historical searches stop before the selected calendar day and at the historical coverage cutoff, 2026-11-30.** Future records are not historical evidence. Weekends/holidays are included in the astronomy archive, not certified as exchange sessions. The selected day is calculated every 15 minutes from 09:15 through 15:30. The outlook calculates the next 60 weekdays at the workbook's two observation times, retaining exchange holidays as the workbook does.

Both dashboard snapshots plus all 1,080 saved forecast-detail rows were independently recalculated: **1,098 graha rows, zero nakshatra/score mismatches**. The saved workbook forecast is September–November 2026; the UI recalculates the outlook relative to the selected date rather than calling that old saved table a future forecast. Source SHA-256 values, ephemeris checksums, configuration, generation timestamp and parity evidence are stored with the private archive.

These are astronomical research scores and formula labels, not learned NIFTY prices, up/down return frequencies, calibrated probabilities, or validated trading signals. Matching summary counts describe positive/negative/zero **SBC scores** only. Repeated slots are dependent. No KP/ML approval gates are changed.

## Refresh and private deployment

1. Run `.venv\Scripts\python build_sbc_archive.py "<workbook-folder>" "<Swiss-ephemeris-folder>"`. This reads workbooks without executing macros and refuses mismatching configurations or failed workbook parity. Originals are not modified.
2. Set `FIREBASE_SERVICE_ACCOUNT_JSON` in this process from the existing service-account file, without printing it. Run `.venv\Scripts\python publish_sbc_data.py`. This publishes an immutable checksummed SBC snapshot and its current manifest to private Firestore.
3. Deploy code normally. Render bootstrap restores SBC separately from the KP snapshot. The ZIP loader accepts only three exact filenames and a verified checksum. Raw workbooks and derived research data remain outside public Git. Vercel rewrites `/SBC` to the SPA and proxies only the authenticated SBC research endpoints.

The archive cutoff is explicit; rebuilding is required to advance historical coverage beyond it. The page can calculate arbitrary supported dates (1995–2100) from verified ephemeris files. It never silently claims that unindexed times or dates were searched.

## Checks

Tests cover self-hit exclusion, motion weights, angular matching, arbitrary graha selection, selected-only contribution scope, exact/partial fields, invalid/empty selections, source parity evidence, real API/archive/matched-day consistency, future-date exclusion, protected cloud forwarding and private snapshot extraction restrictions. Browser checks cover date/time selection, graha checkboxes, exact/partial searches, selected-only scope, matched-day graphs and mobile overflow. No source workbook is edited.
