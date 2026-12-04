# Tableau build guide: "Why flights run late"

The pipeline produces every input, and `tableau/build_workbook.py` turns this spec into **`tableau/FlightDelays.twbx`**
(see [`README.md`](README.md)). This guide documents the design and is also the checklist for polishing the generated
workbook in Tableau: reference lines, the dual-axis CI band, the heatmap filter, actions and the phone layout are quicker to add by hand.
The workbook mirrors `story/index.html`, so the two can be checked against each other: the numbers must match.

The generated workbook differs from this spec in a few places:
- *Delay by hour* and *Season* show one network line, not one line per airline.
- *Airlines* is a sorted bar chart coloured by `[Highlight]`; the CI and the gap to the network are in the tooltip.
- *Airport map* keeps the ranked airports only (`ranked` = true) and shows the airport code and taxi-out time in the tooltip.
- The story is built in: nine story points, listed in section 3.

## 0. Setup
1. Install the palettes: copy `tableau/Preferences.tps` into *My Tableau Repository* and restart Tableau.
2. Connect to `tableau/data/by_carrier.csv`, then add the other CSVs as **separate data sources**. They have different grains, so do not join them.
3. Create the parameters and calculated fields from `calculated_fields.md`.
4. Set the default number format for the rates to Percentage, 1 decimal.

## 1. Sheets
| # | Sheet | Source | Build | Encoding rules |
|---|---|---|---|---|
| 1 | **KPI tiles** | by_carrier | `[On-time rate]`, `SUM(Flights)`, `[Cancel rate]` as text; one sheet per tile | large number, muted caption; no chart |
| 2 | **Delay by hour** | by_carrier_hour | Columns: `Dep Hour` (continuous). Rows: `[On-time rate]`. Line + circle. Colour: `[Highlight]` (focus = blue, context = grey) | single axis; y axis *not* forced to zero (it is a rate); add a reference line for the network average |
| 3 | **Cascade** | by_hour | Area chart of `share_delay_*` measures (Measure Names on Colour), stacked to 100% | colours in fixed order: late aircraft blue, airline orange, air system aqua, weather yellow, security grey, the same on every sheet |
| 4 | **Weekday × hour heatmap** | by_weekday_hour | Columns: Dep Hour (discrete). Rows: Weekday (sort by day_of_week). Square mark. Colour: `[Not on time]` with the sequential-blue palette | darker = worse; white borders; filter out cells with Flights < 500 |
| 5 | **Airline dot plot** | by_carrier | Rows: Carrier Name, sorted by `[On-time rate]`. Columns: dual measure `[On-time rate]` (circle) and a Gantt bar from `[CI low]` sized `[CI high]-[CI low]` | synchronised single axis, so this is one scale (not a dual-axis chart); reference line = `[Network on-time rate]` |
| 6 | **Cause share** | by_cause | Horizontal bar, sorted descending, labels on | zero baseline |
| 7 | **Cause by airline** | by_carrier_cause | Stacked horizontal bars of minutes_per_flight; Colour = Cause; sort by total | legend at top; highlight action dims other airlines |
| 8 | **Season** | by_carrier_month | Line of `[On-time rate]` by `[Month name]` | — |
| 9 | **Cancellations** | cancellations_by_month_reason | Stacked bars, Colour = reason (same hue as the matching cause) | zero baseline |
| 10 | **Airport map** | by_airport | Symbol map: Longitude/Latitude; size = Flights; colour = dep_delayed_rate (sequential blue); filter `[Ranked airport]` | tooltip: name, city, flights, delayed %, taxi-out |
| 11 | **Long tail** | arrival_delay_distribution | Bars of share by bucket (sort by lower_edge); colour by is_late | — |

## 2. Dashboard (1200 × 900, plus a phone layout)
```
┌──────────────────────────── Title + subtitle (dynamic: threshold, period) ───────────────────────────┐
│ KPI tile │ KPI tile │ KPI tile │ KPI tile │                 [p Highlight Airline] ▼                  │
├────────────────────────────────────────────┬──────────────────────────────────────────────────────────┤
│ 2 Delay by hour                            │ 4 Weekday × hour heatmap                                 │
├────────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
│ 5 Airline dot plot                         │ 7 Cause by airline                                       │
├────────────────────────────────────────────┴──────────────────────────────────────────────────────────┤
│ 10 Airport map                                                                                       │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
**Actions**
- *Highlight*: selecting an airline on sheet 5 highlights it on sheets 2, 7 and 8 (Source: sheet 5; Targets: 2, 7, 8; field Carrier).
- *Filter*: clicking an airport on the map filters `by_route` in a tooltip viz (Viz in Tooltip: the top 10 delayed routes from that origin).
- *Parameter action*: clicking an airline sets `[p Highlight Airline]`. Every sheet colours by `[Highlight]`, so the colour follows the entity.

## 3. Story (Tableau Story points)
The story *The story* follows the order of the HTML story. The navigator shows about 25 characters per point, so each
caption names the step and the sheet title states the result (titles come from `reports/narrative.json`):

| # | Caption | Sheet |
|---|---|---|
| 1 | Delays build up all day | Delay by hour |
| 2 | Late aircraft pass it on | Cascade |
| 3 | Best and worst slots | Weekday x hour |
| 4 | Airlines compared | Airlines |
| 5 | What causes delay | Cause share |
| 6 | Best and worst months | Season |
| 7 | Why flights get cancelled | Cancellations |
| 8 | Delay by airport | Airport map |
| 9 | Long delays dominate | Long tail |

## 4. Accessibility checklist
- [ ] Palette: the CVD-validated set from Preferences.tps; no red/green-only encodings.
- [ ] Every chart title is a sentence that states the insight.
- [ ] Tooltips repeat the value and unit in words.
- [ ] Provide a "View data" button (Download → Crosstab) on each sheet.
- [ ] Minimum font 10 pt; keep text contrast ≥ 4.5:1 (text tokens #191919 and #666666 on white).
- [ ] Phone layout: stack KPI tiles 2×2; show sheets 2, 5 and 10 only.

## 5. Validation
After building, compare against `data/processed/kpis.csv` and `by_carrier.csv`: the network on-time rate and each
airline's rate must match to 0.1 pp. A mismatch means a rate was averaged instead of using `SUM/SUM`.
