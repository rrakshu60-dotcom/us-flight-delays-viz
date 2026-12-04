# Power BI report: `FlightDelays.pbip`

A **Power BI Project** over the same extracts as the story and the Tableau workbook (`tableau/data/*.csv`).
It opens like a `.pbix`. *File → Save as* produces a `.pbix` file if you need one.

**Just want to look at it?** Open [`FlightDelays.pbix`](FlightDelays.pbix): a single-file copy with the data
already loaded, so no parameter or refresh is needed.

## Open it (about 2 minutes)
1. Install **Power BI Desktop** (free, Windows).
2. Double-click `powerbi/FlightDelays.pbip`.
3. **Transform data → Edit parameters → `ProjectFolder`**: set it to your clone, ending with a backslash,
   e.g. `C:\Users\you\us-flight-delays-viz\`.
4. Click **Refresh**.

## Pages
| Page | Visuals |
|---|---|
| Overview | flights / on-time / cancellation cards, *Highlight an airline* slicer, airline bars coloured by `Highlight Colour`, on-time rate by month, airline table with 95% Wilson intervals and gap vs network |
| Time of Day | on-time rate by departure hour; share not on time by weekday |
| Causes | share of delay minutes by cause; delay minutes per flight by airline and cause; cancellations by month and reason |
| Airports | bubble chart of airports by coordinates (size = flights); airport table with the flight-weighted departure-delay rate |

## How it is built
`python powerbi/build_pbip.py` (also run by `run_pipeline.py`) generates the project:

| Project part | Source |
|---|---|
| tables, column types, Power Query | headers and values of `tableau/data/*.csv` |
| measures, display folders, formats | `powerbi/measures.dax` |
| theme | `powerbi/flight_delays_theme.json` |
| chart titles | `reports/narrative.json` |

Each extract keeps its own grain, so the tables are not joined: the same rule as the Tableau data sources. The
`AirlinePicker` table is a disconnected slicer table. Every report file is validated against Microsoft's published
PBIR schemas, and `tests/test_powerbi_project.py` checks that every visual field and every DAX reference exists in the model.
