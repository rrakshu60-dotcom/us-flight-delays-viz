# Tableau workbook: `FlightDelays.twbx`

**Live on Tableau Public:** [dashboard](https://public.tableau.com/app/profile/rakshitha.s5514/viz/FlightDelays_17963782313730/Whyflightsrunlate) and [story](https://public.tableau.com/app/profile/rakshitha.s5514/viz/FlightDelays_17963782313730/Thestory).

![Dashboard](../screenshots/tableau_dashboard.jpg)

A packaged Tableau workbook with the data inside as Hyper extracts, so it needs no setup. Open it in Tableau Desktop or Tableau Public 2024.2 or later. Tableau Public is free, and newer versions upgrade the file when they open it. To publish it, use *File, Save to Tableau Public*.

`FlightDelays_live.twbx` is the same workbook connected straight to the packaged CSVs instead of extracts. Use it if your Tableau version cannot read the extracts, then extract each data source before publishing.

## Contents

| Sheet | What it shows | Source extract |
|---|---|---|
| KPI On-time / KPI Flights / KPI Cancelled | headline numbers | `kpis.csv` |
| Delay by hour | network on-time rate by scheduled departure hour | `by_carrier_hour.csv` |
| Cascade | share of delay minutes by cause for each hour (area, cause colours from config) | `by_hour_cause.csv` |
| Weekday x hour | heatmap of the share of flights not on time | `by_weekday_hour.csv` |
| Airlines | on-time rate per airline, sorted, with Wilson CI and gap to the network in the tooltip | `by_carrier.csv` |
| Cause share | share of all delay minutes by cause | `by_cause.csv` |
| Cause by airline | delay minutes per scheduled flight, stacked by cause | `by_carrier_cause.csv` |
| Season | network on-time rate by month | `by_carrier_month.csv` |
| Cancellations | cancellations by month, stacked by reason | `cancellations_by_month_reason.csv` |
| Airport map | ranked airports; size = flights, colour = share of departures delayed | `by_airport.csv` |
| Long tail | share of flights by arrival-delay bucket | `delay_distribution.csv` |

- **Dashboard** *Why flights run late*: KPI tiles, the hour and heatmap views, airlines, causes by airline and the map.
- **Story** *The story*: nine story points in the order of the HTML story. The captions are listed in [`dashboard_spec.md`](dashboard_spec.md) section 3.
- **Parameter** *p Highlight Airline* drives the `Highlight` field on the *Airlines* sheet. Show the parameter control and pick an airline: it turns blue and the rest turn grey.
- Rates are calculated fields of the form `SUM([on_time]) / SUM([flights])`, so they stay correct at any level of detail. `tests/test_tableau_workbook.py` checks that these formulas reproduce the pipeline's KPIs exactly.

## How it is built

`python tableau/build_workbook.py` (also run by `run_pipeline.py`) writes the workbook from:

| Workbook part | Source |
|---|---|
| data sources and column types | `tableau/data/*.csv` |
| Hyper extracts | the same CSVs, written with `tableauhyperapi` |
| parameter list of airlines | `by_carrier.csv` |
| cause and cancellation colours, threshold | `config/settings.json` |
| sheet titles | `reports/narrative.json` |
| palettes | the same values as `Preferences.tps` |

The XML follows what Tableau Desktop 2025.1 writes when it saves a workbook: version `18.1` with its feature manifest, and every column listed in the connection, the metadata records and the object graph. The tests check that every shelf, encoding, filter and sort reference resolves to a declared field, that calculated fields use existing columns, that dashboards, the story and windows reference real sheets, and that the packaged data matches the connections.

## Not generated

These parts of [`dashboard_spec.md`](dashboard_spec.md) are quicker to add in Tableau than to generate:
- the network-average reference line on *Delay by hour* and *Airlines*, and the CI bar on *Airlines*;
- the minimum-flights filter on the heatmap;
- the highlight action from *Airlines* to the other sheets, and the phone layout.

Rerunning `build_workbook.py` writes the file from scratch, so keep a copy of any changes made in Tableau.
