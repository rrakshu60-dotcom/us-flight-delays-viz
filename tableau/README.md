# Tableau workbook: `FlightDelays.twbx`

A packaged Tableau workbook with the data inside as Tableau Hyper extracts, so it needs no setup and can be
saved straight to Tableau Public. Open it in **Tableau Desktop or Tableau Public
2024.2 or later** (Tableau Public is free; newer versions upgrade the file when it opens). To publish it, use *File → Save to Tableau Public*.

**Two copies.** `FlightDelays.twbx` carries Hyper extracts for Tableau Public. `FlightDelays_live.twbx` is the same
workbook connected straight to the packaged CSVs. If your Tableau cannot open the extracts, open the live copy, then
use *Data → (each data source) → Extract Data… → Extract* before *Save to Tableau Public*.

## Contents
| Sheet | What it shows | Source extract |
|---|---|---|
| KPI On-time / KPI Flights / KPI Cancelled | headline numbers | `kpis.csv` |
| Delay by hour | on-time rate by scheduled departure hour, one line per airline, highlight-and-grey | `by_carrier_hour.csv` |
| Cascade | share of delay minutes by cause for each hour (area, cause colours from config) | `by_hour_cause.csv` |
| Weekday x hour | heatmap of the share of flights not on time | `by_weekday_hour.csv` |
| Airlines | on-time rate per airline, sorted, with Wilson CI and gap vs network in the tooltip | `by_carrier.csv` |
| Cause share | share of all delay minutes by cause | `by_cause.csv` |
| Cause by airline | delay minutes per scheduled flight, stacked by cause | `by_carrier_cause.csv` |
| Season | on-time rate by month, one line per airline | `by_carrier_month.csv` |
| Cancellations | cancellations by month, stacked by reason | `cancellations_by_month_reason.csv` |
| Airport map | symbol map, size = flights, colour = share of departures delayed | `by_airport.csv` |
| Long tail | share of flights by arrival-delay bucket | `delay_distribution.csv` |

- **Dashboard** *Why flights run late*: KPI tiles, the hour and heatmap views, airlines, causes by airline, and the map.
- **Story** (optional, about 5 minutes): *Story → New Story*, then drag the sheets in the order of
  [`dashboard_spec.md`](dashboard_spec.md) §3 and use the headlines in `reports/narrative.json` as captions.
- **Parameter** *p Highlight Airline* drives the `Highlight` calculated field. Show the parameter control and pick an
  airline: it turns blue on every sheet and the rest turn grey.
- Rates are calculated fields of the form `SUM([on_time]) / SUM([flights])`, so they stay correct at any level of
  detail. `tests/test_tableau_workbook.py` checks that these formulas reproduce the pipeline's KPIs exactly.

## How it is built
`python tableau/build_workbook.py` (also run by `run_pipeline.py`) writes the workbook from:

| Workbook part | Source |
|---|---|
| data sources and column types | `tableau/data/*.csv` |
| parameter list of airlines | `by_carrier.csv` |
| cause and cancellation colours, threshold | `config/settings.json` |
| sheet titles and story captions | `reports/narrative.json` |
| palettes | the same values as `Preferences.tps` |

**File format.** The XML follows what Tableau Desktop 2025.1 writes when it saves a workbook: version `18.1` with
its feature manifest, and every CSV column listed in the connection, the metadata records and the object graph. It is
also checked against Tableau's published workbook schema
([tableau/tableau-document-schemas](https://github.com/tableau/tableau-document-schemas)), where the only differences
are the ones that schema documents between 2025.x and 2026.1. The tests also check that
every shelf, encoding and sort reference resolves to a declared field, that calculated fields use existing columns, that
dashboards and windows reference real sheets, and that the packaged CSVs match the connections.

## Finishing touches (optional, about 15 minutes in Tableau)
Some details in [`dashboard_spec.md`](dashboard_spec.md) are quicker to add in Tableau than to generate:
- the network-average reference line on *Delay by hour* and *Airlines*, and the dual-axis CI bar on *Airlines*;
- filters: weekday × hour cells under the minimum flight count, and the ranked-airport filter (`ranked` column) on the map;
- the highlight action from *Airlines* to the other sheets, and the phone layout.

Save over `FlightDelays.twbx` when you are done. Note that rerunning `build_workbook.py` regenerates the file from
scratch, so keep a copy of any hand edits.
